"""Application Android : vérifier, télécharger et proposer la dernière version publiée (app/releases.py).

L'APK servi est commun à tout le serveur : écrire demande l'administrateur (niveau ADMIN de app/access.py)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, releases
from .schemas import BaseModel, Field

router = APIRouter(prefix="/api/versions/application", dependencies=[Depends(auth.require_user)])


@router.get("")
def app_state(request: Request):
    return {**releases.status(), "admin": auth.current_user(request)["role"] == "admin"}


class ReleaseSettings(BaseModel):
    auto: Optional[bool] = None
    notify: Optional[bool] = None
    download: Optional[bool] = None
    wifi: Optional[bool] = None
    install: Optional[bool] = None
    postpone: Optional[int] = Field(default=None, ge=0, le=30)


@router.put("")
def app_settings(values: ReleaseSettings):
    return releases.configure(**values.model_dump())


@router.post("/verifier")
def app_check():
    """Demande explicite : possible même si le contrôle périodique est coupé."""
    return releases.check()


class FetchInput(BaseModel):
    force: bool = False


@router.post("/telecharger", status_code=202)
def app_fetch(values: FetchInput):
    try:
        releases.start_fetch(values.force)
    except releases.ReleaseError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return releases.status()
