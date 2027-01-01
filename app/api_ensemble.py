"""Toutes les collections ensemble, et les personnages : lecture seule.

Routes hors de toute collection (app/access.py, niveau SESSION) : la personne vient de la session, ses collections du
registre ; aucun identifiant de collection inconnu n'est accepté, et « toutes » n'est jamais un identifiant."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import auth, db, ensemble, ledger, matches, shelves, stats, timeutil
from .schemas import BaseModel, Field
from .standalone import PERIOD

router = APIRouter()
Auth = [Depends(auth.require_user)]


def _scope(request, archives=False, only=None):
    """Collections demandées parmi celles que cette personne gère. Archivées : seulement si on les demande. Celles qu'elle ne
    fait que consulter n'y sont jamais : ces chiffres comprennent dépenses, prêts et lectures."""
    mine = _managed(request)
    if only:
        wanted = [c for c in mine if c["id"] in only]
        if len(wanted) != len(set(only)):
            raise HTTPException(status_code=404, detail="Collection inconnue ou fermée.")
        return wanted
    return [c for c in mine if archives or not c["archived"]]


def _managed(request):
    return [c for c in shelves.visible(auth.current_user(request)) if c["role"] != "lecteur"]


def _coverage(gathered, broken):
    """Ce que la réponse couvre : à montrer à côté des chiffres quand une collection manque."""
    return {"today": timeutil.today(), "collections": [c for c, _ in gathered], "unavailable": broken}


def _links(request):
    return matches.of(auth.current_user(request)["id"])


def _gather(request, scope):
    """Faits des collections, séries rapprochées par cette personne réunies."""
    gathered, broken = shelves.gather(scope)
    return ensemble.relabel(gathered, _links(request)["series"]["reunir"]), broken


def _purchases(collection_id):
    with db.session() as connection:
        return ledger.rows(connection)


@router.get("/api/ensemble", dependencies=Auth)
def together(request: Request, archives: bool = False):
    """Synthèse : totaux réunis et chiffres de chaque collection."""
    gathered, broken = _gather(request, _scope(request, archives))
    return {**_coverage(gathered, broken), "archived": sum(c["archived"] for c in _managed(request)),
            "totals": ensemble.combine(gathered), "each": {c["id"]: ensemble.numbers(f) for c, f in gathered}}


@router.get("/api/ensemble/series", dependencies=Auth)
def together_series(request: Request, archives: bool = False, q: str = Query(default="", max_length=200),
                    collection: list[str] = Query(default=[]), etat: str = Query(default="tous", max_length=20),
                    genre: str = Query(default="", max_length=120), tri: str = Query(default="titre", max_length=20),
                    page: int = Query(default=1, ge=1, le=100000)):
    gathered, broken = _gather(request, _scope(request, archives, collection))
    try:
        found = ensemble.series(gathered, q, etat, genre, tri, page)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {**_coverage(gathered, broken), **found}


@router.get("/api/ensemble/series/{series_id}", dependencies=Auth)
def together_sheet(series_id: str, request: Request, archives: bool = False):
    gathered, broken = _gather(request, _scope(request, archives))
    known = next((sid for _, f in gathered for sid, s in f["series"].items() if s.get("own") == series_id), series_id)  # adresse d'avant le rapprochement
    found = ensemble.sheet(gathered, known)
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
        gathered, _ = _gather(request, [c for c, _ in reports])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    known = {c["id"] for c, _ in gathered}
    reports = [(c, r) for c, r in reports if c["id"] in known]
    choices = {"publishers": sorted({e["publisher"] for _, f in gathered for e in f["editions"].values()}),
               "kinds": sorted({g["label"] for _, f in gathered for s in f["series"].values() for g in s["genres"]})}
    kept = [(c, ensemble.narrow(f, publisher, kind, demographic)) for c, f in gathered]
    activity = ensemble.activity(reports)
    decided = _links(request)["depenses"]["reunir"]
    merged = []
    if decided:
        inside = {(c["id"], v["id"]) for c, f in kept for v in f["volumes"]} if publisher or kind or demographic else None
        merged = ensemble.merged_purchases(ensemble.same_purchases(shelves.gather(scope, _purchases)[0], gathered), decided, start, end, inside)
    return {**_coverage(gathered, broken), "choices": choices, "totals": ensemble.combine(kept), **ensemble.once(activity, merged),
            "each": {c["id"]: {**ensemble.numbers(f), "finance": {k: s["finance"][k] for k in ensemble.MONEY},
                               "acquired": s["overview"]["acquired"], "read_in_period": s["overview"]["read_in_period"]}
                     for (c, f), (_, s) in zip(kept, reports)},
            **{f"by_{by}": ensemble.groups(kept, by) for by in ("publisher", "kind", "demographic")}}


@router.get("/api/ensemble/rapprochements", dependencies=Auth)
def together_matches(request: Request, archives: bool = False):
    """Ce qui reste à trancher (séries jumelles, achats notés deux fois), et ce qui l'a été."""
    links, scope = _links(request), _scope(request, archives)
    gathered, broken = _gather(request, scope)
    purchases = ensemble.same_purchases(shelves.gather(scope, _purchases)[0], gathered)
    decided = {choice: {tuple(ids) for ids in links["depenses"][choice]} for choice in ("reunir", "distinct")}
    titles = {s.get("own", sid): s["title"] for _, f in gathered for sid, s in f["series"].items()}
    return {**_coverage(gathered, broken), "series": ensemble.twins(gathered, links["series"]["distinct"]),
            "purchases": [p for p in purchases if not any(tuple(p["ids"]) in kept for kept in decided.values())],
            "decided": {"series": [{"choice": choice, "ids": ids, "title": next((titles[i] for i in ids if i in titles), None)}
                                   for choice in ("reunir", "distinct") for ids in links["series"][choice] if any(i in titles for i in ids)],
                        "purchases": [{**p, "choice": choice} for choice in ("reunir", "distinct") for p in purchases if tuple(p["ids"]) in decided[choice]]}}


class MatchInput(BaseModel):
    kind: str = Field(max_length=20)
    ids: list[str] = Field(min_length=2, max_length=50)
    choice: str = Field(max_length=20)


@router.put("/api/ensemble/rapprochements", dependencies=Auth)
def together_match(values: MatchInput, request: Request):
    """Décision de cette personne pour sa vue réunie : aucune collection n'est modifiée."""
    gathered, _ = shelves.gather(_scope(request, archives=True))
    if values.choice != "oublier":
        if values.kind == "series":
            known = {i for _, f in gathered for i in f["series"]}
            if any(sum(i in f["series"] for i in set(values.ids)) > 1 for _, f in gathered) and values.choice == "reunir":
                raise HTTPException(status_code=409, detail="Une de vos collections contient les deux : elles y sont déjà distinctes.")
        else:
            known = {i for i in values.ids if i.split("/")[0] in {c["id"] for c, _ in gathered}}
        if not set(values.ids) <= known:
            raise HTTPException(status_code=404, detail="Élément absent de vos collections.")
    try:
        matches.decide(auth.current_user(request)["id"], values.kind, values.ids, values.choice)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"status": "ok"}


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
        result.append({**item, "unavailable": False, "owned": counts["possessions"],
                       "read": None if item["role"] == "lecteur" else counts["read"],
                       "series": [{k: s[k] for k in ("id", "demographic", "genres")} for s in facts["series"].values() if s["owned"]]})
    return result
