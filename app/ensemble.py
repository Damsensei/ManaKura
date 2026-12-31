"""Statistiques de plusieurs collections réunies : fonctions pures, sans base ni requête.

Deux façons d'additionner, jamais confondues :
- **possessions** : un tome possédé dans deux collections compte deux fois ;
- **distincts** : l'union des identifiants de tome, d'édition ou de série ; il compte une fois.
Un taux est toujours recalculé depuis son numérateur et son dénominateur, jamais moyenné. Deux séries de même titre mais
d'identifiants différents restent séparées tant que la personne ne les a pas réunies (`relabel`, app/matches.py).

Entrée : [(collection, faits)] de app/shelves.py. Définitions : docs/CONTRATS.md, « Vue d'ensemble »."""
import unicodedata
from collections import Counter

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


# ---- rapprochements ---------------------------------------------------------------------------------
def _name(text):
    """Titre comparable : sans accent, casse ni ponctuation. Les écritures non latines sont gardées."""
    return "".join(c for c in unicodedata.normalize("NFKD", text or "").casefold() if c.isalnum())


def _groups(pairs):
    """Réunit les paires qui se touchent : [[a, b], [b, c]] → [{a, b, c}]."""
    found = []
    for pair in pairs:
        group = set(pair)
        for other in [g for g in found if g & group]:
            group |= other
            found.remove(other)
        found.append(group)
    return found


def _first(ids):
    return min(ids, key=lambda i: (str(i).startswith("local"), str(i)))  # un identifiant de catalogue plutôt qu'une saisie


def relabel(gathered, pairs):
    """Séries déclarées identiques : même identifiant partout, puis mêmes éditions (titre et éditeur) et mêmes tomes (numéro).

    Les faits d'origine ne sont pas modifiés ; `own` garde l'identifiant propre à chaque collection, seul valable pour y
    écrire. Ce qui est ambigu (deux éditions de même nom dans une collection, numéro absent) reste séparé."""
    alias = {}
    for group in _groups(pairs):
        head = _first(group)
        alias.update({i: head for i in group})
    if not alias:
        return gathered
    editions, volumes, result = {}, {}, []
    for collection, facts in gathered:
        taken, names = set(facts["series"]) - set(alias), {}
        for sid in sorted(set(facts["series"]) & set(alias), key=lambda i: (alias[i] != i, i)):
            names[sid] = alias[sid] if alias[sid] not in taken else sid  # deux séries du groupe dans une même collection : la seconde reste à part
            taken.add(names[sid])
        if not names:
            result.append((collection, facts))
            continue
        mine = {e: v for e, v in facts["editions"].items() if v["series_id"] in names}
        key = {e: (names[v["series_id"]], _name(v["title"]), _name(v["publisher"])) for e, v in mine.items()}
        often = Counter(key.values())
        edition = {e: editions.setdefault(k, e) if often[k] == 1 else e for e, k in key.items()}
        spot = {v["id"]: (edition[v["edition_id"]], v["number"]) for v in facts["volumes"] if v["edition_id"] in mine}
        many = Counter(spot.values())
        result.append((collection, {
            "series": {names.get(s, s): {**v, "id": names.get(s, s), "own": s} for s, v in facts["series"].items()},
            "editions": {edition.get(e, e): {**v, "id": edition.get(e, e), "series_id": names.get(v["series_id"], v["series_id"])} for e, v in facts["editions"].items()},
            "volumes": [{**v, "own": v["id"], "edition_id": edition.get(v["edition_id"], v["edition_id"]),
                         "id": volumes.setdefault(spot[v["id"]], v["id"]) if v["id"] in spot and v["number"] is not None and many[spot[v["id"]]] == 1 else v["id"]}
                        for v in facts["volumes"]]}))
    return result


def twins(gathered, apart=()):
    """Séries possédées de même titre et d'identifiants différents, dans des collections différentes : à trancher par la personne."""
    apart = {tuple(sorted(p)) for p in apart}
    found = {}
    for collection, facts in gathered:
        for sid, item in facts["series"].items():
            if item["owned"] and _name(item["title"]):
                found.setdefault(_name(item["title"]), {}).setdefault(sid, []).append((collection["id"], item))
    result = []
    for ids in found.values():
        rows = sorted(ids.items())
        for n, (a, left) in enumerate(rows):
            for b, right in rows[n + 1:]:
                if {c for c, _ in left} & {c for c, _ in right} or tuple(sorted((a, b))) in apart:
                    continue  # la même collection a les deux : elles y sont déjà distinctes
                result.append({"ids": [a, b], "title": left[0][1]["title"], "sides": [
                    {"collection": c, "series": i, "title": item["title"], "publishers": item["publishers"], "owned": item["owned"]}
                    for i, side in ((a, left), (b, right)) for c, item in side]})
    return sorted(result, key=lambda r: (_key(r["title"]), r["ids"]))


def same_purchases(ledgers, gathered):
    """Achats identiques (montant, jour, tome ou libellé) notés dans plusieurs collections : au plus un par collection et par groupe."""
    facts, found = {c["id"]: f for c, f in gathered}, {}
    for collection, lines in ledgers:
        shelf = facts.get(collection["id"])
        if not shelf:
            continue
        volumes = {v.get("own", v["id"]): v for v in shelf["volumes"]}
        for line in lines:
            volume = volumes.get(line["volume_id"])
            if volume:
                title = shelf["series"][shelf["editions"][volume["edition_id"]]["series_id"]]["title"]
                what, label = (_name(title), volume["number"]), f"{title} t. {volume['number']}" if volume["number"] is not None else title
            else:
                what, label = (_name(line["label"]), None), line["label"]
            if line["kind"] != "achat" or not what[0]:
                continue
            found.setdefault((line["amount"], line["booked_on"], what), {}).setdefault(collection["id"], []).append({
                "collection": collection["id"], "line": line["id"], "key": f"{collection['id']}/{line['source']}/{line['source_id']}",
                "shop": line["shop"], "volume": volume["id"] if volume else None, "label": label})
    result = []
    for (amount, day, _), sides in found.items():
        for rank in range(max(map(len, sides.values()))):
            group = [lines[rank] for lines in sides.values() if len(lines) > rank]
            if len(group) > 1:
                result.append({"ids": sorted(s["key"] for s in group), "amount": amount, "booked_on": day, "label": group[0]["label"], "sides": group})
    return sorted(result, key=lambda r: (r["booked_on"] or "", r["label"], r["ids"]), reverse=True)


def merged_purchases(groups, decided, start=None, end=None, volumes=None):
    """Achats que la personne compte une seule fois, dans la période (AAAA-MM ou AAAA-MM-JJ) et le périmètre (`volumes` :
    {(collection, tome)}) : un côté que le filtre écarte n'est déjà pas compté."""
    wanted = {tuple(ids) for ids in decided}
    if volumes is not None:
        groups = [{**g, "sides": [s for s in g["sides"] if (s["collection"], s["volume"]) in volumes]} for g in groups]
    return [g for g in groups if len(g["sides"]) > 1 and tuple(g["ids"]) in wanted
            and (not start or (g["booked_on"] or "") >= start) and (not end or (g["booked_on"] or "") <= end + ("-31" if len(end) == 7 else ""))]



def once(report, merged):
    """Retire de `activity` les achats comptés une seule fois."""
    finance, months = dict(report["finance"]), {m["month"]: dict(m) for m in report["timeline"]}
    for group in merged:
        extra, too_many = len(group["sides"]) - 1, round(group["amount"] * (len(group["sides"]) - 1), 2)
        for key in ("paid", "purchases", "net"):
            finance[key] = round(finance[key] - too_many, 2)
        finance["lines"] -= extra
        month = months.get((group["booked_on"] or "")[:7])
        if month:
            month["paid"] = round(month["paid"] - too_many, 2)
    return {**report, "finance": finance, "timeline": [months[m] for m in sorted(months)],
            "merged": {"purchases": len(merged), "amount": round(sum(g["amount"] * (len(g["sides"]) - 1) for g in merged), 2)}}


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
            row["collections"].append({"id": collection["id"], "series": series.get("own", sid), **{k: part[k] for k in ("owned", "read", "missing")}})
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
    title, cover, editions, holders, own = None, (None, None), {}, [], {}
    for collection, facts in gathered:
        found = facts["series"].get(series_id)
        if not found:
            continue
        title = title or found["title"]
        if found["cover"] and not cover[0]:
            cover = (found["cover"], collection["id"])
        holders.append(collection["id"])
        own[collection["id"]] = found.get("own", series_id)
        for v in facts["volumes"]:
            edition = facts["editions"][v["edition_id"]]
            if edition["series_id"] != series_id:
                continue
            entry = editions.setdefault(edition["id"], {**{k: edition[k] for k in ("id", "title", "publisher", "status_label")}, "volumes": {}})
            volume = entry["volumes"].setdefault(v["id"], {"id": v["id"], "number": v["number"], "title": v["title"], "states": []})
            volume["states"].append({"collection": collection["id"], "volume": v.get("own", v["id"]), "owned": v["state"] == "possede", **{k: v[k] for k in (
                "state", "read", "read_at", "acquired_at", "loaned_to", "order_status", "copies", "paid")}})
    if not holders:
        return None
    for entry in editions.values():
        entry["volumes"] = sorted(entry["volumes"].values(), key=lambda v: (v["number"] is None, v["number"] or 0, v["id"]))
    return {"id": series_id, "title": title, "cover": cover[0], "cover_collection": cover[1], "holders": holders, "own": own,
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
