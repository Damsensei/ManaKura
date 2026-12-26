"""Application Android : vérifier, télécharger et proposer la dernière version publiée (app/releases.py)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, releases
from .schemas import BaseModel, Field

router = APIRouter(prefix="/api/versions/application", dependencies=[Depends(auth.require_user)])


def _admin(request):
    """L'APK servi est commun à tout le serveur."""
    if auth.current_user(request)["role"] != "admin":
        raise HTTPException(status_code=403, detail="Réservé à l'administrateur du serveur.")


@router.get("")
def app_state():
    return releases.status()


class ReleaseSettings(BaseModel):
    auto: Optional[bool] = None
    download: Optional[bool] = None
    wifi: Optional[bool] = None
    install: Optional[bool] = None
    postpone: Optional[int] = Field(default=None, ge=0, le=30)


@router.put("")
def app_settings(values: ReleaseSettings, request: Request):
    _admin(request)
    return releases.configure(**values.model_dump())


@router.post("/verifier")
def app_check(request: Request):
    """Demande explicite : possible même si le contrôle périodique est coupé."""
    _admin(request)
    return releases.check()


class FetchInput(BaseModel):
    force: bool = False


@router.post("/telecharger", status_code=202)
def app_fetch(values: FetchInput, request: Request):
    _admin(request)
    try:
        releases.start_fetch(values.force)
    except releases.ReleaseError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return releases.status()
