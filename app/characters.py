"""Personnages : une collection = un personnage, son nom, ses séries et son mana.

Le nom et le style sont des réglages de la collection (table `settings`) : ces fiches circulent déjà entre
téléphone et serveur et figurent dans les sauvegardes, une version qui ne connaît pas la clé la garde et la transmet sans la lire.
Une table de plus changerait le schéma, et un téléphone et un serveur de schémas différents n'échangent plus rien
(app/devices.py). Le mana vient du registre et des lectures, jamais d'un prix estimé ; il sort d'ici sans montant.

Classe, niveau et caractéristiques sont calculés par l'interface (core/characters.js)."""
import json
import math
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, config, db, ensemble, ledger, link, purchases, shelves, timeutil
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]
NAME = "character_name"
NAME_MAX = 40
FEMININE = "character_feminine"


def feminine_of(connection):
    return db.get_setting(connection, FEMININE) is True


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
GAIN = 0
POTION = 50
UNBOUNDED = 100.0
PROGRESS = "character_progress"
PATH = "character_path"


def mana(connection, facts):
    """Le dépassement couvre des tranches supplémentaires sans recharger la jauge."""
    today = timeutil.today()
    lines = [line for line in ledger.rows(connection) if line["kind"] in ledger.PAID_KINDS and line["booked_on"] and line["booked_on"] <= today]
    plans = [dict(r) for r in connection.execute("SELECT * FROM budgets")]
    costs = Counter()
    for line in lines:
        if line["created_at"][:7] == line["booked_on"][:7] and line["created_at"][:10] <= today:
            costs[line["created_at"][:10]] += line["amount"]
    budgets = purchases.month_budgets(db.all_settings(connection), plans, lines, {day[:7] for day in costs})
    return _mana_days(today, costs, budgets)


def _mana_days(today, costs, budgets):
    history, used, active = [], Counter(), set()
    previous = 0
    for day in sorted(costs):
        month = day[:7]
        used[month] = max(0, used[month] + REST * costs[day] / (budgets.get(month) or UNBOUNDED))
        if used[month] > 0:
            active.add(month)
        count = max(0, math.ceil((used[month] - REST) / POTION - 1e-9))
        # Une correction retire les dernières tranches devenues inutiles.
        if not history or history[-1]["on"][:7] != month:
            previous = 0
        while count < previous:
            remove = min(history[-1]["potions"], previous - count)
            history[-1]["potions"] -= remove
            previous -= remove
            if not history[-1]["potions"]:
                history.pop()
        if count > previous:
            history.append({"on": day, "potions": count - previous})
        previous = count
    for month in sorted(active):
        y, m = map(int, month.split("-"))
        first = f"{y + m // 12:04d}-{m % 12 + 1:02d}-01"
        if first <= today:
            history.append({"on": first, "potions": 0})
    history.sort(key=lambda h: h["on"])
    return {"charge": max(0, round(REST - used[today[:7]])), "gain": GAIN,
            "potions": sum(h["potions"] for h in history if h["on"][:7] == today[:7]), "history": history}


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
        path = db.get_setting(connection, PATH) or []
        return {"identity": path[-1] if path else None, "chapters": path,
                "records": db.get_setting(connection, PROGRESS) or {},
                "character": name_of(connection), "feminine": feminine_of(connection), "owned": sum(owned.values()), "read": sum(read.values()),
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
        feminine = feminine_of(connection)
        path = db.get_setting(connection, PATH) or []
    return _without_secrets(character, feminine, path[-1] if path else None, [{**{k: s[k] for k in ("id", "demographic", "genres")}, "owned": owned[i]}
                                        for i, s in facts["series"].items() if owned[i]])


def _copied():
    """Téléphone d'un Viewer : la dernière vitrine reçue. Sa base est vide, ou date d'un droit qu'il n'a plus."""
    with db.session() as connection:
        copy = json.loads(db.get_meta(connection, link.COPY) or "{}")
    return _without_secrets(copy.get("character"), copy.get("feminine") is True, copy.get("identity"), [
        {"id": s["id"], "demographic": s.get("demographic"), "genres": [{"id": None, "label": g} for g in s["genres"]], "owned": s["owned"]}
        for s in copy.get("series", ()) if s["owned"]])


def _without_secrets(character, feminine, identity, series):
    return {"identity": identity, "character": character, "feminine": feminine, "owned": sum(s["owned"] for s in series), "read": None,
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
    feminine: Optional[bool] = None
    name: Optional[str] = Field(max_length=200)  # obligatoire ; null ou vide efface


@router.put("/api/personnage", dependencies=Auth)
def character_rename(values: CharacterInput):
    """Nom et style du personnage de la collection courante."""
    try:
        with db.session() as connection:
            name = rename(connection, values.name)
            if values.feminine is not None and values.feminine != feminine_of(connection):
                db.set_setting(connection, FEMININE, values.feminine)
            return {"character": name}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


MATRICES = Path(__file__).parent / "static" / "v4" / "classes"


class RecordInput(BaseModel):
    ranks: dict[str, str]
    awards: list[str]


@router.post("/api/personnage/records", dependencies=Auth)
def record_progress(values: RecordInput):
    """Fusion monotone des jalons constatés par le moteur de classe de la collection."""
    order = "EDCBAS"
    valid = {a["id"] for a in json.loads((MATRICES / "07-progression.json").read_text(encoding="utf8"))["hauts_faits"]}
    if not set(values.awards) <= valid or any(len(r) != 1 or r not in order for r in values.ranks.values()):
        raise HTTPException(422, "Rang ou haut fait inconnu.")
    with db.session() as connection:
        current = db.get_setting(connection, PROGRESS) or {}
        ranks, awards = dict(current.get("ranks", {})), dict(current.get("awards", {}))
        editions = {r[0] for r in connection.execute("SELECT id FROM editions")}
        for key, rank in values.ranks.items():
            if key in editions and (key not in ranks or order.index(rank) > order.index(ranks[key])):
                ranks[key] = rank
        for key in values.awards:
            awards.setdefault(key, timeutil.today())
        updated = {"awards": awards, "ranks": ranks}
        if updated != current:
            db.set_setting(connection, PROGRESS, updated)
        return updated


def _dominant(facts, owned, bases):
    """Même scrutin que classes.js, sur la collection au moment de la confirmation."""
    ids = {facts["editions"][v["edition_id"]]["series_id"] for v in owned}
    if len(ids) < bases["seuil"]:
        return None, None
    codes = {b["code"]: b["classe"] for b in bases["bases"]}
    genres = json.loads((MATRICES / "02-genres.json").read_text(encoding="utf8"))["genres"]
    by_id = {g["id"]: g for g in genres}
    by_name = {g["genre"].strip().lower(): g for g in genres}
    votes, scores = Counter(), Counter()
    for key in ids:
        series = facts["series"][key]
        code = series["demographic"]
        if code in codes and code != "mixte":
            votes[code] += 1
        weights = Counter()
        for genre in series["genres"] or []:
            rule = by_id.get(genre.get("id")) or by_name.get((genre.get("label") or "").strip().lower())
            if rule and rule["archetype"] and rule["poids"]:
                target = rule["archetype"]
                weights[target] = max(weights[target], rule["poids"])
        total = sum(weights.values())
        for target, weight in weights.items():
            scores[target] += weight / total
    leaders = scores.most_common(2)
    if not leaders or len(leaders) > 1 and leaders[0][1] - leaders[1][1] < 1e-8:
        return None, None
    majority = next((k for k, n in votes.items() if 2 * n > sum(votes.values())), "mixte")
    return leaders[0][0], codes[majority] if votes else "Aventurier"


class PathInput(BaseModel):
    archetype: str
    title: str
    base: str
    revision: int


@router.post("/api/personnage/voie", dependencies=Auth)
def consecrate(values: PathInput):
    """La révision empêche deux confirmations de remplacer silencieusement la même voie."""
    classes = json.loads((MATRICES / "03-titres.json").read_text(encoding="utf8"))["classes"]
    bases = json.loads((MATRICES / "01-bases.json").read_text(encoding="utf8"))
    archetype = next((a for a in classes if a["id"] == values.archetype), None)
    code = next((b["code"] for b in bases["bases"] if b["classe"] == values.base), None)
    if not archetype or (not code and values.base != "Aventurier") or values.title != archetype["titres"].get(code, archetype["libelle"]):
        raise HTTPException(422, "Voie inconnue.")
    facts = shelves.facts(db.COLLECTION.get())
    owned = ensemble.owned(facts)
    if sum(1 + 2 * bool(v["read"]) for v in owned) < 3000:
        raise HTTPException(422, "Le niveau 100 est requis.")
    if _dominant(facts, owned, bases) != (values.archetype, values.base):
        raise HTTPException(409, "La collection a changé. Actualiser la voie proposée.")
    with db.session() as connection:
        path = db.get_setting(connection, PATH) or []
        if values.revision != len(path):
            raise HTTPException(409, "La voie a changé. Actualiser la fiche.")
        path.append({"on": timeutil.today(), "title": values.title, "base": values.base,
                     "archetype": {"id": archetype["id"], "family": archetype["famille"],
                                   "label": archetype["libelle"], "role": archetype["role"]}})
        db.set_setting(connection, PATH, path)
        return path[-1]
