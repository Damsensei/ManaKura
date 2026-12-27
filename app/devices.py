"""Téléphones associés, côté serveur : code d'association, jetons et échange de fiches (app/records.py).

L'utilisateur connecté demande un code (10 minutes, un seul usage), le saisit dans l'application, qui
reçoit un jeton propre à ce téléphone, révocable ici. Le serveur ne garde que l'empreinte du jeton et
ne contacte jamais un téléphone. Toute écriture est refusée si une fiche a changé depuis la
comparaison faite par le téléphone : rien n'est écrasé sans qu'il l'ait vu."""
import hashlib
import hmac
import secrets
import threading
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import auth, backup, config, covers, db, migrations, mobile, records, registry, runtime, timeutil
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sans I, L, O, 0, 1
CODE_SECONDS = 600
MAX_TRIES = 5
_lock = threading.Lock()
_codes = {}  # collection → {value, expires, tries} : le code dit à quelle collection le téléphone s'associe


def new_code():
    with _lock:
        value = "".join(secrets.choice(ALPHABET) for _ in range(8))
        _codes[db.COLLECTION.get()] = {"value": value, "expires": time.time() + CODE_SECONDS, "tries": 0}
        return value


def forget_code(collection):
    """Code demandé mais pas encore saisi."""
    with _lock:
        _codes.pop(collection, None)


def forget_codes(user_id):
    """Compte désactivé ou mot de passe remplacé : ses codes en attente meurent, même s'il est réactivé ensuite."""
    owned = {c["id"] for c in registry.visible(user_id) if c["role"] == "proprietaire"}
    with _lock:
        for collection in owned:
            _codes.pop(collection, None)


def _use_code(text):
    """Collection visée, une seule fois ; None sinon. Une erreur compte pour tous les codes en attente : chacun est
    annulé après MAX_TRIES essais, d'où qu'ils viennent."""
    typed = "".join(c for c in text.upper() if c.isalnum())
    with _lock:
        for collection, code in list(_codes.items()):
            if time.time() > code["expires"]:
                del _codes[collection]
            elif hmac.compare_digest(typed.encode(), code["value"].encode()):
                del _codes[collection]
                return collection
            else:
                code["tries"] += 1
                if code["tries"] >= MAX_TRIES:
                    del _codes[collection]
    return None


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
    return {"app": "MangaTrack", "version": config.APP_VERSION, "schema": migrations.LATEST, "apk": mobile.apk_info(),
            "mangacollec_user": runtime.mangacollec_user(), "collection": registry.collection(db.COLLECTION.get())["name"]}


# ---- gestion (session de l'utilisateur) ---------------------------------------------------------
@router.get("/api/appareils", dependencies=Auth)
def devices_list():
    with db.session() as connection:
        return [dict(r) for r in connection.execute("SELECT id, name, created_at, last_seen, version FROM devices ORDER BY created_at")]


@router.post("/api/appareils/code", dependencies=Auth)
def devices_code():
    code = new_code()
    return {"code": f"{code[:4]}-{code[4:]}", "minutes": CODE_SECONDS // 60}


@router.delete("/api/appareils/{device_id}", dependencies=Auth)
def devices_revoke(device_id: str):
    with db.session() as connection:
        if not connection.execute("DELETE FROM devices WHERE id=?", (device_id,)).rowcount:
            raise HTTPException(status_code=404, detail="Téléphone inconnu.")
    return {"status": "ok"}


class PairInput(BaseModel):
    code: str = Field(min_length=8, max_length=20)
    name: str = Field(min_length=1, max_length=60)


@router.post("/api/appareils/associer", status_code=201)
def devices_pair(values: PairInput):
    """Public : seul un code valide, demandé par l'utilisateur connecté, donne un jeton."""
    collection = _use_code(values.code)
    if not collection:
        raise HTTPException(status_code=403, detail="Code inconnu ou expiré : demandez-en un nouveau sur le serveur.")
    token, device_id = "md_" + secrets.token_urlsafe(32), secrets.token_hex(8)
    with db.use(collection):
        with db.session() as connection:
            connection.execute("INSERT INTO devices(id, name, token_hash, created_at) VALUES(?,?,?,?)",
                               (device_id, values.name.strip() or "Téléphone", _hash(token), timeutil.now_iso()))
        return {"token": token, "device": device_id, **presentation()}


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
def exchange_write(values: WriteInput, device: dict = Device):
    if device["snapshot_day"] != timeutil.today():
        backup.snapshot("pre-synchro")  # une copie par jour et par téléphone, avant sa première écriture
    try:
        with db.session() as connection:
            connection.execute("UPDATE devices SET snapshot_day=? WHERE id=?", (timeutil.today(), device["id"]))
            skipped = records.apply(connection, values.changes, values.expected)
            return {"skipped": skipped}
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
