"""Personnages : une collection = un personnage, son nom, ses séries et son mana.

Le nom est un réglage de la collection (table `settings`, clé `NAME`), et non une table à lui : ces fiches circulent déjà entre
téléphone et serveur et figurent dans les sauvegardes, une version qui ne connaît pas la clé la garde et la transmet sans la lire.
Une table de plus changerait le schéma, et un téléphone et un serveur de schémas différents n'échangent plus rien
(app/devices.py). Le mana vient du registre et des lectures, jamais d'un prix estimé ; il sort d'ici sans montant.

Classe, niveau et caractéristiques sont calculés par l'interface (core/characters.js)."""
import json
import math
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
REST = 100  # réserve pleine, en pour cent : seule unité qui sort d'ici
GAIN = 5  # rendu par un tome lu
POTION = 50  # rendu par une potion
UNBOUNDED = 100.0  # coût d'une réserve entière quand aucun budget n'est fixé


def mana(connection, facts):
    """Mana d'un personnage, en pour cent de sa réserve : aucun montant ni budget dans la réponse.

    Chaque mois commence la réserve pleine. Un tome ajouté en consomme (sa part du budget du mois), un tome lu en rend `GAIN`. S'il en
    manque, le personnage prend une potion, notée dans son parcours. Tout est daté du jour du geste, et un achat ou une lecture d'un
    autre mois, noté après coup (import, rattrapage), ne compte pas : rien n'est raconté au passé."""
    today = timeutil.today()
    lines = [line for line in ledger.rows(connection) if line["kind"] in ledger.PAID_KINDS and line["booked_on"] and line["booked_on"] <= today]
    plans = [dict(r) for r in connection.execute("SELECT * FROM budgets")]
    costs, reads = Counter(), Counter()
    for line in lines:
        if line["created_at"][:7] == line["booked_on"][:7]:
            costs[line["created_at"][:10]] += line["amount"]
    for v in ensemble.owned(facts):
        if v["read"] and v["read_on"] and (v["read_at"] or v["read_on"])[:7] == v["read_on"][:7]:
            reads[v["read_on"]] += 1
    budgets = purchases.month_budgets(db.all_settings(connection), plans, lines, {day[:7] for day in costs})
    charge, month, history = float(REST), None, []
    for day in sorted(d for d in {*costs, *reads} if d <= today):
        if day[:7] != month:
            charge, month = float(REST), day[:7]
        # Le même jour, les achats passent d'abord : une lecture ne cache pas une potion.
        charge = min(REST, charge - REST * costs[day] / (budgets.get(month) or UNBOUNDED))
        if charge < -1e-6:
            potions = math.ceil(-charge / POTION - 1e-6)
            charge += potions * POTION
            history.append({"on": day, "potions": potions})
        charge = min(REST, charge + GAIN * reads[day])
    if month != today[:7]:
        charge = REST
    return {"charge": max(0, round(charge)), "gain": GAIN, "potions": sum(h["potions"] for h in history if h["on"][:7] == today[:7]), "history": history}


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
