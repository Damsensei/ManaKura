"""Routes 4.1 « sources » : note de référence, casting, liens externes, concordance MangaCollec,
écarts entre sources.

La logique vit dans references.py (MangaUpdates, AniList, liens, concordance) et sources_diff.py.
La capture de prix par favori et partage (« Envoyer à ManaKura ») a été retirée (audit 2026-12, D2) :
seul `GET /capture` subsiste, en redirection vers l'accueil pour les anciens favoris."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from . import auth, db, references, sources_diff
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]


def _series(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except references.SeriesNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/api/series/{series_id}/reference", dependencies=Auth)
def series_reference(series_id: str, refresh: int = Query(default=0, ge=0, le=1)):
    """Note de référence (MangaUpdates, puis AniList) avec source, crédit et lien."""
    row = _series(references.series_row, series_id)
    return {"series_id": series_id, **references.series_reference(row, refresh=bool(refresh))}


@router.get("/api/series/{series_id}/casting", dependencies=Auth)
def series_casting(series_id: str, refresh: int = Query(default=0, ge=0, le=1)):
    return {"series_id": series_id, **_series(references.casting, series_id, refresh=bool(refresh))}


@router.get("/api/series/{series_id}/external-links", dependencies=Auth)
def series_external_links(series_id: str):
    return _series(references.external_links, series_id)


@router.get("/api/series/{series_id}/concordance", dependencies=Auth)
def series_concordance(series_id: str):
    return {"series_id": series_id, **_series(references.concordance, series_id)}


# ---- écarts entre sources ------------------------------------------------------------------------
@router.get("/api/sources/diff", dependencies=Auth)
def sources_diff_report(request: Request):
    """Écarts entre chaque source synchronisée et toutes les collections du propriétaire réunies, décisions et changements à
    reporter. Une personne invitée dans l'une d'elles n'apprend rien des autres."""
    return sources_diff.report(owner=request.state.collection["role"] == "proprietaire")


class DiffRef(BaseModel):
    kind: Literal["volume", "edition", "box"]
    ref_id: str = Field(min_length=1, max_length=80)


class DiffDecisionInput(BaseModel):
    source: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    choice: Literal["push", "source", "ignore", "reset"]
    items: list[DiffRef] = Field(min_length=1, max_length=5000)


@router.post("/api/sources/diff/decisions", dependencies=Auth)
def sources_diff_decide(values: DiffDecisionInput):
    """Propriétaire seulement : un choix peut écrire dans plusieurs de ses collections.
    push : ManaKura fait foi (à reporter) ; source : reprendre la source dans ManaKura ;
    ignore : écart assumé ; reset : annuler la décision."""
    try:
        return sources_diff.decide(values.source, values.choice, [(i.kind, i.ref_id) for i in values.items])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


# ---- ancien favori « Envoyer à ManaKura » (retiré, audit 2026-12) ---------------------------------
@router.get("/capture")
def capture_page():
    """Anciens favoris et partage PWA : rien n'est lu ni écrit, retour à l'accueil."""
    return RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
