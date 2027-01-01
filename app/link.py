"""Synchronisation facultative avec un serveur ManaKura, du côté qui appelle : le téléphone, ou un serveur Docker relié à un
autre (ManaKura.fr, par exemple). « Le téléphone » ci-dessous désigne les deux ; ce qui les distingue est noté `config.PHONE`.

Le téléphone garde le **dernier état commun** de chaque fiche (`sync_base`) et compare trois états :
le sien, celui du serveur, l'état commun. Modifiée d'un seul côté : la modification passe à l'autre.
Modifiée des deux côtés : les champs différents sont fusionnés ; le même champ changé des deux côtés
devient un écart (`sync_conflicts`) que l'utilisateur tranche, et la fiche reste en l'état d'ici là.
Aucune horloge n'intervient, et une ligne supprimée se reconnaît à sa présence dans l'état commun.

C'est toujours le téléphone qui appelle, en https, avec le jeton reçu à l'association (app/devices.py). Le mot de passe d'un
compte ne fait que passer : il n'est ni gardé, ni journalisé."""
import contextlib
import gzip
import hashlib
import http.client
import json
import logging
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, backup, config, covers, db, library, migrations, net, records, registry, rejoin, runtime, sales, timeutil, updates
from .schemas import BaseModel, Field

log = logging.getLogger("manakura.link")
KEY = "server_link"
BATCH = 2000
CHECK_SECONDS = 300
MAX_REPLY = 200_000_000
_COVER = re.compile(r"/api/covers/([0-9a-f]{32}\.(?:png|jpg|webp))")
# Au-delà, une vague de suppressions ressemble plus à une base restaurée qu'à un tri : confirmation demandée.
MASS_COUNT, MASS_SHARE = 20, 0.10
# Chaque collection du téléphone a sa propre association : même serveur ou non, elles ne se mélangent jamais.
state = db.PerCollection(running=False, error=None, last_ok=None, sent=0, received=0, blocked=None, outdated=None, apk=None, revision=0)
_last = db.PerCollection(version=None, at=0.0, saved=0.0, covers=False)
_again = db.PerCollection(wanted=False)
_locks = {}


class LinkError(Exception):
    """Échange impossible ; message affiché tel quel."""


class Outdated(LinkError):
    """Le serveur refuse l'échange (409) : les deux côtés n'ont pas la même version de données. Rien n'a été échangé."""


class Untrusted(LinkError):
    """Certificat du serveur non reconnu."""


def _run_lock():
    """Un échange à la fois par collection."""
    return _locks.setdefault(db.COLLECTION.get(), threading.Lock())


# ---- serveur associé ------------------------------------------------------------------------------
def current():
    with db.session() as connection:
        try:
            return json.loads(db.get_meta(connection, KEY) or "null")
        except ValueError:
            return None


def linked():
    return bool(current())


def follows():
    """Téléphone associé : il laisse au serveur ses connecteurs, ses relevés et ses alertes. Un serveur relié garde les siens."""
    return bool(config.PHONE and current())


def _names():
    """Les deux côtés, comme on les dit à l'écran."""
    if config.PHONE:
        return {"here": "le téléphone", "of_here": "du téléphone", "on_here": "sur ce téléphone", "from_here": "de ce téléphone",
                "there": "le serveur", "of_there": "du serveur", "on_there": "sur le serveur"}
    link = current()
    host = urllib.parse.urlsplit(link["origin"]).hostname if link else "l'autre serveur"
    return {"here": "ce serveur", "of_here": "de ce serveur", "on_here": "sur ce serveur", "from_here": "de ce serveur",
            "there": host, "of_there": f"de {host}", "on_there": f"sur {host}"}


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
        "X-Requested-With": "fetch", "User-Agent": f"ManaKura-{'Android' if config.PHONE else 'Serveur'}/{config.APP_VERSION}", "Accept-Encoding": "gzip",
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
        raise LinkError("Serveur injoignable. Vérifiez l'adresse" + (" et que le téléphone est sur le même réseau (Wi-Fi ou VPN)." if config.PHONE
                                                                     else " et qu'elle s'ouvre depuis ce serveur.")) from error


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
        if error.code == 401 and link["token"]:
            raise LinkError("Le serveur ne reconnaît plus ce téléphone : associez-le de nouveau." if config.PHONE
                            else "L'autre serveur ne reconnaît plus celui-ci : reliez-les de nouveau.") from error
        detail = getattr(error, "detail", None)
        kind = Outdated if error.code == 409 and path.endswith("/comparer") else LinkError
        raise kind(detail if isinstance(detail, str) else f"Refus du serveur (HTTP {error.code}).") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise LinkError("Connexion interrompue pendant l'échange : il reprendra.") from error


def _presented(origin, ca=None):
    """Présentation publique du serveur, ou LinkError si ce n'est pas un ManaKura qui sait synchroniser."""
    try:
        with _open(origin, "/api/mobile", ca, timeout=10) as response:
            info = json.loads(_body(response))
    except (urllib.error.HTTPError, ValueError) as error:
        raise LinkError("Cette adresse répond, mais ce n'est pas un ManaKura récent.") from error
    if not isinstance(info, dict) or info.get("app") != "ManaKura":
        raise LinkError("Cette adresse répond, mais ce n'est pas un ManaKura récent.")
    if not info.get("sync"):
        raise LinkError(f"Ce serveur est en version {info.get('version')} : mettez-le à jour pour synchroniser.")
    return info


def _authority(origin):
    """Autorité publiée par le Caddy de ManaKura (PEM). Rien n'est vérifiable à ce stade : la connexion ne
    transporte aucune donnée, et le résultat ne sert qu'après confirmation de l'empreinte par l'utilisateur."""
    blind = ssl.create_default_context()
    blind.check_hostname, blind.verify_mode = False, ssl.CERT_NONE
    try:
        with _open(origin, "/ca.crt", context=blind, timeout=10) as response:
            pem = _body(response).decode("ascii")
        ssl.PEM_cert_to_DER_cert(pem)
        return pem
    except (urllib.error.HTTPError, ValueError) as error:
        raise LinkError("Le certificat de ce serveur n'est pas reconnu. Mettez ManaKura à jour, ou utilisez un certificat public.") from error


def fingerprint(pem):
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def probe(url):
    """Vérifie l'adresse. → (origine, présentation, autorité privée à confirmer ou None)."""
    origin = normalize(url)
    if origin == config.HUB:  # jamais de certificat privé à cette adresse : rien ne part vers qui se ferait passer pour elle
        try:
            found = origin, _presented(origin), None
        except LinkError as error:
            raise LinkError("ManaKura.fr n'est pas encore ouvert, ou ne répond pas. Rien n'a été envoyé.") from error
    else:
        found = _probe(origin)
    if not config.PHONE and found[1].get("instance") == registry.instance():
        raise LinkError("Cette adresse est celle de ce serveur : il n'a pas à se synchroniser avec lui-même.")
    return found


def _probe(origin):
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
    state.update(error=None, last_ok=None, blocked=None, outdated=None, sent=0, received=0, apk=None)


def pair(url, code, confirmed=None, name="Téléphone Android"):
    origin, _, ca = probe(url)
    if ca and fingerprint(ca) != confirmed:
        raise LinkError("Confirmez d'abord l'empreinte du certificat.")
    backup.snapshot("avant-association", keep=2)  # d'abord : impossible, elle ne doit pas consommer le code
    answer = _call({"origin": origin, "ca": ca, "token": ""}, "POST", "/api/appareils/associer", {"code": code, "name": name})
    with _run_lock():
        with db.session() as connection:
            _forget(connection)
            db.set_meta(connection, KEY, json.dumps({
                "origin": origin, "ca": ca, "token": answer["token"], "collection": answer.get("collection"), "id": answer.get("id"), "linked_at": timeutil.now_iso()}))
    trigger()


def _pristine(collection_id):
    """Collection jamais utilisée : vide, sans achat ni serveur. Le premier lancement en crée une."""
    with db.use(collection_id), db.session() as connection:
        used = any(connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in ("series", "volumes", "todos", "ledger", "lists"))  # noqa: S608
        return not used and not db.get_meta(connection, KEY)


def _locals(origin, user_id):
    """{collection du serveur: celle de ce téléphone} déjà rattachées à ce serveur par une invitation."""
    found = {}
    for item in registry.visible(user_id):
        with contextlib.suppress(*registry.DAMAGED), db.use(item["id"]):
            link = current()
            if link and link.get("id") and link["origin"] == origin:
                found[link["id"]] = item["id"]
    return found


def _recognise(origin, user_id):
    """Association par code d'avant la 0.25.0 : elle ne disait pas à quelle collection du serveur. Le demander, sinon la même
    serait proposée une seconde fois."""
    for item in registry.visible(user_id):
        with contextlib.suppress(*registry.DAMAGED), db.use(item["id"]):
            link = current()
            if not link or link.get("id") or link["origin"] != origin:
                continue
            found = _call(link, "GET", "/api/appareils/compte").get("id")
            if not found:
                raise LinkError("Mettez d'abord le serveur à jour, puis recommencez.")
            with _run_lock(), db.session() as connection:
                db.set_meta(connection, KEY, json.dumps({**link, "id": found}))


def _attach(target, origin, ca, item, account, fresh):
    """Relie une collection d'ici à la collection `item` du serveur. `fresh` : association nouvelle, sans état commun."""
    with db.use(target):
        with _run_lock(), db.session() as connection:
            if fresh:
                _forget(connection)
            db.set_meta(connection, KEY, json.dumps({
                "origin": origin, "ca": ca, "token": item["token"], "collection": item["name"], "id": item["id"], "account": account,
                "role": item["role"], "linked_at": timeutil.now_iso()}))
        registry.view_only(target, item["role"] == "lecteur")
        trigger()


def _put_away(user_id, empty, first):
    with registry.session() as connection:  # la collection vide du premier lancement gênerait : rangée, restaurable
        connection.executemany("UPDATE collections SET archived_at=? WHERE id=?", [(timeutil.now_iso(), c) for c in empty])
    registry.update_user(user_id, active_collection=first)


def _empties(user_id):
    return [c["id"] for c in registry.visible(user_id) if not c["archived_at"] and c["role"] == "proprietaire" and _pristine(c["id"])]


# ---- avec un compte du serveur : identifiants, puis choix des collections --------------------------------
_pending = {}  # personne → connexion acceptée, en attente du choix (mémoire seulement)


def _own(collection_id, user_id):
    found = next((c for c in registry.visible(user_id) if c["id"] == collection_id), None)
    if not found or found["role"] != "proprietaire" or found["archived_at"]:
        raise LookupError("Collection introuvable.")
    return found


def sign_in(url, confirmed, username, password, collection, user_id):
    """Compte reconnu → ce qu'on peut choisir. `collection` : celle qui est affichée ici."""
    own = _own(collection, user_id)
    origin, info, ca = probe(url)
    if ca and fingerprint(ca) != confirmed:
        raise LinkError("Confirmez d'abord l'empreinte du certificat.")
    if not info.get("accounts"):
        raise LinkError(f"Ce serveur est en version {info.get('version')} : mettez-le à jour pour vous y connecter avec un compte, ou utilisez un code.")
    _recognise(origin, user_id)
    answer = _call({"origin": origin, "ca": ca, "token": ""}, "POST", "/api/appareils/connexion", {"username": username, "password": password})
    known = _locals(origin, user_id)
    usable = [c for c in answer["collections"] if config.PHONE or c["role"] != "lecteur"]
    _pending[user_id] = {"origin": origin, "ca": ca, "ticket": answer["ticket"], "known": {c["id"] for c in usable}}
    with db.use(collection):
        taken = bool(current())
    return {"account": answer["account"], "origin": origin, "can_create": answer["can_create"],
            "collections": [{**c, "here": known.get(c["id"])} for c in usable],
            "local": {"id": collection, "name": own["name"], "linked": taken, "empty": _pristine(collection)}}


def attach(collection, here, receive, name, user_id):
    """Applique le choix. `here` : « creer » (déposer la collection affichée dans une nouvelle du serveur), l'id d'une collection
    du serveur avec laquelle la réunir, ou None. `receive` : collections du serveur à recevoir à part. → celle à afficher."""
    own, pending = _own(collection, user_id), _pending.get(user_id)
    if not pending:
        raise LinkError("Connexion expirée : saisissez de nouveau votre mot de passe.")
    origin, ca = pending["origin"], pending["ca"]
    merged = here if here and here != "creer" else None
    receive = [c for c in dict.fromkeys(receive) if c != merged]
    if not {*receive, *([merged] if merged else [])} <= pending["known"]:
        raise LookupError("Collection introuvable.")
    if not here and not receive:
        raise LinkError("Choisissez au moins une collection.")
    known = _locals(origin, user_id)
    if here:
        with db.use(collection):
            if current():
                raise LinkError(f"« {own['name']} » est déjà synchronisée.")
            if merged in known:
                raise LinkError("Cette collection du serveur est déjà reliée à une autre collection d'ici.")
            backup.snapshot("avant-association", keep=2)  # d'abord : impossible, elle ne doit pas consommer le ticket
            if merged:  # un réglage venu du serveur peut couper MangaCollec ici : ce qu'il a apporté reste
                library.keep_imported()
    empty = _empties(user_id) if config.PHONE and receive else []
    _pending.pop(user_id, None)
    answer = _call({"origin": origin, "ca": ca, "token": ""}, "POST", "/api/appareils/rattacher", {
        "ticket": pending["ticket"], "name": name, "collections": [*([merged] if merged else []), *receive], "create": own["name"] if here == "creer" else None})
    asked, first = {*receive, merged}, None
    for item in answer["collections"]:
        mine = item["id"] == merged or item["id"] not in asked
        target = collection if mine else known.get(item["id"]) or registry.create_collection(user_id, item["name"])
        _attach(target, origin, ca, item, answer["account"], mine or item["id"] not in known)
        first = collection if here else first or target
    if not first:
        raise LinkError("Le serveur n'a ouvert aucune collection.")
    _put_away(user_id, [c for c in empty if c != first], first)
    return first


def join(url, code, confirmed=None, name="Téléphone Android", user_id=registry.OWNER):
    """Invitation d'un compte : chaque collection de ce compte arrive dans une collection de ce téléphone. → la première."""
    origin, _, ca = probe(url)
    if ca and fingerprint(ca) != confirmed:
        raise LinkError("Confirmez d'abord l'empreinte du certificat.")
    _recognise(origin, user_id)
    answer = _call({"origin": origin, "ca": ca, "token": ""}, "POST", "/api/appareils/rejoindre", {"code": code, "name": name})
    if not answer["collections"]:
        raise LinkError("Aucune collection n'est ouverte à ce compte pour le moment.")
    known, empty, first = _locals(origin, user_id), _empties(user_id), None
    for item in answer["collections"]:
        target = known.get(item["id"]) or registry.create_collection(user_id, item["name"])
        _attach(target, origin, ca, item, answer["account"], item["id"] not in known)
        first = first or target
    _put_away(user_id, empty, first)
    return first


def quit_viewed(collection_id, user_id):
    """Retire de ce téléphone une collection seulement consultée. La dernière partie, une collection à soi est rouverte."""
    from . import erase  # erase importe ce module
    registry.view_only(collection_id, False)
    others = [c for c in registry.visible(user_id) if c["id"] != collection_id]
    with registry.session() as connection:
        if others and all(c["archived_at"] for c in others):
            connection.execute("UPDATE collections SET archived_at=NULL WHERE id=?", (others[0]["id"],))
        connection.execute("UPDATE collections SET archived_at=? WHERE id=?", (timeutil.now_iso(), collection_id))
    found = registry.collection(collection_id)
    erase.erase(found, found["name"])


COPY = "showcase_copy"  # dernière vitrine reçue du serveur (JSON), sur le téléphone d'un Viewer


def _viewing(link):
    """Téléphone rattaché à un compte : son droit sur le serveur a pu changer. → True s'il consulte seulement."""
    if not link.get("account"):
        return False
    state_now = _call(link, "GET", "/api/appareils/compte")
    if state_now["role"] != link["role"]:
        link["role"] = state_now["role"]
        with db.session() as connection:
            db.set_meta(connection, KEY, json.dumps(link))
        if config.PHONE:
            registry.view_only(db.COLLECTION.get(), link["role"] == "lecteur")
    if link["role"] == "lecteur" and not config.PHONE:
        raise LinkError(f"Le compte {link['account']} ne peut plus que consulter cette collection {_names()['on_there']} : l'échange est arrêté.")
    return link["role"] == "lecteur"


def _pull_showcase(link):
    """Vitrine d'un Viewer, telle que le serveur la donne. → True si elle a changé."""
    body = json.dumps(_call(link, "GET", "/api/appareils/vitrine"), ensure_ascii=False)
    with db.session() as connection:
        changed = db.get_meta(connection, COPY) != body
        if changed:
            db.set_meta(connection, COPY, body)
    for name in {n for n in _COVER.findall(body) if not covers.path_of(n)}:
        try:
            with _open(link["origin"], f"/api/appareils/echange/couverture/{name}", link.get("ca"), link["token"]) as response:
                covers.receive(name, _body(response))
        except (urllib.error.HTTPError, ValueError):
            log.info("Couverture %s absente du serveur", name)
    return changed


def leave():
    link = current()
    if link:
        with contextlib.suppress(LinkError, records.Stale):  # serveur absent : le jeton se révoque aussi depuis le serveur
            _call(link, "DELETE", "/api/appareils/echange/moi")
        with _run_lock(), db.session() as connection:
            _forget(connection)


def farewell(server):
    """Collection du téléphone supprimée : le serveur oublie cette association. Injoignable, le jeton s'y retire à la main."""
    with contextlib.suppress(LinkError, records.Stale):
        _call(server, "DELETE", "/api/appareils/echange/moi")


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


def _align(link, mine, theirs, base):
    """Tome ajouté à la main puis cité par la source (app/rejoin.py) : si un seul des deux appareils a réuni les deux fiches,
    l'autre le fait d'abord. Comparés avant, une note modifiée ici et déplacée là-bas passerait pour supprimée d'un côté.
    De même si l'autre a supprimé l'ancien tome : ce qui lui était attaché s'efface alors du tome de la source, qui reste."""
    def alone(a, b):
        found = [k for k in a["external_ids"] if k.startswith("volume|") and k.endswith(f"|{rejoin.SOURCE}") and k not in b["external_ids"]]
        return {k: k.split("|")[1] for k in found if k.split("|")[1] in b["volumes"] or k.split("|")[1] in base["volumes"]}
    learn, teach = alone(theirs, mine), alone(mine, theirs)
    if not learn and not teach:
        return False
    if learn:
        rows = _fetch(link, [("external_ids", k) for k in learn], theirs)
        into = [r["external_id"] for r in rows["external_ids"].values() if r["external_id"] not in mine["volumes"]]
        rows.update(_fetch(link, [("volumes", v) for v in into], theirs))
        backup.snapshot("pre-fusion", keep=3)
        with db.session() as connection:
            records.apply(connection, rows, {t: dict.fromkeys(items) for t, items in rows.items()})
        rejoin.run({"copy": "faite"})
    if teach:
        with db.session() as connection:
            rows = records.read(connection, {"external_ids": list(teach)})
            into = [r["external_id"] for r in rows["external_ids"].values() if r["external_id"] not in theirs["volumes"]]
            rows.update(records.read(connection, {"volumes": into}))
        _call(link, "POST", "/api/appareils/echange/ecrire", {"changes": rows, "expected": {t: dict.fromkeys(items) for t, items in rows.items()}})
    with db.session() as connection:
        moved = rejoin.known(connection)
        for old in {*learn.values(), *teach.values()}:
            _move_base(connection, old, moved[old])
    return True


def _move_base(connection, old, new):
    """Les deux appareils ont déplacé ce qui était attaché à l'ancien tome : leur dernier état commun aussi."""
    rows = connection.execute("SELECT * FROM sync_base WHERE tbl<>'external_ids' AND instr(key || COALESCE(content, ''), ?)", (old,)).fetchall()
    for row in rows:
        connection.execute("DELETE FROM sync_base WHERE tbl=? AND key=?", (row["tbl"], row["key"]))
        key = row["key"].replace(old, new)
        taken = key != row["key"] and connection.execute("SELECT 1 FROM sync_base WHERE tbl=? AND key=?", (row["tbl"], key)).fetchone()
        if row["content"] and row["tbl"] != "volumes" and not taken:
            _set_base(connection, row["tbl"], key, json.loads(row["content"].replace(old, new)))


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
            elif records.TABLES[table].conflict == "mirror":  # connecteurs : un serveur relié garde les siens
                if config.PHONE and there is not None and there != before:
                    pull.append((table, key))
            elif here == before:
                pull.append((table, key))
            elif there == before:
                push.append((table, key))
            else:
                both.append((table, key))
    return agreed, pull, push, both


CACHES = ("prices", "price_history")  # relevés automatiques : leur changement n'est pas une modification de l'utilisateur


def _hold(link, mine, theirs, base, agreed, pull, push, both):
    """Tome supprimé d'un seul côté (app/removal.py) : si l'autre a touché entre-temps à ce qui lui est attaché (note, prêt,
    achat…), l'ensemble attend le choix de l'utilisateur. Fiche par fiche, un prêt ajouté là-bas survivrait à son tome."""
    held, volumes = [], [k for k in base["volumes"] if k.startswith(records.LOCAL) and (k in mine["volumes"]) != (k in theirs["volumes"])]
    if not volumes:
        return agreed, pull, push, both, held
    changed = pull + push + both
    here = [(t, k) for t, k in changed if k in mine[t]]
    remote = _fetch(link, [(t, k) for t, k in changed if k not in mine[t] or (t, k) in both], theirs)
    with db.session() as connection:
        local = records.read(connection, _grouped(here))
    if any(records.fingerprint(local.get(t, {}).get(k) or {}) != mine[t][k] for t, k in here):
        raise records.Stale("téléphone")
    for volume_id in volumes:
        kept_here = volume_id in mine["volumes"]
        source, index = (local, mine) if kept_here else (remote, theirs)
        content = {(t, k): source.get(t, {}).get(k) for t, k in changed if k in index[t]}
        names = {volume_id} | {k for (t, k), c in content.items() if t == "copies" and c and c["volume_id"] == volume_id}
        attached = [(t, k) for (t, k), c in content.items()
                    if volume_id in str(list((c or {}).values())) or any(n in k for n in names)]
        touched = set(push if kept_here else pull) | set(both)
        if any(p in touched and p[0] not in CACHES for p in attached):
            held.append((volume_id, [(t, k, local.get(t, {}).get(k), remote.get(t, {}).get(k)) for t, k in attached]))
            pull, push, both = ([p for p in pairs if p not in attached] for pairs in (pull, push, both))
        else:  # relevés de prix faits depuis : ils partent avec le tome
            pull, push, both = ([p for p in pairs if p not in attached] for pairs in (pull, push, both))
            pull, push = (pull + attached, push) if kept_here else (pull, push + attached)
    return agreed, pull, push, both, held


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


# ---- ventes que l'autre côté contredit --------------------------------------------------------------
DOUBT = "a-verifier|"  # clé d'un écart né de deux fiches différentes, chacune valable de son côté


def _reducing(connection, changes, other):
    """Ce qu'un côté a fait sortir du stock : {tome: [(action, clé, texte)]}. Une fiche fusionnée n'est d'aucun côté."""
    found = {}
    for table in ("sales", "local_possessions", "possessions", "copies"):
        for key, content in changes.get(table, {}).items():
            if key in other.get(table, {}):
                continue
            if table == "sales" and content and not content["cancelled_at"]:
                found.setdefault(content["volume_id"], []).append(("vente", content["copy_uid"], "exemplaire vendu"))
            elif table == "local_possessions" and not (content and content["owned"]) or table == "possessions" and content is None:
                found.setdefault(key, []).append(("possession", key, "premier exemplaire retiré"))
            elif table == "copies" and content is None:
                row = connection.execute("SELECT content FROM sync_base WHERE tbl='copies' AND key=?", (key,)).fetchone()
                if row and row[0]:
                    found.setdefault(json.loads(row[0])["volume_id"], []).append((None, key, "exemplaire supprimé"))
    return found


def _doubts(connection, outgoing, incoming):
    """Écarts entre fiches différentes, après échange : tome vidé par une vente d'un côté et un retrait de l'autre ;
    exemplaire vendu d'un côté, prêté de l'autre. Rien n'est défait : l'utilisateur tranche (`resolve`)."""
    ours, theirs = _reducing(connection, outgoing, incoming), _reducing(connection, incoming, outgoing)
    result = []

    def add(key, volume_id, why, mine, other):
        def side(actions):
            return {"volume_id": volume_id, "Modification": ", ".join(dict.fromkeys(a[2] for a in actions))}
        result.append(("sales", DOUBT + key, ["Modification"], side(mine), side(other), {
            "why": why, "undo": {"telephone": [a[:2] for a in mine], "serveur": [a[:2] for a in other]}}))
    for volume_id in ours.keys() & theirs.keys():
        actions = ours[volume_id] + theirs[volume_id]
        if any(a[0] == "vente" for a in actions) and not sales.stock(connection, [volume_id])[volume_id]:
            add(volume_id, volume_id, "plus aucun exemplaire", ours[volume_id], theirs[volume_id])
    for side in (ours, theirs):
        for volume_id, actions in side.items():
            for action in actions:
                who = action[0] == "vente" and sales.active(connection, action[1]) and sales.borrower(connection, action[1])
                if who:
                    pair = [action], [("pret", action[1], f"exemplaire prêté à {who}")]
                    add(action[1], volume_id, "exemplaire prêté", *(pair if side is ours else pair[::-1]))
    return result


def _still_doubtful(connection, row):
    """L'écart en attente existe-t-il encore ? La vente a pu être annulée ou le prêt rendu entre-temps."""
    undo = json.loads(row["merged"])["undo"]
    actions = undo["telephone"] + undo["serveur"]
    sold = [uid for kind, uid in actions if kind == "vente" and sales.active(connection, uid)]
    if any(kind == "pret" for kind, _ in actions):
        return any(sales.borrower(connection, uid) for uid in sold)
    volume_id = json.loads(row["mine"])["volume_id"]
    return bool(sold) and not sales.stock(connection, [volume_id])[volume_id]


def _undo(connection, actions):
    for kind, key in actions:
        if kind == "vente":
            sale = sales.active(connection, key)
            if sale:
                sales.cancel(connection, sale["uid"])
        elif kind == "possession":
            connection.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,1,?)", (key, timeutil.now_iso()))
        elif kind == "pret":
            connection.execute("UPDATE loans SET returned_at=? WHERE copy_uid=? AND returned_at IS NULL", (timeutil.today(), key))


def _pass(link, answer=None, align=True):
    """Un aller-retour. → nombre de fiches échangées."""
    mine = records.index()
    with db.session() as connection:
        base = _base(connection)
    first = not any(base.values())
    info = _call(link, "POST", "/api/appareils/echange/comparer", {
        "schema_version": migrations.LATEST, "version": config.APP_VERSION,
        "digests": {t: records.digest(keys) for t, keys in mine.items()}})
    state["apk"] = info.get("apk")
    if config.PHONE and info.get("mangacollec_user") and info["mangacollec_user"] != runtime.mangacollec_user():
        with db.session() as connection:  # le compte se change sur le serveur : le téléphone le suit
            db.set_meta(connection, "mangacollec_user", info["mangacollec_user"])
    theirs = {t: mine[t] if info["tables"].get(t) is None else info["tables"][t] for t in records.TABLES}
    if first:
        twins = _fetch(link, [(t, k) for t in records.TWINS for k in theirs[t]], theirs)
        with db.session() as connection:
            records.adopt_twins(connection, twins)
        mine = records.index()
    if align and _align(link, mine, theirs, base):
        return 1  # recommencer la comparaison
    agreed, pull, push, both, held = _hold(link, mine, theirs, base, *_compare(mine, theirs, base))

    for direction, pairs, there in (("recus", pull, theirs), ("envoyes", push, mine)):
        lost = _mass([(t, k) for t, k in pairs if k not in there[t]], base)
        if lost and answer == "garder":
            with db.session() as connection:  # oublier l'état commun : ces fiches redeviennent nouvelles pour l'autre côté
                connection.executemany("DELETE FROM sync_base WHERE tbl=? AND key=?", lost)
            raise records.Stale("base")
        if lost and answer != "suivre":
            state["blocked"] = {"direction": direction, "count": len(lost)}
            raise LinkError(f"{len(lost)} fiches ont disparu " + _names()["of_there" if direction == "recus" else "from_here"]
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
    for volume_id, attached in held:
        a, b = next((a, b) for t, k, a, b in attached if (t, k) == ("volumes", volume_id))
        conflicts.append(("volumes", volume_id, [], a, b, {"attached": attached}))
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
            if (table, key) == ("settings", "character_progress"):
                merged, clashes = records.merge_progress(a, b), []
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
        doubts = _doubts(connection, outgoing, incoming)
        for table, key in agreed:
            _set_base(connection, table, key, own.get(table, {}).get(key))
        for changes in (outgoing, incoming):
            for table, items in changes.items():
                for key, content in items.items():
                    if (table, key) not in left:
                        _set_base(connection, table, key, content)
        kept = {(t, k) for t, k, *_ in conflicts}
        for row in connection.execute("SELECT * FROM sync_conflicts").fetchall():
            pair = row["tbl"], row["key"]
            if pair not in kept and not (row["key"].startswith(DOUBT) and _still_doubtful(connection, row)):
                connection.execute("DELETE FROM sync_conflicts WHERE tbl=? AND key=?", pair)
        for table, key, fields, a, b, merged in conflicts + doubts:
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
    return not any(db.path().parent.glob(f"backups/pre-synchro-{today}-*.db"))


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


def _late_side(link):
    """Qui mettre à jour : « application » ou « serveur » ; None si le serveur ne le dit pas."""
    with contextlib.suppress(LinkError):
        schema = _presented(link["origin"], link.get("ca")).get("schema")
        if isinstance(schema, int) and schema != migrations.LATEST:
            return "application" if schema > migrations.LATEST else "serveur"
    return None


def run(answer=None):
    """Échange complet ; True si tout est à jour. Un seul à la fois. Ne lève pas : l'erreur est dans `state`."""
    link = current()
    if not link or not _run_lock().acquire(blocking=False):
        return False
    state.update(running=True, sent=0, received=0)
    missed = False  # une fiche écrite ici après la dernière comparaison
    try:
        moved, tries = 0, 0
        viewing = _viewing(link)
        if viewing:
            moved = _pull_showcase(link)
        for turn in range(0 if viewing else 8):
            compared = records.index()
            try:
                count = _pass(link, answer, align=turn < 4)  # réunion impossible d'un côté : échanger quand même
            except records.Stale:  # quelqu'un a écrit entre-temps : comparer de nouveau
                tries += 1
                if tries == 4:
                    raise LinkError("La collection change sans cesse : nouvel essai dans quelques minutes.") from None
                continue
            moved += count
            if not count:
                break
        if not viewing and (moved or not _last["covers"]):
            _exchange_covers(link)
            _last["covers"] = True
        missed = not viewing and records.index() != compared
        now = time.monotonic()
        state.update(error=None, outdated=None, last_ok=timeutil.now_iso(), revision=state["revision"] + bool(moved))
        if moved or not _last["saved"] or now - _last["saved"] > 1800:
            _last["saved"] = now
            with db.session() as connection:
                db.set_meta(connection, "server_link_ok", state["last_ok"])
        return True
    except (LinkError, urllib.error.HTTPError) as error:
        late = _late_side(link) if isinstance(error, Outdated) else None
        text = str(error)
        if isinstance(error, Outdated) and not config.PHONE:
            text = f"Versions différentes : mettez {_names()['here' if late == 'application' else 'there']} à jour. Vos modifications restent ici et partiront au prochain échange."
        state.update(error=text, outdated=late)
    except backup.CopyFailed:
        state["error"] = (f"Stockage {_names()['of_here']} plein : la copie de sécurité d'avant l'échange n'a pas pu être faite. Libérez de l'espace, "
                          f"l'échange reprendra. Rien n'a été modifié {_names()['on_here']}.")
    except Exception:  # noqa: BLE001 - un échange raté ne doit jamais arrêter l'application
        log.exception("Synchronisation interrompue")
        state["error"] = "Synchronisation interrompue par une erreur (détail dans le diagnostic)."
    finally:
        with db.session() as connection:
            _last.update(version=db.data_version(connection), at=time.monotonic())
        state["running"] = False
        _run_lock().release()
        if missed:
            trigger()
    return False


def _worker():
    while _again["wanted"]:
        _again["wanted"] = False
        run()


def trigger():
    """Échange en arrière-plan ; demandé pendant un échange, un autre suivra."""
    if not linked():
        return
    waiting = _again["wanted"]
    _again["wanted"] = True
    if not waiting and not state["running"]:
        db.spawn(_worker, "synchro")


def trigger_all():
    """Application ouverte ou quittée : chaque collection associée échange avec son serveur."""
    for collection in registry.active_collections():
        with db.use(collection):
            trigger()


def tick():
    """Chaque minute : échange si quelque chose a changé ici, sinon toutes les cinq minutes."""
    with db.session() as connection:
        version = db.data_version(connection)
    late = time.monotonic() - _last["at"] > CHECK_SECONDS
    if late or (version != _last["version"] and not state["error"]):
        trigger()


# ---- écarts --------------------------------------------------------------------------------------
# Action d'un côté → (ce qu'elle devient si on garde ce côté, si on garde l'autre).
_OUTCOMES = {"vente": ("la vente reste", "la vente est annulée et l'exemplaire revient en stock"),
             "possession": ("le premier exemplaire reste retiré", "le premier exemplaire revient dans la collection"),
             "pret": ("le prêt reste en cours", "le prêt est noté rendu aujourd'hui"),
             None: ("l'exemplaire supprimé ne revient pas", "l'exemplaire supprimé ne revient pas")}


def _effects(connection, row, mine, theirs, merged):
    """Ce que fait chaque choix, dit avant de choisir : {telephone, serveur}."""
    sides, names = ("telephone", "serveur"), _names()
    if row["key"].startswith(DOUBT):
        def outcome(kept):
            parts = [_OUTCOMES[kind][side != kept] for side in sides for kind, _ in merged["undo"][side]]
            return ", ".join(dict.fromkeys(parts)) + "."
        return {side: outcome(side) for side in sides}
    if mine is not None and theirs is not None:
        return {"telephone": f"ces valeurs {names['of_here']} remplacent celles {names['of_there']}.",
                "serveur": f"ces valeurs {names['of_there']} remplacent celles {names['of_here']}."}
    if merged and "attached" in merged:
        gone = "telephone" if mine is None else "serveur"
        return {side: "le tome et tout ce qui lui est attaché sont " + ("supprimés des deux côtés." if side == gone else "gardés des deux côtés.") for side in sides}
    changed, gone = ("telephone", "serveur") if theirs is None else ("serveur", "telephone")
    sold = row["tbl"] == "copies" and sales.active(connection, row["key"])
    return {changed: f"la fiche est remise sur {names['there' if theirs is None else 'here']}.",
            gone: f"la fiche est supprimée {names['of_here' if theirs is None else 'of_there']}." + (
                " Sa vente reste comptée, marquée « à vérifier »." if sold else "")}


def _volume_label(connection, volume):
    """Le tome supprimé ici n'est plus dans cette base : son nom se lit dans sa fiche."""
    series = connection.execute("SELECT s.title FROM editions e JOIN series s ON s.id=e.series_id WHERE e.id=?", (volume["edition_id"],)).fetchone()
    return f"Tome · {series[0] if series else 'série inconnue ici'} — tome {volume['number'] if volume['number'] is not None else volume['title'] or '?'}"


def conflicts():
    with db.session() as connection:
        result = []
        for row in connection.execute("SELECT * FROM sync_conflicts ORDER BY found_at, tbl, key").fetchall():
            mine, theirs, merged = (json.loads(row[c]) for c in ("mine", "theirs", "merged"))
            label = records.describe(connection, row["tbl"], row["key"], mine or theirs)
            if merged and "attached" in merged:
                label = _volume_label(connection, mine or theirs)
            if row["key"].startswith(DOUBT):
                label = label.replace("Vente", f"Vente à vérifier, {merged['why']}", 1)
            result.append({"table": row["tbl"], "key": row["key"], "label": label,
                           "deleted": "telephone" if mine is None else "serveur" if theirs is None else None,
                           "fields": [{"name": f, "mine": mine.get(f), "theirs": theirs.get(f)} for f in json.loads(row["fields"])],
                           "effects": _effects(connection, row, mine, theirs, merged)})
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
            if ref.startswith(DOUBT):  # garder un côté = défaire ce que l'autre a fait
                _undo(connection, merged["undo"]["serveur" if choice == "telephone" else "telephone"])
            elif mine is not None and theirs is not None:
                chosen = {**merged, **{f: (mine if choice == "telephone" else theirs).get(f) for f in json.loads(row["fields"])}}
                records.apply(connection, {name: {ref: chosen}}, {name: {ref: records.fingerprint(mine)}})
                _set_base(connection, name, ref, theirs)  # seul le choix diffère encore du serveur : il sera envoyé
            else:
                # Garder un côté = faire comme si l'autre n'avait rien changé depuis l'état commun.
                for t, k, a, b in (merged or {}).get("attached") or [(name, ref, mine, theirs)]:
                    _set_base(connection, t, k, b if choice == "telephone" else a)
            connection.execute("DELETE FROM sync_conflicts WHERE tbl=? AND key=?", (name, ref))
    state["revision"] += 1
    trigger()
    return len(rows)


# ---- routes ------------------------------------------------------------------------------------------
def allowed(request):
    """Sur un serveur, relier une collection fait appeler une adresse choisie, réseau local compris : à l'administrateur."""
    if config.PHONE:
        return True
    user = auth.current_user(request)
    return bool(user) and user["role"] == "admin"


def phone_or_admin(request: Request):
    if request.method != "GET" and not allowed(request):
        raise HTTPException(status_code=403, detail="Réservé à l'administrateur du serveur.")


router = APIRouter(prefix="/api/liaison", dependencies=[Depends(auth.require_user), Depends(phone_or_admin)])


def _guard(function, *args):
    try:
        return function(*args)
    except LinkError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("")
def link_read(request: Request):
    return link_state(request)


def link_state(request=None):
    link = current()
    hub = urllib.parse.urlsplit(config.HUB)
    with db.session() as connection:
        count = connection.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0]
        saved = db.get_meta(connection, "server_link_ok")
    apk = state["apk"]
    return {"linked": bool(link), "origin": link and link["origin"], "server_collection": link and link.get("collection"), "account": link and link.get("account"), "conflicts": count, "version": config.APP_VERSION,
            **{k: state[k] for k in ("running", "error", "sent", "received", "blocked", "outdated", "revision")},
            "last_ok": (state["last_ok"] or saved) if link else None, "allowed": request is None or allowed(request),
            "hub": {"name": "ManaKura.fr", "origin": config.HUB, "here": not config.PHONE and request is not None and request.headers.get("host", "").split(":")[0].lower() == hub.hostname},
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


class JoinInput(PairInput):
    code: str = Field(min_length=16, max_length=30)


@router.post("/rejoindre", status_code=201)
def link_join(values: JoinInput, request: Request):
    if not config.PHONE:  # un serveur se relie avec un compte ou un code
        raise HTTPException(status_code=404)
    return {"collection": _guard(join, values.url, values.code, values.fingerprint, values.name, auth.current_user(request)["id"])}


class SignInInput(ProbeInput):
    fingerprint: Optional[str] = Field(default=None, max_length=100)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    collection: str = Field(min_length=1, max_length=40)


@router.post("/connexion")
def link_sign_in(values: SignInInput, request: Request):
    return _guard(sign_in, values.url, values.fingerprint, values.username, values.password, values.collection, auth.current_user(request)["id"])


class AttachInput(BaseModel):
    collection: str = Field(min_length=1, max_length=40)
    here: Optional[str] = Field(default=None, max_length=40)
    receive: list[str] = Field(default_factory=list, max_length=registry.MAX_COLLECTIONS)
    name: str = Field(default="Téléphone Android", min_length=1, max_length=60)


@router.post("/rattacher", status_code=201)
def link_attach(values: AttachInput, request: Request):
    return {"collection": _guard(attach, values.collection, values.here, values.receive, values.name, auth.current_user(request)["id"])}


@router.delete("")
def link_leave():
    leave()
    return {"status": "ok"}


class RunInput(BaseModel):
    answer: Optional[Literal["suivre", "garder"]] = None


@router.post("/echanger")
def link_run(values: RunInput, request: Request):
    run(values.answer)
    return link_state(request)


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
