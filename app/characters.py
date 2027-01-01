"""Personnages : une collection = un personnage, son nom, ses séries et son mana (l'argent réellement dépensé).

Le nom est un réglage de la collection (table `settings`, clé `NAME`), et non une table à lui : ces fiches circulent déjà entre
téléphone et serveur et figurent dans les sauvegardes, une version qui ne connaît pas la clé la garde et la transmet sans la lire.
Une table de plus changerait le schéma, et un téléphone et un serveur de schémas différents n'échangent plus rien
(app/devices.py). Le mana reprend les calculs d'Achats › Budget (`purchases.month_status`), jamais un prix estimé.

Classe, niveau et caractéristiques sont calculés par l'interface (core/characters.js)."""
import json
import unicodedata
from collections import Counter
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, config, db, ensemble, ledger, link, purchases, shelves, timeutil
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]
NAME = "character_name"
NAME_MAX = 40


# ---- nom -------------------------------------------------------------------------------------------
def name_of(connection):
    found = db.get_setting(connection, NAME)
    return found if isinstance(found, str) and found else None


def rename(connection, name):
    """Nom nettoyé, ou None s'il est effacé. La même demande rejouée n'écrit rien."""
    visible = "".join(" " if unicodedata.category(c) in ("Cc", "Cs") else c for c in name or "")
    cleaned = " ".join(visible.split()) or None
    if cleaned and len(cleaned) > NAME_MAX:
        raise ValueError(f"Nom trop long : {NAME_MAX} caractères au plus.")
    if cleaned != name_of(connection):
        if cleaned:
            db.set_setting(connection, NAME, cleaned)
        else:
            connection.execute("DELETE FROM settings WHERE key=?", (NAME,))
    return cleaned


# ---- mana ------------------------------------------------------------------------------------------
def mana(connection, facts):
    """Dépensé en tout et ce mois-ci, budget du mois et ce qu'il en reste (payé et engagé déduits), tomes au prix payé inconnu."""
    lines = ledger.rows(connection)
    todos = [dict(r) for r in connection.execute("SELECT * FROM todos")]
    plans = [dict(r) for r in connection.execute("SELECT * FROM budgets")]
    month = purchases.month_status(db.all_settings(connection), todos, plans, lines, timeutil.today()[:7])
    known = purchases.priced_volumes(connection, lines)
    boxed = purchases.priced_numbers(connection)
    has_budget = month["budget"] > 0  # comme l'écran Budget : à zéro, il est « non défini »
    return {"spent": ledger.summarize(lines)["paid"], "month": month["paid"], "budget": month["budget"] if has_budget else None,
            "left": month["available"] if has_budget else None,
            "unknown": sum(1 for v in ensemble.owned(facts) if v["id"] not in known and (v["edition_id"], v["number"]) not in boxed)}


# ---- lecture ---------------------------------------------------------------------------------------
def _sheet(collection_id):
    """Fiche complète d'une collection que la personne gère."""
    facts = shelves.facts(collection_id)
    owned, read = Counter(), Counter()
    for v in ensemble.owned(facts):
        series_id = facts["editions"][v["edition_id"]]["series_id"]
        owned[series_id] += 1
        read[series_id] += bool(v["read"])
    with db.session() as connection:
        return {"character": name_of(connection), "owned": sum(owned.values()), "read": sum(read.values()),
                "series": [{**{k: s[k] for k in ("id", "demographic", "genres")}, "owned": owned[i], "read": read[i]}
                           for i, s in facts["series"].items() if owned[i]],
                "mana": mana(connection, facts)}


def _viewed(collection_id):
    """Fiche d'une collection seulement consultée : ni dépense, ni lecture, pas même calculées."""
    if config.PHONE:
        return _copied()
    facts = shelves.facts(collection_id)
    owned = Counter(facts["editions"][v["edition_id"]]["series_id"] for v in ensemble.owned(facts))
    with db.session() as connection:
        character = name_of(connection)
    return _without_secrets(character, [{**{k: s[k] for k in ("id", "demographic", "genres")}, "owned": owned[i]}
                                        for i, s in facts["series"].items() if owned[i]])


def _copied():
    """Téléphone d'un Viewer : la dernière vitrine reçue. Sa base est vide, ou date d'un droit qu'il n'a plus."""
    with db.session() as connection:
        copy = json.loads(db.get_meta(connection, link.COPY) or "{}")
    return _without_secrets(copy.get("character"), [
        {"id": s["id"], "demographic": s.get("demographic"), "genres": [{"id": None, "label": g} for g in s["genres"]], "owned": s["owned"]}
        for s in copy.get("series", ()) if s["owned"]])


def _without_secrets(character, series):
    return {"character": character, "owned": sum(s["owned"] for s in series), "read": None,
            "series": [{**s, "read": None} for s in series], "mana": None}


UNREADABLE = {"character": None, "owned": None, "read": None, "series": None, "mana": None}


@router.get("/api/personnages", dependencies=Auth)
def characters(request: Request):
    """Une entrée par collection visible, archivées comprises. Une collection illisible est signalée, les autres répondent."""
    scope = shelves.visible(auth.current_user(request))
    viewed = {c["id"] for c in scope if c["role"] == "lecteur"}
    gathered, _ = shelves.gather(scope, lambda i: _viewed(i) if i in viewed else _sheet(i))
    known = {c["id"]: sheet for c, sheet in gathered}
    return [{**c, "unavailable": c["id"] not in known, **known.get(c["id"], UNREADABLE)} for c in scope]


class CharacterInput(BaseModel):
    name: Optional[str] = Field(max_length=200)  # obligatoire ; null ou vide efface


@router.put("/api/personnage", dependencies=Auth)
def character_rename(values: CharacterInput):
    """Nom du personnage de la collection courante."""
    try:
        with db.session() as connection:
            return {"character": rename(connection, values.name)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
