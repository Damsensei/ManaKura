"""Sauvegarder et restaurer : instantanés vérifiés, copie chiffrée, restauration avec retour arrière (app/vault.py)."""
import json
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import auth, db, vault
from .schemas import BaseModel, Field

router = APIRouter(prefix="/api/coffre")
Auth = [Depends(auth.require_user)]  # propriétaire : app/access.py


def _is_admin(request):
    return auth.current_user(request)["role"] == "admin"


def _user(request):
    return auth.current_user(request)["id"]


def _guard(function, *args):
    try:
        return function(*args)
    except vault.Busy as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:  # VaultError, phrase trop courte
        raise HTTPException(status_code=422, detail=str(error)) from error


def _whole(request, whole):
    if whole and not _is_admin(request):
        raise HTTPException(status_code=403, detail="La sauvegarde complète est réservée à l'administrateur.")


def _mine(request, token):
    if not _guard(vault.belongs, token, _user(request)):
        raise HTTPException(status_code=404, detail="Ce fichier a été ouvert dans une autre collection : choisissez-le de nouveau.")


def _preview(request, found):
    """L'effet sur les comptes n'est montré qu'à l'administrateur, seul à pouvoir tout restaurer."""
    if found["encrypted"] or not _is_admin(request):
        return found
    return {**found, "accounts": _guard(vault.accounts_effect, found["id"])}


@router.get("", dependencies=Auth)
def vault_state(request: Request):
    return vault.status(_is_admin(request))


class ArchiveInput(BaseModel):
    whole: bool = False
    phrase: Optional[str] = Field(default=None, max_length=500)


@router.post("/archive", dependencies=Auth)
def vault_archive(values: ArchiveInput, request: Request):
    _whole(request, values.whole)
    made = _guard(vault.create, values.phrase, None if values.whole else db.COLLECTION.get())
    return FileResponse(made["path"], media_type="application/octet-stream" if made["encrypted"] else "application/zip", filename=made["name"],
                        headers={"X-Backup-SHA256": made["sha256"],  # noms encodés : un en-tête n'accepte pas les accents
                                 **({"X-Backup-Missing": quote(json.dumps(made["missing"], ensure_ascii=False))} if made["missing"] else {})},
                        background=BackgroundTask(vault.clear, made["path"]))


@router.post("/depot", dependencies=Auth, status_code=201)
async def vault_deposit(request: Request):
    """Corps = le fichier. Écrit au fil de l'eau : une sauvegarde ne tient pas forcément en mémoire."""
    token, target = await run_in_threadpool(_guard, vault.new_deposit, _user(request))
    size = 0
    try:
        with open(target, "wb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > vault.MAX_UPLOAD:
                    raise HTTPException(status_code=413, detail="Fichier trop volumineux (2 Go au maximum).")
                await run_in_threadpool(file.write, chunk)
        if not size:
            raise HTTPException(status_code=422, detail="Fichier vide.")
        return await run_in_threadpool(lambda: _preview(request, _guard(vault.inspect, token)))
    except BaseException as error:
        await run_in_threadpool(vault.discard, token)
        if isinstance(error, OSError):
            raise HTTPException(status_code=507, detail="Espace de stockage insuffisant : rien n'a été modifié.") from error
        raise


class PhraseInput(BaseModel):
    phrase: str = Field(min_length=1, max_length=500)


@router.post("/depot/{token}/ouvrir", dependencies=Auth)
def vault_open(token: str, values: PhraseInput, request: Request):
    _mine(request, token)
    return _preview(request, _guard(vault.inspect, token, values.phrase))


@router.post("/nuit/phrase", dependencies=Auth)  # administrateur : app/access.py
def vault_night_phrase(values: PhraseInput):
    _guard(vault.set_night_phrase, values.phrase)
    return {"status": "ok"}


@router.post("/nuit/verifier", dependencies=Auth)
def vault_night_check(values: PhraseInput):
    return _guard(vault.check_night_phrase, values.phrase)


class RestoreInput(BaseModel):
    whole: bool = False
    source: Optional[str] = Field(default=None, max_length=20)


@router.post("/depot/{token}/restaurer", dependencies=Auth)
def vault_restore(token: str, values: RestoreInput, request: Request):
    _whole(request, values.whole)
    _mine(request, token)
    return _guard(vault.restore, token, None if values.whole else db.COLLECTION.get(), values.source)


@router.delete("/depot/{token}", dependencies=Auth)
def vault_discard(token: str, request: Request):
    _mine(request, token)
    _guard(vault.discard, token)
    return {"status": "ok"}


@router.post("/retour/{name}", dependencies=Auth)
def vault_return(name: str, request: Request):
    point = next((p for p in vault.returns() if p["name"] == name), None)
    if not point or (not _is_admin(request) and point["target"] != db.COLLECTION.get()):
        raise HTTPException(status_code=404, detail="Ce point de retour n'existe plus.")
    return _guard(vault.go_back, name)
