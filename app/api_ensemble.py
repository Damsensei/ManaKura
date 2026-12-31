"""Toutes les collections ensemble, et les personnages : lecture seule.

Routes hors de toute collection (app/access.py, niveau SESSION) : la personne vient de la session, ses collections du
registre ; aucun identifiant de collection inconnu n'est accepté, et « toutes » n'est jamais un identifiant."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import auth, ensemble, shelves, stats, timeutil
from .standalone import PERIOD

router = APIRouter()
Auth = [Depends(auth.require_user)]


def _scope(request, archives=False, only=None):
    """Collections demandées parmi celles de cette personne. Archivées : seulement si on les demande."""
    mine = shelves.visible(auth.current_user(request))
    if only:
        wanted = [c for c in mine if c["id"] in only]
        if len(wanted) != len(set(only)):
            raise HTTPException(status_code=404, detail="Collection inconnue ou fermée.")
        return wanted
    return [c for c in mine if archives or not c["archived"]]


def _coverage(gathered, broken):
    """Ce que la réponse couvre : à montrer à côté des chiffres quand une collection manque."""
    return {"today": timeutil.today(), "collections": [c for c, _ in gathered], "unavailable": broken}


@router.get("/api/ensemble", dependencies=Auth)
def together(request: Request, archives: bool = False):
    """Synthèse : totaux réunis et chiffres de chaque collection."""
    gathered, broken = shelves.gather(_scope(request, archives))
    return {**_coverage(gathered, broken), "archived": sum(c["archived"] for c in shelves.visible(auth.current_user(request))),
            "totals": ensemble.combine(gathered), "each": {c["id"]: ensemble.numbers(f) for c, f in gathered}}


@router.get("/api/ensemble/series", dependencies=Auth)
def together_series(request: Request, archives: bool = False, q: str = Query(default="", max_length=200),
                    collection: list[str] = Query(default=[]), etat: str = Query(default="tous", max_length=20),
                    genre: str = Query(default="", max_length=120), tri: str = Query(default="titre", max_length=20),
                    page: int = Query(default=1, ge=1, le=100000)):
    gathered, broken = shelves.gather(_scope(request, archives, collection))
    try:
        found = ensemble.series(gathered, q, etat, genre, tri, page)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {**_coverage(gathered, broken), **found}


@router.get("/api/ensemble/series/{series_id}", dependencies=Auth)
def together_sheet(series_id: str, request: Request, archives: bool = False):
    gathered, broken = shelves.gather(_scope(request, archives))
    found = ensemble.sheet(gathered, series_id)
    if not found:
        raise HTTPException(status_code=404, detail="Série absente de vos collections.")
    return {**_coverage(gathered, broken), **found}


@router.get("/api/ensemble/stats", dependencies=Auth)
def together_stats(request: Request, archives: bool = False,
                   start: Optional[str] = Query(default=None, alias="from", pattern=PERIOD),
                   end: Optional[str] = Query(default=None, alias="to", pattern=PERIOD),
                   publisher: Optional[str] = Query(default=None, max_length=120),
                   kind: Optional[str] = Query(default=None, max_length=120),
                   demographic: Optional[str] = Query(default=None, max_length=20)):
    """Mêmes filtres et mêmes définitions que GET /api/stats, collection par collection puis réunis."""
    scope = _scope(request, archives)
    try:
        reports, broken = shelves.gather(scope, lambda _: stats.overview(start, end, publisher, kind, None, demographic))
        gathered, _ = shelves.gather([c for c, _ in reports])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    known = {c["id"] for c, _ in gathered}
    reports = [(c, r) for c, r in reports if c["id"] in known]
    choices = {"publishers": sorted({e["publisher"] for _, f in gathered for e in f["editions"].values()}),
               "kinds": sorted({g["label"] for _, f in gathered for s in f["series"].values() for g in s["genres"]})}
    kept = [(c, ensemble.narrow(f, publisher, kind, demographic)) for c, f in gathered]
    return {**_coverage(gathered, broken), "choices": choices, "totals": ensemble.combine(kept), **ensemble.activity(reports),
            "each": {c["id"]: {**ensemble.numbers(f), "finance": {k: s["finance"][k] for k in ensemble.MONEY},
                               "acquired": s["overview"]["acquired"], "read_in_period": s["overview"]["read_in_period"]}
                     for (c, f), (_, s) in zip(kept, reports)},
            **{f"by_{by}": ensemble.groups(kept, by) for by in ("publisher", "kind", "demographic")}}


@router.get("/api/personnages", dependencies=Auth)
def characters(request: Request):
    """Une entrée par collection visible, archivées comprises : ce qu'il faut pour sa carte et pour calculer sa classe.
    La classe elle-même est calculée par l'interface (core/classes.js), comme le mana."""
    scope = shelves.visible(auth.current_user(request))
    gathered, _ = shelves.gather(scope)
    known = {c["id"]: f for c, f in gathered}
    result = []
    for item in scope:
        facts = known.get(item["id"])
        if not facts:
            result.append({**item, "unavailable": True, "owned": None, "read": None, "series": None})
            continue
        counts = ensemble.numbers(facts)
        result.append({**item, "unavailable": False, "owned": counts["possessions"], "read": counts["read"],
                       "series": [{k: s[k] for k in ("id", "demographic", "genres")} for s in facts["series"].values() if s["owned"]]})
    return result
