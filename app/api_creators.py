"""Fiches de créateurs et suivi de leurs nouveautés. Le suivi est celui de la personne connectée."""
from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, creators
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]


def _user(request):
    """Seul endroit qui dit pour qui l'on suit : la session, jamais une valeur envoyée par le navigateur."""
    user = auth.current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user["id"]


def _guard(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


class FollowInput(BaseModel):
    linked: list[str] = Field(default=[], max_length=5)
    roles: list[str] = Field(default=[], max_length=40)
    languages: list[str] = Field(default=[], max_length=40)
    kinds: list[str] = Field(default=[], max_length=40)


class ReadInput(BaseModel):
    work_key: str | None = None


@router.get("/api/createurs", dependencies=Auth)
def overview(request: Request):
    return creators.overview(_user(request))


@router.get("/api/createurs/recherche", dependencies=Auth)
def search(request: Request, q: str = ""):
    return creators.search(_user(request), q[:120])


@router.get("/api/createurs/fiche/{key}", dependencies=Auth)
def sheet(request: Request, key: str):
    return _guard(creators.sheet, _user(request), key)


@router.post("/api/createurs/fiche/{key}/actualiser", dependencies=Auth)
def refresh(request: Request, key: str):
    return _guard(creators.refresh, _user(request), key)


@router.put("/api/createurs/fiche/{key}/suivi", dependencies=Auth)
def follow(request: Request, key: str, values: FollowInput):
    return _guard(creators.follow, _user(request), key, values.linked, values.roles, values.languages, values.kinds)


@router.delete("/api/createurs/fiche/{key}/suivi", dependencies=Auth)
def unfollow(request: Request, key: str):
    return _guard(creators.unfollow, _user(request), key) or {"status": "ok"}


@router.post("/api/createurs/alertes/lues", dependencies=Auth)
def mark_read(request: Request, values: ReadInput):
    return creators.mark_read(_user(request), values.work_key) or {"status": "ok"}
