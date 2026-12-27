"""Lecture des pages publiques MangaCollec.

Le site sérialise son état dans `globalThis.APP$SERVERDATA = { SESSION_TOKEN: ..., DATA_STORE: {...} }`.
On lit uniquement DATA_STORE (catalogue et collection publique) ; le jeton de session
n'est jamais extrait ni utilisé : aucune API privée n'est appelée.
"""
import http.client
import json
import re
import time
import urllib.error
import urllib.request

from . import config, registry, timeutil

_STORE = re.compile(r"DATA_STORE\s*:\s*")


def _public_path(path):
    """Chemin cité dans un message d'erreur, sans le pseudo (journal, rapports, diagnostic)."""
    return re.sub(r"^/user/[^/]+", "/user/[pseudo]", path)


class SourceError(Exception):
    pass


class SourceChanged(SourceError):
    """Le site répond, mais ses pages n'ont plus la forme attendue : ni une panne passagère, ni un profil introuvable.
    `detail` : cause technique, pour le journal et le diagnostic, jamais à l'écran."""

    def __init__(self, detail):
        super().__init__("MangaCollec a changé ses pages : MangaTrack ne peut plus les lire pour l'instant. Votre collection est intacte et "
                         "reste utilisable. Seul ce qui venait de MangaCollec n'est plus mis à jour : tomes cochés là-bas, nouveaux tomes et "
                         "dates de sortie. Un nouvel essai est fait une fois par jour.")
        self.detail = detail


# ---- coupe-circuit : une seule page inattendue suffit, pour tout le serveur --------------------------------
_CHANGED = "mangacollec_changed"


def changed():
    """{since, tried, detail} tant que les pages sont illisibles, sinon None."""
    return json.loads(registry.get_meta(_CHANGED) or "null")


def _note(error=None):
    before = changed()
    if error:
        now = timeutil.now_iso()
        registry.set_meta(_CHANGED, json.dumps({"since": before["since"] if before else now, "tried": now, "detail": error.detail}))
    elif before:
        registry.set_meta(_CHANGED, "null")


def extract_store(html, expected=None):
    """État sérialisé dans la page. `expected` : table sans laquelle la page n'est pas celle demandée."""
    match = _STORE.search(html)
    if not match:
        raise SourceChanged("DATA_STORE absent")
    try:
        store, _ = json.JSONDecoder().raw_decode(html, match.end())
    except (json.JSONDecodeError, RecursionError) as error:
        raise SourceChanged("DATA_STORE illisible") from error
    if not isinstance(store, dict) or expected and not isinstance(store.get(expected), dict):
        raise SourceChanged(f"table {expected} absente" if isinstance(store, dict) else "DATA_STORE inattendu")
    return store


def records(store, name):
    """Retourne la liste des objets d'une table normalisée du store ({data: {id: obj}}) ; absente, elle est vide."""
    table = store.get(name) or {}
    data = table.get("data") if isinstance(table, dict) else table
    if data is None:
        return []
    if not isinstance(data, dict) or any(not isinstance(r, dict) or not isinstance(r.get("id"), str) for r in data.values()):
        raise SourceChanged(f"table {name} inattendue")
    return list(data.values())


def public_profile(user):
    """Seul le pseudo du profil source est gardé et transmis : le reste peut contenir une adresse e-mail."""
    return {k: user[k] for k in ("username",) if isinstance(user, dict) and isinstance(user.get(k), str)}


def parse_collection(store, username):
    """Décode publicCollection[user] = [[suivis, possessions], [coffrets suivis, coffrets], [lectures]].
    Une liste absente vaut None, et non une liste vide : sync.store_collection garde alors ce qui est connu."""
    public = store.get("publicCollection")
    if not isinstance(public, dict):
        raise SourceChanged("table publicCollection absente")
    parts = public.get(username) or next(iter(public.values()), None)
    if not parts:
        raise SourceError("Collection publique introuvable : vérifier le pseudo et la visibilité du profil.")

    def part(index, sub, key):
        try:
            rows = parts[index][sub]
        except (IndexError, TypeError, KeyError):
            return None
        if rows is not None and (not isinstance(rows, list) or any(not isinstance(r, dict) or not isinstance(r.get(key), str) for r in rows)):
            raise SourceChanged(f"liste {key} inattendue")
        return rows

    user = store.get("publicUser")
    user = user.get(username) if isinstance(user, dict) else None
    if part(0, 0, "edition_id") is None and part(0, 1, "volume_id") is None:
        raise SourceChanged("publicCollection sans suivis ni possessions")
    return {
        "follows": part(0, 0, "edition_id"),
        "possessions": part(0, 1, "volume_id"),
        "box_possessions": part(1, 1, "box_id"),
        "user": public_profile(user),
    }


class Client:
    """Client HTTP lent et poli : une requête à la fois, pause entre chaque page. Il s'arrête à la première page dont la
    structure a changé. `auto` : lecture sans demande de l'utilisateur, alors un seul essai par jour pour tout le serveur."""

    def __init__(self, base=None, delay=None, opener=None, auto=False):
        self.base = (base or config.MANGACOLLEC_BASE).rstrip("/")
        self.delay = config.SYNC_DELAY_SECONDS if delay is None else delay
        self.opener = opener or urllib.request.urlopen
        self._last = 0.0
        self.requests = 0
        self.auto, self.stopped = auto, None

    def page(self, path, expected=None):
        from . import connectors  # import tardif : connectors -> runtime -> db
        if not connectors.is_enabled("mangacollec"):
            raise SourceError("Connecteur MangaCollec désactivé.")
        known = changed() if self.auto and not self.stopped else None
        if known and known["tried"][:10] == timeutil.today():
            self.stopped = SourceChanged(known["detail"])
        if self.stopped:
            raise self.stopped
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(
            self.base + path,
            headers={"User-Agent": config.USER_AGENT, "Accept": "text/html", "Accept-Language": "fr-FR"},
        )
        try:
            with self.opener(request, timeout=30) as response:
                html = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            raise SourceError(f"{_public_path(path)} : HTTP {error.code}") from error
        except (OSError, http.client.HTTPException) as error:
            raise SourceError(f"{_public_path(path)} : {error}") from error
        finally:
            self._last = time.monotonic()
            self.requests += 1
        try:
            return extract_store(html, expected)
        except SourceChanged as error:
            self.refuse(error)
            raise

    def accepted(self):
        """Page lue et enregistrée : la source est de nouveau lisible."""
        _note()

    def refuse(self, error):
        """Page lisible en apparence mais inattendue au moment de l'enregistrer : même arrêt."""
        self.stopped = error
        _note(error)

    def collection(self, username):
        return self.page(f"/user/{username}/collection", "publicCollection")

    def series(self, series_id):
        return self.page(f"/series/{series_id}", "series")

    def author(self, author_id):
        return self.page(f"/authors/{author_id}", "authors")
