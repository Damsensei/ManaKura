"""Appareils associés (téléphones, autres serveurs), côté serveur : code ou compte, jetons et échange de fiches (app/records.py).

L'utilisateur connecté demande un code (10 minutes, un seul usage), le saisit dans l'application, qui
reçoit un jeton propre à ce téléphone, révocable ici. Le serveur ne garde que l'empreinte du jeton et
ne contacte jamais un téléphone. Toute écriture est refusée si une fiche a changé depuis la
comparaison faite par le téléphone : rien n'est écrasé sans qu'il l'ait vu."""
import hashlib
import hmac
import ipaddress
import secrets
import threading
import time
from collections import deque
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import auth, backup, characters, config, covers, db, migrations, mobile, records, registry, rejoin, runtime, timeutil, vitrine
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sans I, L, O, 0, 1
CODE_LENGTH = 10
CODE_SECONDS = 600
# Essais erronés par tranche de 10 minutes, par adresse puis pour tout le serveur. Au-delà, plus aucun code n'est
# examiné, mais aucun n'est annulé. Recherche au hasard : au pire 300 essais pendant la vie d'un code, sur 31^10
# valeurs, soit moins d'une chance sur 2 700 milliards (docs/SECURITY.md).
MAX_TRIES = 5
MAX_TRIES_ALL = 300
_lock = threading.Lock()
_failures = deque()  # (heure, adresse), MAX_TRIES_ALL au plus
_tickets = {}  # empreinte → {user, expires} : compte reconnu, collections pas encore choisies
MAX_TICKETS = 500
_codes = {}  # collection → {value, expires} : le code dit à quelle collection le téléphone s'associe


def new_code():
    with _lock:
        value = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        _codes[db.COLLECTION.get()] = {"value": value, "expires": time.time() + CODE_SECONDS}
        return value


def forget_code(collection):
    """Code demandé mais pas encore saisi."""
    with _lock:
        _codes.pop(collection, None)


def forget_codes(user_id):
    """Compte désactivé ou mot de passe remplacé : ses codes et son invitation en attente meurent, même s'il est réactivé ensuite."""
    registry.invite(user_id)
    with _lock:
        for ticket in [t for t, known in _tickets.items() if known["user"] == user_id]:
            del _tickets[ticket]
    owned = {c["id"] for c in registry.visible(user_id) if c["role"] == "proprietaire"}
    with _lock:
        for collection in owned:
            _codes.pop(collection, None)


class TooManyTries(Exception):
    pass


def _source(address):
    """Une box ou un hébergeur dispose de tout un /64 en IPv6 : ses adresses comptent pour une."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    if ip.version == 6 and not ip.ipv4_mapped:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip.version == 6 and ip.ipv4_mapped or ip)


def _clean(text):
    return "".join(c for c in text.upper() if c.isalnum())


def _check_tries(source):
    while _failures and _failures[0][0] <= time.time() - CODE_SECONDS:
        _failures.popleft()
    if len(_failures) >= MAX_TRIES_ALL or sum(1 for _, s in _failures if s == source) >= MAX_TRIES:
        raise TooManyTries


def _use_invitation(text, address):
    """Compte invité, une seule fois ; None si l'invitation ne vaut rien. Mêmes limites d'essais que les codes."""
    source = _source(address)
    with _lock:
        _check_tries(source)
    user_id = registry.take_invitation(_hash(_clean(text)))  # hors de `_lock` : le registre a le sien
    if not user_id:
        with _lock:
            _failures.append((time.time(), source))
    return user_id


def _use_code(text, address):
    """Collection visée, une seule fois ; None si le code ne vaut rien. TooManyTries avant même de le comparer."""
    typed, source = _clean(text), _source(address)
    with _lock:
        _check_tries(source)
        for collection, code in list(_codes.items()):
            if time.time() > code["expires"]:
                del _codes[collection]
            elif hmac.compare_digest(typed.encode(), code["value"].encode()):
                del _codes[collection]
                return collection
        _failures.append((time.time(), source))
    return None


INVITE_LENGTH = 16
INVITE_DAYS = 7


def new_invitation(user_id):
    """Code à usage unique qui rattache un téléphone à ce compte. Seule son empreinte est gardée ; il survit à un redémarrage."""
    code = "".join(secrets.choice(ALPHABET) for _ in range(INVITE_LENGTH))
    registry.invite(user_id, _hash(code), time.time() + INVITE_DAYS * 86400)
    return code


def detach(user_id, collection_id):
    """Ce compte n'ouvre plus cette collection : ses téléphones non plus, même si elle lui est rendue un jour."""
    digests = registry.account_devices(user_id)
    if not digests:
        return
    try:
        with db.use(collection_id), db.session() as connection:
            gone = [d for d in digests if connection.execute("DELETE FROM devices WHERE token_hash=?", (d,)).rowcount]
    except registry.DAMAGED as error:
        registry.mark_damaged(collection_id, error)
        return
    registry.unbind_devices(gone)


def forget_account(user_id):
    """Téléphones rattachés à ce compte : retirés partout, leurs jetons n'ouvrent plus rien. → leur nombre."""
    digests = registry.account_devices(user_id)
    for collection in registry.visible(user_id) if digests else ():
        try:
            with db.use(collection["id"]), db.session() as connection:
                connection.executemany("DELETE FROM devices WHERE token_hash=?", [(d,) for d in digests])
        except registry.DAMAGED as error:
            registry.mark_damaged(collection["id"], error)
    registry.unbind_devices(digests)
    registry.invite(user_id)
    return len(digests)


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def require_device(request: Request):
    """Téléphone de la requête ; sa collection a déjà été trouvée par son jeton (app/access.py)."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    with db.session() as connection:
        row = connection.execute("SELECT * FROM devices WHERE token_hash=?", (_hash(token.strip()),)).fetchone()
        if scheme.lower() != "bearer" or row is None:
            raise HTTPException(status_code=401, detail="Téléphone inconnu ou révoqué.")
        if (row["last_seen"] or "")[:16] != timeutil.now_iso()[:16]:
            connection.execute("UPDATE devices SET last_seen=? WHERE id=?", (timeutil.now_iso(), row["id"]))
    return dict(row)


Device = Depends(require_device)


def presentation():
    return {"app": "ManaKura", "version": config.APP_VERSION, "schema": migrations.LATEST, "apk": mobile.apk_info(),
            "mangacollec_user": runtime.mangacollec_user(), "collection": registry.collection(db.COLLECTION.get())["name"]}


# ---- gestion (session de l'utilisateur) ---------------------------------------------------------
@router.get("/api/appareils", dependencies=Auth)
def devices_list():
    with db.session() as connection:
        return [dict(r) for r in connection.execute("SELECT id, name, created_at, last_seen, version FROM devices ORDER BY created_at")]


@router.post("/api/appareils/code", dependencies=Auth)
def devices_code():
    code = new_code()
    return {"code": f"{code[:5]}-{code[5:]}", "minutes": CODE_SECONDS // 60}


@router.delete("/api/appareils/{device_id}", dependencies=Auth)
def devices_revoke(device_id: str):
    with db.session() as connection:
        row = connection.execute("SELECT token_hash FROM devices WHERE id=?", (device_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Téléphone inconnu.")
        connection.execute("DELETE FROM devices WHERE id=?", (device_id,))
    registry.unbind_devices([row["token_hash"]])
    return {"status": "ok"}


class PairInput(BaseModel):
    code: str = Field(min_length=8, max_length=20)
    name: str = Field(min_length=1, max_length=60)


@router.post("/api/appareils/associer", status_code=201)
def devices_pair(values: PairInput, request: Request):
    """Public : seul un code valide, demandé par l'utilisateur connecté, donne un jeton."""
    try:
        collection = _use_code(values.code, request.client.host if request.client else "?")
    except TooManyTries:
        raise HTTPException(status_code=429, detail="Trop de codes erronés : réessayez dans 10 minutes, avec un nouveau code.") from None
    if not collection:
        raise HTTPException(status_code=403, detail="Code inconnu ou expiré : demandez-en un nouveau sur le serveur.")
    token, device_id = "md_" + secrets.token_urlsafe(32), secrets.token_hex(8)
    with db.use(collection):
        with db.session() as connection:
            connection.execute("INSERT INTO devices(id, name, token_hash, created_at) VALUES(?,?,?,?)",
                               (device_id, values.name.strip() or "Téléphone", _hash(token), timeutil.now_iso()))
        return {"token": token, "device": device_id, "id": collection, **presentation()}


# ---- téléphone d'un Utilisateur ou d'un Viewer ------------------------------------------------------
@router.post("/api/comptes/{user_id}/invitation", dependencies=Auth, status_code=201)
def devices_invite(user_id: str):
    """Invitation à envoyer à la personne. Une seule est valable à la fois ; elle sert pour un téléphone."""
    row = registry.user(user_id)
    if not row or row["kind"] != "compte":
        raise HTTPException(status_code=404, detail="Compte inconnu.")
    if row["disabled_at"]:
        raise HTTPException(status_code=409, detail="Ce compte est désactivé.")
    if row["role"] not in registry.LINKED or not registry.visible(user_id):
        raise HTTPException(status_code=409, detail="Associez d'abord une collection à ce compte.")
    return {"code": new_invitation(user_id), "days": INVITE_DAYS}


class JoinInput(BaseModel):
    code: str = Field(min_length=INVITE_LENGTH, max_length=30)
    name: str = Field(min_length=1, max_length=60)


@router.post("/api/appareils/rejoindre", status_code=201)
def devices_join(values: JoinInput, request: Request):
    """Public : seule une invitation valide donne des jetons, un par collection du compte."""
    try:
        user_id = _use_invitation(values.code, request.client.host if request.client else "?")
    except TooManyTries:
        raise HTTPException(status_code=429, detail="Trop de codes erronés : réessayez dans 10 minutes.") from None
    row = registry.user(user_id) if user_id else None
    if not row or row["disabled_at"] or row["role"] not in registry.LINKED:
        raise HTTPException(status_code=403, detail="Invitation inconnue, expirée ou déjà utilisée : demandez-en une nouvelle.")
    given = _tokens(row, [c for c in registry.visible(user_id) if not c["archived_at"]], values.name)
    return {"app": "ManaKura", "version": config.APP_VERSION, "account": row["username"], "collections": given}


def _tokens(row, collections, name):
    """Un jeton par collection, rattaché à ce compte : son droit sera relu à chaque échange."""
    given = []
    for item in collections:
        token = registry.ACCOUNT_TOKEN + secrets.token_urlsafe(32)
        try:
            with db.use(item["id"]), db.session() as connection:
                connection.execute("INSERT INTO devices(id, name, token_hash, created_at) VALUES(?,?,?,?)", (
                    secrets.token_hex(8), f"{name.strip() or 'Téléphone'} ({auth.public_user(row)['username']})"[:120], _hash(token), timeutil.now_iso()))
        except registry.DAMAGED as error:
            registry.mark_damaged(item["id"], error)
            continue
        registry.bind_device(_hash(token), row["id"])
        given.append({"id": item["id"], "name": item["name"], "role": item["role"], "token": token})
    return given


# ---- téléphone ou serveur relié avec un compte --------------------------------------------------------
class SignInInput(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


def _may_create(row):
    return row["role"] == "admin" or row["role"] in registry.LINKED and row["role"] != "viewer" and registry.members_create()


@router.post("/api/appareils/connexion")
def devices_sign_in(values: SignInInput, request: Request):
    """Public : mêmes limites d'essais que la page de connexion. N'ouvre aucune session : un ticket de 10 minutes, à usage
    unique, qui sert seulement à choisir les collections (`rattacher`)."""
    _, row = auth.attempt(values.username, values.password, request.client.host if request.client else "?")
    row = row or registry.user(registry.OWNER)
    ticket = secrets.token_urlsafe(32)
    with _lock:
        for known in [t for t, v in _tickets.items() if v["expires"] < time.time()]:
            del _tickets[known]
        if len(_tickets) >= MAX_TICKETS:
            del _tickets[min(_tickets, key=lambda t: _tickets[t]["expires"])]
        _tickets[_hash(ticket)] = {"user": row["id"], "expires": time.time() + CODE_SECONDS}
    return {"app": "ManaKura", "version": config.APP_VERSION, "account": auth.public_user(row)["username"], "ticket": ticket,
            "can_create": _may_create(row),
            "collections": [{k: c[k] for k in ("id", "name", "role")} for c in registry.visible(row["id"]) if not c["archived_at"]]}


class AttachInput(BaseModel):
    ticket: str = Field(min_length=20, max_length=100)
    name: str = Field(min_length=1, max_length=60)
    collections: list[str] = Field(default_factory=list, max_length=registry.MAX_COLLECTIONS)
    create: Optional[str] = Field(default=None, max_length=60)


@router.post("/api/appareils/rattacher", status_code=201)
def devices_attach(values: AttachInput):
    """Public : seul le ticket d'un compte reconnu donne des jetons. `create` : nouvelle collection, vide, à ce compte ; elle
    arrive en premier dans la réponse."""
    with _lock:
        known = _tickets.pop(_hash(values.ticket), None)
    row = registry.user(known["user"]) if known and known["expires"] >= time.time() else None
    if not row or row["disabled_at"]:
        raise HTTPException(status_code=403, detail="Connexion expirée : saisissez de nouveau votre mot de passe.")
    found = {c["id"]: c for c in registry.visible(row["id"]) if not c["archived_at"]}
    if not set(values.collections) <= set(found) or not (values.collections or values.create):
        raise HTTPException(status_code=404, detail="Collection introuvable.")
    wanted = [found[c] for c in dict.fromkeys(values.collections)]
    if values.create:
        name = " ".join(values.create.split())
        if not _may_create(row):
            raise HTTPException(status_code=403, detail="Sur ce serveur, seul l'administrateur crée des collections.")
        if sum(c["role"] == "proprietaire" for c in registry.visible(row["id"])) >= registry.MAX_COLLECTIONS:
            raise HTTPException(status_code=409, detail=f"{registry.MAX_COLLECTIONS} collections au maximum.")
        made = registry.create_collection(row["id"], name or "Ma collection")
        wanted.insert(0, next(c for c in registry.visible(row["id"]) if c["id"] == made))
    return {"app": "ManaKura", "version": config.APP_VERSION, "account": auth.public_user(row)["username"], "collections": _tokens(row, wanted, values.name)}


class OptionsInput(BaseModel):
    members_create: bool


@router.get("/api/serveur/options", dependencies=Auth)
def server_options():
    return {"members_create": registry.members_create()}


@router.put("/api/serveur/options", dependencies=Auth)
def server_options_set(values: OptionsInput):
    registry.set_meta("members_create", "1" if values.members_create else "0")
    return server_options()


@router.get("/api/appareils/compte")
def device_account(request: Request, device: dict = Device):
    """Droit actuel de ce téléphone : il a pu changer depuis l'invitation."""
    account = request.state.device_account
    return {"role": account["role"] if account else "proprietaire", "name": registry.collection(db.COLLECTION.get())["name"],
            "id": db.COLLECTION.get()}


@router.get("/api/appareils/vitrine")
def device_showcase(device: dict = Device):
    with db.session() as connection:
        return {**vitrine.full(connection), "character": characters.name_of(connection), "feminine": characters.feminine_of(connection),
                "identity": (db.get_setting(connection, characters.PATH) or [None])[-1]}


# ---- échange (jeton du téléphone) ----------------------------------------------------------------
class CompareInput(BaseModel):
    schema_version: int
    version: str = Field(max_length=20)
    digests: dict[str, str] = Field(default_factory=dict)


@router.post("/api/appareils/echange/comparer")
def exchange_compare(values: CompareInput, device: dict = Device):
    """Empreintes des fiches, seulement pour les tables qui diffèrent de celles du téléphone."""
    if values.schema_version != migrations.LATEST:
        older = "l'application" if values.schema_version < migrations.LATEST else "le serveur"
        raise HTTPException(status_code=409, detail=f"Versions différentes : mettez {older} à jour, puis synchronisez. "
                            "Vos modifications restent sur ce téléphone et partiront au prochain échange.")
    with db.session() as connection:
        connection.execute("UPDATE devices SET version=? WHERE id=? AND version IS NOT ?", (values.version, device["id"], values.version))
    return {**presentation(), "tables": {t: None if values.digests.get(t) == records.digest(keys) else keys
                                         for t, keys in records.index().items()}}


class ReadInput(BaseModel):
    keys: dict[str, list[str]]


@router.post("/api/appareils/echange/lire")
def exchange_read(values: ReadInput, device: dict = Device):
    try:
        with db.session() as connection:
            return records.read(connection, values.keys)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


class WriteInput(BaseModel):
    changes: dict[str, dict[str, Any]]
    expected: dict[str, dict[str, Optional[str]]]


@router.post("/api/appareils/echange/ecrire")
def exchange_write(values: WriteInput, request: Request, device: dict = Device):
    account, kept = request.state.device_account, []
    if account and not account["admin"] and "shops" in values.changes.get("settings", {}) and registry.owned_by_admin(db.COLLECTION.get()):
        del values.changes["settings"]["shops"]  # adresses visitées par le serveur : à l'administrateur (app/api_settings.py)
        kept = [("settings", "shops")]
    if device["snapshot_day"] != timeutil.today():
        backup.snapshot("pre-synchro")  # une copie par jour et par téléphone, avant sa première écriture
    try:
        with db.session() as connection:
            connection.execute("UPDATE devices SET snapshot_day=? WHERE id=?", (timeutil.today(), device["id"]))
            skipped = records.apply(connection, values.changes, values.expected)
        rejoin.run()  # tome ajouté sur le téléphone que la source d'ici connaît
        return {"skipped": [*skipped, *kept]}
    except records.Stale as error:
        raise HTTPException(status_code=412, detail="La collection a changé pendant l'échange.") from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/api/appareils/echange/couvertures")
def exchange_covers(names: list[str], device: dict = Device):
    """Parmi ces images, celles qui manquent ici."""
    return [n for n in names[:20000] if covers.NAME.match(n) and not covers.path_of(n)]


@router.get("/api/appareils/echange/couverture/{name}")
def exchange_cover(name: str, device: dict = Device):
    path = covers.path_of(name)
    if not path:
        raise HTTPException(status_code=404, detail="Image inconnue.")
    return FileResponse(path, media_type=covers.MEDIA_TYPES[name.rsplit(".", 1)[1]])


@router.put("/api/appareils/echange/couverture/{name}")
async def exchange_cover_put(name: str, request: Request, device: dict = Device):
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > covers.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image trop volumineuse.")
    try:
        await run_in_threadpool(covers.receive, name, bytes(data))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"status": "ok"}


@router.delete("/api/appareils/echange/moi")
def exchange_leave(device: dict = Device):
    """Le téléphone se dissocie lui-même."""
    return devices_revoke(device["id"])
