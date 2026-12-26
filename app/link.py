"""Synchronisation facultative de l'application Android avec un serveur MangaTrack (côté téléphone).

Le téléphone garde le **dernier état commun** de chaque fiche (`sync_base`) et compare trois états :
le sien, celui du serveur, l'état commun. Modifiée d'un seul côté : la modification passe à l'autre.
Modifiée des deux côtés : les champs différents sont fusionnés ; le même champ changé des deux côtés
devient un écart (`sync_conflicts`) que l'utilisateur tranche, et la fiche reste en l'état d'ici là.
Aucune horloge n'intervient, et une ligne supprimée se reconnaît à sa présence dans l'état commun.

C'est toujours le téléphone qui appelle, en https, avec le jeton reçu à l'association (app/devices.py)."""
import contextlib
import gzip
import hashlib
import http.client
import json
import logging
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException

from . import auth, backup, config, covers, db, migrations, mobile, net, records, runtime, timeutil, updates
from .schemas import BaseModel, Field

log = logging.getLogger("mangatrack.link")
KEY = "server_link"
BATCH = 2000
CHECK_SECONDS = 300
MAX_REPLY = 200_000_000
# Au-delà, une vague de suppressions ressemble plus à une base restaurée qu'à un tri : confirmation demandée.
MASS_COUNT, MASS_SHARE = 20, 0.10
state = {"running": False, "error": None, "last_ok": None, "sent": 0, "received": 0, "blocked": None, "apk": None, "revision": 0}
_run_lock = threading.Lock()
_again = threading.Event()
_last = {"version": None, "at": 0.0, "saved": 0.0, "covers": False}


class LinkError(Exception):
    """Échange impossible ; message affiché tel quel."""


class Untrusted(LinkError):
    """Certificat du serveur non reconnu."""


# ---- serveur associé ------------------------------------------------------------------------------
def current():
    with db.session() as connection:
        try:
            return json.loads(db.get_meta(connection, KEY) or "null")
        except ValueError:
            return None


def linked():
    return bool(config.PHONE and current())


def normalize(text):
    """« 192.168.1.10:10020/… » → « https://192.168.1.10:10020 »."""
    typed = text.strip()
    if typed.lower().startswith("http://"):
        raise LinkError("L'adresse doit commencer par https://.")
    parsed = urllib.parse.urlsplit(typed if "://" in typed else f"https://{typed}")
    try:
        host, port = parsed.hostname, parsed.port
    except ValueError:
        host = port = None
    if parsed.scheme.lower() != "https" or not host or parsed.username or not all(c.isalnum() or c in ".-:" for c in host):
        raise LinkError("Adresse non reconnue. Exemple : 192.168.1.10:10020")
    return "https://" + (f"[{host}]" if ":" in host else host) + (f":{port}" if port and port != 443 else "")


def _context(ca):
    # Autorité confirmée par l'utilisateur : elle seule est acceptée, et le nom d'hôte reste vérifié.
    return ssl.create_default_context(cadata=ca) if ca else ssl.create_default_context()


def _open(origin, path, ca=None, token=None, method="GET", body=None, headers=None, context=None, timeout=30):
    """Réponse ouverte. Aucune redirection : le jeton ne part jamais vers un autre hôte."""
    request = urllib.request.Request(origin + path, data=body, method=method, headers={
        "X-Requested-With": "fetch", "User-Agent": f"MangaTrack-Android/{config.APP_VERSION}", "Accept-Encoding": "gzip",
        **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})})
    opener = urllib.request.build_opener(net.NoRedirect, urllib.request.HTTPSHandler(context=context or _context(ca)))
    try:
        return opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        with contextlib.suppress(OSError, ValueError, AttributeError):
            error.detail = json.loads(_body(error)).get("detail")
        raise
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", error)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise Untrusted("Le certificat du serveur n'est pas celui attendu. Rien n'a été envoyé.") from error
        raise LinkError("Serveur injoignable. Vérifiez l'adresse et que le téléphone est sur le même réseau (Wi-Fi ou VPN).") from error


def _body(response):
    data = response.read(MAX_REPLY)
    return gzip.decompress(data) if response.headers.get("Content-Encoding") == "gzip" else data


def _call(link, method, path, values=None):
    """Appel authentifié, JSON dans les deux sens."""
    body = json.dumps(values, ensure_ascii=False).encode() if values is not None else None
    try:
        with _open(link["origin"], path, link.get("ca"), link["token"], method, body, {"Content-Type": "application/json"}, timeout=120) as response:
            return json.loads(_body(response))
    except urllib.error.HTTPError as error:
        if error.code == 412:
            raise records.Stale("serveur") from error
        if error.code == 401:
            raise LinkError("Le serveur ne reconnaît plus ce téléphone : associez-le de nouveau.") from error
        detail = getattr(error, "detail", None)
        raise LinkError(detail if isinstance(detail, str) else f"Refus du serveur (HTTP {error.code}).") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise LinkError("Connexion interrompue pendant l'échange : il reprendra.") from error


def _presented(origin, ca=None):
    """Présentation publique du serveur, ou LinkError si ce n'est pas un MangaTrack qui sait synchroniser."""
    try:
        with _open(origin, "/api/mobile", ca, timeout=10) as response:
            info = json.loads(_body(response))
    except (urllib.error.HTTPError, ValueError) as error:
        raise LinkError("Cette adresse répond, mais ce n'est pas un MangaTrack récent.") from error
    if not isinstance(info, dict) or info.get("app") != "MangaTrack":
        raise LinkError("Cette adresse répond, mais ce n'est pas un MangaTrack récent.")
    if not info.get("sync"):
        raise LinkError(f"Ce serveur est en version {info.get('version')} : mettez-le à jour pour synchroniser.")
    return info


def _authority(origin):
    """Autorité publiée par le Caddy de MangaTrack (PEM). Rien n'est vérifiable à ce stade : la connexion ne
    transporte aucune donnée, et le résultat ne sert qu'après confirmation de l'empreinte par l'utilisateur."""
    blind = ssl.create_default_context()
    blind.check_hostname, blind.verify_mode = False, ssl.CERT_NONE
    try:
        with _open(origin, "/ca.crt", context=blind, timeout=10) as response:
            pem = _body(response).decode("ascii")
        ssl.PEM_cert_to_DER_cert(pem)
        return pem
    except (urllib.error.HTTPError, ValueError) as error:
        raise LinkError("Le certificat de ce serveur n'est pas reconnu. Mettez MangaTrack à jour, ou utilisez un certificat public.") from error


def fingerprint(pem):
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def probe(url):
    """Vérifie l'adresse. → (origine, présentation, autorité privée à confirmer ou None)."""
    origin = normalize(url)
    try:
        return origin, _presented(origin), None
    except Untrusted:
        ca = _authority(origin)
    try:
        return origin, _presented(origin, ca), ca
    except Untrusted as error:
        raise LinkError("Le certificat ne correspond pas à cette adresse : utilisez celle configurée sur le serveur (SITE_ADDRESS).") from error


def _forget(connection):
    connection.execute("DELETE FROM meta WHERE key=?", (KEY,))
    connection.execute("DELETE FROM sync_base")
    connection.execute("DELETE FROM sync_conflicts")
    state.update(error=None, last_ok=None, blocked=None, sent=0, received=0, apk=None)


def pair(url, code, confirmed=None, name="Téléphone Android"):
    origin, _, ca = probe(url)
    if ca and fingerprint(ca) != confirmed:
        raise LinkError("Confirmez d'abord l'empreinte du certificat.")
    answer = _call({"origin": origin, "ca": ca, "token": ""}, "POST", "/api/appareils/associer", {"code": code, "name": name})
    with _run_lock:
        backup.snapshot("avant-association", keep=2)
        with db.session() as connection:
            _forget(connection)
            db.set_meta(connection, KEY, json.dumps({"origin": origin, "ca": ca, "token": answer["token"], "linked_at": timeutil.now_iso()}))
    trigger()


def leave():
    link = current()
    if link:
        with contextlib.suppress(LinkError, records.Stale):  # serveur absent : le jeton se révoque aussi depuis le serveur
            _call(link, "DELETE", "/api/appareils/echange/moi")
        with _run_lock, db.session() as connection:
            _forget(connection)


# ---- échange -------------------------------------------------------------------------------------
def _base(connection):
    found = {table: {} for table in records.TABLES}
    for row in connection.execute("SELECT tbl, key, hash FROM sync_base"):
        found.setdefault(row["tbl"], {})[row["key"]] = row["hash"]
    return found


def _set_base(connection, table, key, content):
    """Nouvel état commun ; le contenu n'est gardé que s'il peut servir à fusionner plus tard."""
    if content is None:
        connection.execute("DELETE FROM sync_base WHERE tbl=? AND key=?", (table, key))
    else:
        kept = json.dumps(content, ensure_ascii=False) if records.policy(table, key) == "ask" else None
        connection.execute("INSERT OR REPLACE INTO sync_base(tbl, key, hash, content) VALUES(?,?,?,?)",
                           (table, key, records.fingerprint(content), kept))


def _compare(mine, theirs, base):
    """Range chaque fiche : déjà d'accord, à recevoir, à envoyer, modifiée des deux côtés."""
    agreed, pull, push, both = [], [], [], []
    for table in records.TABLES:
        a, b, o = mine[table], theirs[table], base[table]
        for key in {**a, **b, **o}:
            here, there, before = a.get(key), b.get(key), o.get(key)
            if here == there:
                if before != here:
                    agreed.append((table, key))
            elif records.TABLES[table].conflict == "mirror":
                if there is not None and there != before:
                    pull.append((table, key))
            elif here == before:
                pull.append((table, key))
            elif there == before:
                push.append((table, key))
            else:
                both.append((table, key))
    return agreed, pull, push, both


def _grouped(pairs):
    wanted = {}
    for table, key in pairs:
        wanted.setdefault(table, []).append(key)
    return wanted


def _fetch(link, pairs, theirs):
    """Contenus du serveur, par lots."""
    pairs = [(t, k) for t, k in pairs if k in theirs[t]]
    found = {}
    for start in range(0, len(pairs), BATCH):
        for table, items in _call(link, "POST", "/api/appareils/echange/lire", {"keys": _grouped(pairs[start:start + BATCH])}).items():
            found.setdefault(table, {}).update(items)
    if any(records.fingerprint(found.get(t, {}).get(k) or {}) != theirs[t][k] for t, k in pairs):
        raise records.Stale("serveur")
    return found


def _mass(removed, base):
    """Suppressions trop nombreuses pour être appliquées sans demander."""
    known = sum(1 for t, keys in base.items() for k in keys if records.policy(t, k) == "ask")
    lost = [(t, k) for t, k in removed if records.policy(t, k) == "ask"]
    return lost if len(lost) > MASS_COUNT and len(lost) > known * MASS_SHARE else []


def _pass(link, answer=None):
    """Un aller-retour. → nombre de fiches échangées."""
    mine = records.index()
    with db.session() as connection:
        base = _base(connection)
    first = not any(base.values())
    info = _call(link, "POST", "/api/appareils/echange/comparer", {
        "schema_version": migrations.LATEST, "version": config.APP_VERSION,
        "digests": {t: records.digest(keys) for t, keys in mine.items()}})
    state["apk"] = info.get("apk")
    if info.get("mangacollec_user") and info["mangacollec_user"] != runtime.mangacollec_user():
        with db.session() as connection:  # le compte se change sur le serveur : le téléphone le suit
            db.set_meta(connection, "mangacollec_user", info["mangacollec_user"])
    theirs = {t: mine[t] if info["tables"].get(t) is None else info["tables"][t] for t in records.TABLES}
    if first:
        twins = _fetch(link, [(t, k) for t in records.TWINS for k in theirs[t]], theirs)
        with db.session() as connection:
            records.adopt_twins(connection, twins)
        mine = records.index()
    agreed, pull, push, both = _compare(mine, theirs, base)

    for direction, pairs, there in (("recus", pull, theirs), ("envoyes", push, mine)):
        lost = _mass([(t, k) for t, k in pairs if k not in there[t]], base)
        if lost and answer == "garder":
            with db.session() as connection:  # oublier l'état commun : ces fiches redeviennent nouvelles pour l'autre côté
                connection.executemany("DELETE FROM sync_base WHERE tbl=? AND key=?", lost)
            raise records.Stale("base")
        if lost and answer != "suivre":
            state["blocked"] = {"direction": direction, "count": len(lost)}
            raise LinkError(f"{len(lost)} fiches ont disparu " + ("du serveur" if direction == "recus" else "de ce téléphone")
                            + " : confirmez avant de continuer.")
    state["blocked"] = None

    received = _fetch(link, pull + both, theirs)
    with db.session() as connection:
        own = records.read(connection, _grouped(push + both + agreed))
        if any(records.fingerprint(own.get(t, {}).get(k) or {}) != mine[t][k] for t, k in push + both + agreed if k in mine[t]):
            raise records.Stale("téléphone")
        before = {(r["tbl"], r["key"]): json.loads(r["content"]) for t, k in both
                  for r in connection.execute("SELECT * FROM sync_base WHERE tbl=? AND key=? AND content IS NOT NULL", (t, k))}

    incoming, outgoing, conflicts = {}, {}, []
    def take(table, key): incoming.setdefault(table, {})[key] = received.get(table, {}).get(key)
    def give(table, key): outgoing.setdefault(table, {})[key] = own.get(table, {}).get(key)
    for table, key in pull:
        take(table, key)
    for table, key in push:
        give(table, key)
    for table, key in both:
        a, b, rule = own.get(table, {}).get(key), received.get(table, {}).get(key), records.policy(table, key)
        if rule == "latest":
            stamp = records.TABLES[table].stamp
            newer = a is not None and (b is None or (a[stamp] or "") > (b[stamp] or ""))
            (give if newer else take)(table, key)
        elif rule != "ask":
            take(table, key)
        elif a is None or b is None:
            conflicts.append((table, key, [], a, b, None))
        else:
            merged, clashes = records.merge(before.get((table, key)), a, b)
            if clashes:
                conflicts.append((table, key, clashes, a, b, merged))
            else:
                incoming.setdefault(table, {})[key] = outgoing.setdefault(table, {})[key] = merged

    def expected(changes, side):
        return {t: {k: side[t].get(k) for k in items} for t, items in changes.items()}
    left = set()
    if outgoing:
        reply = _call(link, "POST", "/api/appareils/echange/ecrire", {"changes": outgoing, "expected": expected(outgoing, theirs)})
        left |= {tuple(x) for x in reply["skipped"]}
    if incoming and (first or _snapshot_due()):
        backup.snapshot("pre-synchro", keep=2)
    with db.session() as connection:
        left |= {tuple(x) for x in records.apply(connection, incoming, expected(incoming, mine))}
        for table, key in agreed:
            _set_base(connection, table, key, own.get(table, {}).get(key))
        for changes in (outgoing, incoming):
            for table, items in changes.items():
                for key, content in items.items():
                    if (table, key) not in left:
                        _set_base(connection, table, key, content)
        kept = {(t, k) for t, k, *_ in conflicts}
        for row in connection.execute("SELECT tbl, key FROM sync_conflicts").fetchall():
            if tuple(row) not in kept:
                connection.execute("DELETE FROM sync_conflicts WHERE tbl=? AND key=?", tuple(row))
        for table, key, fields, a, b, merged in conflicts:
            connection.execute(
                """INSERT INTO sync_conflicts(tbl, key, fields, mine, theirs, merged, found_at) VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(tbl, key) DO UPDATE SET fields=excluded.fields, mine=excluded.mine, theirs=excluded.theirs, merged=excluded.merged""",
                (table, key, *(json.dumps(x, ensure_ascii=False) for x in (fields, a, b, merged)), timeutil.now_iso()))
    sent, got = sum(map(len, outgoing.values())), sum(map(len, incoming.values()))
    state["sent"] += sent
    state["received"] += got
    return sent + got - len(left)  # fiches laissées de côté : inutile de recommencer aussitôt


def _snapshot_due():
    """Une copie par jour au plus, avant d'écrire ce qui vient du serveur."""
    today = timeutil.now().strftime("%Y%m%d")
    return not any(config.DB_PATH.parent.glob(f"backups/pre-synchro-{today}-*.db"))


def _exchange_covers(link):
    """Images choisies par l'utilisateur : fichiers au nom aléatoire, jamais modifiés, donc seulement copiés."""
    with db.session() as connection:
        names = sorted(covers.referenced(connection))
    for name in (n for n in names if not covers.path_of(n)):
        try:
            with _open(link["origin"], f"/api/appareils/echange/couverture/{name}", link.get("ca"), link["token"]) as response:
                covers.receive(name, _body(response))
        except (urllib.error.HTTPError, ValueError):
            log.info("Couverture %s absente du serveur", name)
    for name in _call(link, "POST", "/api/appareils/echange/couvertures", names) if names else []:
        path = covers.path_of(name) if name in names else None
        if path:
            with _open(link["origin"], f"/api/appareils/echange/couverture/{name}", link.get("ca"), link["token"], "PUT", path.read_bytes()):
                pass


def run(answer=None):
    """Échange complet ; True si tout est à jour. Un seul à la fois. Ne lève pas : l'erreur est dans `state`."""
    link = current()
    if not link or not _run_lock.acquire(blocking=False):
        return False
    state.update(running=True, sent=0, received=0)
    try:
        moved, tries = 0, 0
        for _ in range(8):
            try:
                count = _pass(link, answer)
            except records.Stale:  # quelqu'un a écrit entre-temps : comparer de nouveau
                tries += 1
                if tries == 4:
                    raise LinkError("La collection change sans cesse : nouvel essai dans quelques minutes.") from None
                continue
            moved += count
            if not count:
                break
        if moved or not _last["covers"]:
            _exchange_covers(link)
            _last["covers"] = True
        now = time.monotonic()
        state.update(error=None, last_ok=timeutil.now_iso(), revision=state["revision"] + bool(moved))
        if moved or not _last["saved"] or now - _last["saved"] > 1800:
            _last["saved"] = now
            with db.session() as connection:
                db.set_meta(connection, "server_link_ok", state["last_ok"])
        return True
    except (LinkError, urllib.error.HTTPError) as error:
        state["error"] = str(error)
    except Exception:  # noqa: BLE001 - un échange raté ne doit jamais arrêter l'application
        log.exception("Synchronisation interrompue")
        state["error"] = "Synchronisation interrompue par une erreur (détail dans le diagnostic)."
    finally:
        with db.session() as connection:
            _last.update(version=db.data_version(connection), at=time.monotonic())
        state["running"] = False
        _run_lock.release()
    return False


def _worker():
    while _again.is_set():
        _again.clear()
        run()


def trigger():
    """Échange en arrière-plan ; demandé pendant un échange, un autre suivra."""
    if not linked():
        return
    waiting = _again.is_set()
    _again.set()
    if not waiting and not state["running"]:
        threading.Thread(target=_worker, name="synchro", daemon=True).start()


def tick():
    """Chaque minute : échange si quelque chose a changé ici, sinon toutes les cinq minutes."""
    with db.session() as connection:
        version = db.data_version(connection)
    late = time.monotonic() - _last["at"] > CHECK_SECONDS
    if late or (version != _last["version"] and not state["error"]):
        trigger()


# ---- écarts --------------------------------------------------------------------------------------
def conflicts():
    with db.session() as connection:
        result = []
        for row in connection.execute("SELECT * FROM sync_conflicts ORDER BY found_at, tbl, key").fetchall():
            mine, theirs = json.loads(row["mine"]), json.loads(row["theirs"])
            result.append({"table": row["tbl"], "key": row["key"], "label": records.describe(connection, row["tbl"], row["key"], mine or theirs),
                           "deleted": "telephone" if mine is None else "serveur" if theirs is None else None,
                           "fields": [{"name": f, "mine": mine.get(f), "theirs": theirs.get(f)} for f in json.loads(row["fields"])]})
        return result


def resolve(choice, table=None, key=None):
    """Tranche un écart (ou tous). La décision est écrite ici ; l'échange suivant la porte au serveur."""
    with db.session() as connection:
        rows = connection.execute("SELECT * FROM sync_conflicts WHERE (? IS NULL OR (tbl=? AND key=?))", (table, table, key)).fetchall()
        if not rows:
            raise LookupError("Écart déjà réglé.")
        for row in rows:
            name, ref = row["tbl"], row["key"]
            mine, theirs, merged = (json.loads(row[c]) for c in ("mine", "theirs", "merged"))
            if mine is not None and theirs is not None:
                chosen = {**merged, **{f: (mine if choice == "telephone" else theirs).get(f) for f in json.loads(row["fields"])}}
                records.apply(connection, {name: {ref: chosen}}, {name: {ref: records.fingerprint(mine)}})
                _set_base(connection, name, ref, theirs)  # seul le choix diffère encore du serveur : il sera envoyé
            else:
                # Garder un côté = faire comme si l'autre n'avait rien changé depuis l'état commun.
                _set_base(connection, name, ref, theirs if choice == "telephone" else mine)
            connection.execute("DELETE FROM sync_conflicts WHERE tbl=? AND key=?", (name, ref))
    state["revision"] += 1
    trigger()
    return len(rows)


# ---- mise à jour de l'application -----------------------------------------------------------------
def _update_file():
    return config.DATA_DIR / "maj" / mobile.APK_NAME


def find_update():
    """Version plus récente chez le serveur associé, sinon sur GitHub. → {version, source} ou None."""
    apk = state["apk"]
    if apk and updates.is_newer(apk["version"], config.APP_VERSION):
        return {"version": apk["version"], "source": "serveur"}
    latest = updates.latest_release()
    if latest and updates.is_newer(latest["version"], config.APP_VERSION):
        return {"version": latest["version"], "source": "github"}
    return None


def fetch_update():
    """Télécharge l'APK et contrôle son empreinte ; Android contrôlera la signature à l'installation."""
    found = find_update()
    if not found:
        raise LinkError("L'application est à jour.")
    target = _update_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if found["source"] == "serveur":
            link = current() or {}
            wanted, response = state["apk"]["sha256"], _open(link["origin"], mobile.APK_URL, link.get("ca"), headers={"Accept-Encoding": "identity"}, timeout=60)
        else:
            base = f"https://github.com/{config.UPDATE_REPO}/releases/download/{urllib.parse.quote(found['version'])}/{mobile.APK_NAME}"
            with urllib.request.urlopen(base + ".sha256", timeout=20) as sheet:  # noqa: S310 - adresse https fixe
                wanted = sheet.read(200).decode("ascii").split()[0]
            response = urllib.request.urlopen(base, timeout=60)  # noqa: S310 - adresse https fixe
        digest = hashlib.sha256()
        with response, target.open("wb") as file:
            while chunk := response.read(1 << 16):
                digest.update(chunk)
                file.write(chunk)
    except (OSError, ValueError, IndexError, KeyError, http.client.HTTPException) as error:
        target.unlink(missing_ok=True)
        raise LinkError("Téléchargement interrompu : réessayez.") from error
    if digest.hexdigest() != wanted:
        target.unlink(missing_ok=True)
        raise LinkError("Fichier incomplet : réessayez.")
    return found


# ---- routes (application Android seulement) ----------------------------------------------------------
def phone_only():
    if not config.PHONE:
        raise HTTPException(status_code=404)


router = APIRouter(prefix="/api/liaison", dependencies=[Depends(phone_only), Depends(auth.require_user)])


def _guard(function, *args):
    try:
        return function(*args)
    except (LinkError, updates.UpdateError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("")
def link_state():
    link = current()
    with db.session() as connection:
        count = connection.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0]
        saved = db.get_meta(connection, "server_link_ok")
    apk = state["apk"]
    return {"linked": bool(link), "origin": link and link["origin"], "conflicts": count, "version": config.APP_VERSION,
            **{k: state[k] for k in ("running", "error", "sent", "received", "blocked", "revision")},
            "last_ok": (state["last_ok"] or saved) if link else None,
            "update": apk["version"] if apk and updates.is_newer(apk["version"], config.APP_VERSION) else None}


class ProbeInput(BaseModel):
    url: str = Field(min_length=1, max_length=300)


@router.post("/verifier")
def link_probe(values: ProbeInput):
    origin, info, ca = _guard(probe, values.url)
    return {"origin": origin, "version": info["version"], "fingerprint": fingerprint(ca) if ca else None}


class PairInput(ProbeInput):
    code: str = Field(min_length=8, max_length=20)
    fingerprint: Optional[str] = Field(default=None, max_length=100)
    name: str = Field(default="Téléphone Android", min_length=1, max_length=60)


@router.post("", status_code=201)
def link_pair(values: PairInput):
    _guard(pair, values.url, values.code, values.fingerprint, values.name)
    return {"status": "ok"}


@router.delete("")
def link_leave():
    leave()
    return {"status": "ok"}


class RunInput(BaseModel):
    answer: Optional[Literal["suivre", "garder"]] = None


@router.post("/echanger")
def link_run(values: RunInput):
    run(values.answer)
    return link_state()


@router.get("/conflits")
def link_conflicts():
    return conflicts()


class ChoiceInput(BaseModel):
    choice: Literal["telephone", "serveur"]
    table: Optional[str] = Field(default=None, max_length=40)
    key: Optional[str] = Field(default=None, max_length=500)


@router.post("/conflits")
def link_resolve(values: ChoiceInput):
    return {"resolved": _guard(resolve, values.choice, values.table, values.key)}


@router.get("/maj")
def link_update():
    return {"current": config.APP_VERSION, "found": _guard(find_update)}


@router.post("/maj")
def link_update_fetch():
    return _guard(fetch_update)
