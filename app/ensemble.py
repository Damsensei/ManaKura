"""Statistiques de plusieurs collections réunies : fonctions pures, sans base ni requête.

Deux façons d'additionner, jamais confondues :
- **possessions** : un tome possédé dans deux collections compte deux fois ;
- **distincts** : l'union des identifiants de tome, d'édition ou de série ; il compte une fois.
Un taux est toujours recalculé depuis son numérateur et son dénominateur, jamais moyenné. Deux séries de même titre mais
d'identifiants différents ne sont pas rapprochées : rien ne prouve qu'il s'agit de la même.

Entrée : [(collection, faits)] de app/shelves.py. Définitions : docs/CONTRATS.md, « Vue d'ensemble »."""
import unicodedata

STATES = ("tous", "a-lire", "lus", "manquants", "partagees")
SORTS = ("titre", "possessions", "ajout")
PAGE = 60


def ratio(part, whole):
    """Pourcentage entier, ou None quand il n'y a rien à diviser."""
    return round(100 * part / whole) if whole else None


def _key(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def owned(facts):
    return [v for v in facts["volumes"] if v["state"] == "possede"]


def numbers(facts):
    """Chiffres d'une collection."""
    mine = owned(facts)
    read = sum(1 for v in mine if v["read"])
    return {
        "possessions": len(mine), "read": read, "to_read": len(mine) - read, "read_rate": ratio(read, len(mine)),
        "extra_copies": sum(v["copies"] or 0 for v in mine),
        "editions": len({v["edition_id"] for v in mine}),
        "series": len({facts["editions"][v["edition_id"]]["series_id"] for v in mine}),
        "missing": sum(1 for v in facts["volumes"] if v["state"] == "manquant"),
        "loaned": sum(1 for v in mine if v["loaned_to"]),
        "value_new": round(sum((v["price_new"] or 0) * (1 + (v["copies"] or 0)) for v in mine), 2),
    }


def combine(gathered):
    """Totaux de l'ensemble : possessions additionnées, objets distincts réunis."""
    each = [numbers(facts) for _, facts in gathered]
    total = {k: round(sum(n[k] for n in each), 2) for k in ("possessions", "read", "to_read", "extra_copies", "missing", "loaned", "value_new")}
    volumes, editions, series, read, shared = set(), set(), set(), set(), {}
    for _, facts in gathered:
        for v in owned(facts):
            volumes.add(v["id"])
            editions.add(v["edition_id"])
            series.add(facts["editions"][v["edition_id"]]["series_id"])
            shared[v["id"]] = shared.get(v["id"], 0) + 1
            if v["read"]:
                read.add(v["id"])
    return {**total, "read_rate": ratio(total["read"], total["possessions"]),
            "distinct_volumes": len(volumes), "distinct_editions": len(editions), "distinct_series": len(series),
            "distinct_read": len(read), "in_several": sum(1 for n in shared.values() if n > 1)}


# ---- séries ------------------------------------------------------------------------------------------
def _rows(gathered):
    """Une ligne par série possédée quelque part, avec la part de chaque collection."""
    rows = {}
    for collection, facts in gathered:
        parts = {}
        for v in facts["volumes"]:
            sid = facts["editions"][v["edition_id"]]["series_id"]
            part = parts.setdefault(sid, {"owned": 0, "read": 0, "missing": 0, "last": "", "ids": set()})
            if v["state"] == "possede":
                part["owned"] += 1
                part["read"] += bool(v["read"])
                part["ids"].add(v["id"])
                part["last"] = max(part["last"], v["acquired_at"] or "")
            part["missing"] += v["state"] == "manquant"
        for sid, part in parts.items():
            if not part["owned"]:
                continue
            series = facts["series"][sid]
            row = rows.setdefault(sid, {"id": sid, "title": series["title"], "publishers": [], "genres": [], "cover": None,
                                        "cover_collection": None, "ids": set(), "last": "", "collections": []})
            row["publishers"] += [p for p in series["publishers"] if p not in row["publishers"]]
            row["genres"] += [g["label"] for g in series["genres"] if g["label"] not in row["genres"]]
            if series["cover"] and not row["cover"]:
                row["cover"], row["cover_collection"] = series["cover"], collection["id"]
            row["ids"] |= part["ids"]
            row["last"] = max(row["last"], part["last"])
            row["collections"].append({"id": collection["id"], **{k: part[k] for k in ("owned", "read", "missing")}})
    return rows.values()


def _keeps(row, words, state, genre):
    if words:
        text = _key(" ".join([row["title"], *row["publishers"]]))
        if not all(w in text for w in words):
            return False
    if genre and genre not in row["genres"]:
        return False
    parts = row["collections"]
    return {"tous": True, "a-lire": any(p["read"] < p["owned"] for p in parts), "lus": all(p["read"] == p["owned"] for p in parts),
            "manquants": any(p["missing"] for p in parts), "partagees": len(parts) > 1}[state]


def series(gathered, q="", state="tous", genre="", sort="titre", page=1, size=PAGE):
    """Séries réunies : filtre, tri et découpage portent sur l'ensemble complet, pas sur la page."""
    if state not in STATES or sort not in SORTS:
        raise ValueError("Filtre ou tri inconnu.")
    everything = list(_rows(gathered))
    genres = sorted({g for r in everything for g in r["genres"]}, key=_key)
    rows = [r for r in everything if _keeps(r, _key(q).split(), state, genre)]
    rows.sort(key=lambda r: (_key(r["title"]), r["id"]))
    if sort == "possessions":
        rows.sort(key=lambda r: -sum(p["owned"] for p in r["collections"]))
    elif sort == "ajout":
        rows.sort(key=lambda r: r["last"], reverse=True)
    pages = max(1, -(-len(rows) // size))
    page = min(max(1, page), pages)
    items = []
    for row in rows[(page - 1) * size:page * size]:
        possessions, read = (sum(p[k] for p in row["collections"]) for k in ("owned", "read"))
        items.append({**{k: row[k] for k in ("id", "title", "publishers", "cover", "cover_collection", "collections")},
                      "distinct_volumes": len(row["ids"]), "possessions": possessions, "read": read})
    return {"total": len(rows), "page": page, "pages": pages, "genres": genres, "items": items}


def sheet(gathered, series_id):
    """Une série, tome par tome : l'état de chaque collection reste séparé. None si aucune ne la connaît."""
    title, cover, editions, holders = None, (None, None), {}, []
    for collection, facts in gathered:
        found = facts["series"].get(series_id)
        if not found:
            continue
        title = title or found["title"]
        if found["cover"] and not cover[0]:
            cover = (found["cover"], collection["id"])
        holders.append(collection["id"])
        for v in facts["volumes"]:
            edition = facts["editions"][v["edition_id"]]
            if edition["series_id"] != series_id:
                continue
            entry = editions.setdefault(edition["id"], {**{k: edition[k] for k in ("id", "title", "publisher", "status_label")}, "volumes": {}})
            volume = entry["volumes"].setdefault(v["id"], {"id": v["id"], "number": v["number"], "title": v["title"], "states": []})
            volume["states"].append({"collection": collection["id"], "owned": v["state"] == "possede", **{k: v[k] for k in (
                "state", "read", "read_at", "acquired_at", "loaned_to", "order_status", "copies", "paid")}})
    if not holders:
        return None
    for entry in editions.values():
        entry["volumes"] = sorted(entry["volumes"].values(), key=lambda v: (v["number"] is None, v["number"] or 0, v["id"]))
    return {"id": series_id, "title": title, "cover": cover[0], "cover_collection": cover[1], "holders": holders,
            "editions": sorted(editions.values(), key=lambda e: (_key(e["title"]), e["id"]))}


# ---- répartition ----------------------------------------------------------------------------------------
def narrow(facts, publisher=None, kind=None, demographic=None):
    """Mêmes filtres de périmètre que GET /api/stats."""
    if not (publisher or kind or demographic):
        return facts
    kept = {e: view for e, view in facts["editions"].items()
            if (not publisher or view["publisher"] == publisher)
            and (not kind or any(g["label"] == kind for g in facts["series"][view["series_id"]]["genres"]))
            and (not demographic or (facts["series"][view["series_id"]]["demographic"] or "inconnu") == demographic)}
    return {"series": facts["series"], "editions": kept, "volumes": [v for v in facts["volumes"] if v["edition_id"] in kept]}


def groups(gathered, by):
    """Répartition par « publisher », « kind » ou « demographic » : possessions et lectures additionnées, séries distinctes."""
    rows = {}
    for _, facts in gathered:
        for v in owned(facts):
            edition = facts["editions"][v["edition_id"]]
            item = facts["series"][edition["series_id"]]
            names = {"publisher": [edition["publisher"]], "kind": [g["label"] for g in item["genres"]] or ["Genre non renseigné"],
                     "demographic": [item["demographic"] or "inconnu"]}[by]
            for name in names:
                row = rows.setdefault(name, {"possessions": 0, "read": 0, "volumes": set(), "series": set()})
                row["possessions"] += 1
                row["read"] += bool(v["read"])
                row["volumes"].add(v["id"])
                row["series"].add(item["id"])
    return sorted(({"name": name, "possessions": r["possessions"], "read": r["read"], "read_rate": ratio(r["read"], r["possessions"]),
                    "distinct_volumes": len(r["volumes"]), "distinct_series": len(r["series"])} for name, r in rows.items()),
                  key=lambda r: (-r["possessions"], _key(r["name"])))


MONEY = ("paid", "purchases", "shipping", "refunds", "resale", "net", "lines")


def activity(each):
    """Période et dépenses : additionne les réponses de `stats.overview`, une par collection."""
    months = {}
    for _, found in each:
        for month in found["timeline"]:
            row = months.setdefault(month["month"], {"month": month["month"], "acquired": 0, "read": 0, "paid": 0.0})
            for key in ("acquired", "read", "paid"):
                row[key] = round(row[key] + (month.get(key) or 0), 2)
    return {"acquired": sum(f["overview"]["acquired"] for _, f in each), "read_in_period": sum(f["overview"]["read_in_period"] for _, f in each),
            "finance": {k: round(sum(f["finance"][k] for _, f in each), 2) for k in MONEY}, "timeline": [months[m] for m in sorted(months)]}
