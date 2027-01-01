"""Vitrine : ce qu'un Viewer ou un lien public voit d'une collection, et rien d'autre.

Liste fermée : chaque champ envoyé est nommé ici. Séries, éditions, éditeurs, descriptif, tomes possédés et manquants ;
jamais de prix, d'achat, de commande, de budget, de prêt, de note, de lecture ni de date d'ajout. Un champ ajouté au
catalogue n'apparaît donc pas ici tout seul. Lecture seule : ne demande rien aux sites extérieurs."""
import json

from . import catalog, enrich, timeutil

SHOWN = ("possede", "manquant", "a_paraitre", "date_inconnue", "autre_edition")


def _volume(view):
    return {"id": view["id"], "number": view["number"], "title": view["title"], "state": view["state"] if view["state"] in SHOWN else "non_suivi",
            "release_date": view["release_date"], "isbn": view["isbn"], "image": view["image"]}


def _edition(view, volumes):
    return {"id": view["id"], "title": view["edition"], "publisher": view["publisher"], "status_label": view["status_label"],
            "released": view["released"], "total": view["total"], "owned": view["owned"], "missing": view["missing"],
            "volumes": [_volume(v) for v in sorted(volumes, key=lambda v: (v["number"] is None, v["number"] or 0))]}


def _numbers(volumes):
    """Numéros manquants, en clair : « 4 à 6, 9 »."""
    found = sorted({v["number"] for v in volumes if v["state"] == "manquant" and v["number"] is not None})
    runs = []
    for number in found:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ", ".join(f"{a:g}" if a == b else f"{a:g} à {b:g}" if b > a + 1 else f"{a:g}, {b:g}" for a, b in runs)


def build(connection):
    """{today, series: [{id, title, type, demographic, authors, genres, publishers, cover, owned, missing, upcoming, missing_numbers, editions}]}"""
    data = catalog.Catalog(connection)
    editions, volumes = data.collection()
    inside = {}
    for view in volumes:
        inside.setdefault(view["edition_id"], []).append(view)
    series = {}
    for edition_id, view in editions.items():
        item = series.setdefault(view["series_id"], {
            "id": view["series_id"], "title": view["series"], "type": view["type"], "demographic": view["demographic"], "authors": list(view["authors"]), "genres": list(view["kinds"]),
            "publishers": [], "cover": None, "owned": 0, "missing": 0, "upcoming": 0, "missing_numbers": [], "editions": []})
        mine = inside.get(edition_id, [])
        item["editions"].append(_edition(view, mine))
        item["cover"] = item["cover"] or view["cover"]
        for key in ("owned", "missing", "upcoming"):
            item[key] += view[key]
        if view["publisher"] not in item["publishers"]:
            item["publishers"].append(view["publisher"])
        numbers = _numbers(mine)
        if numbers:
            item["missing_numbers"].append({"edition": view["edition"], "numbers": numbers})
    return {"today": timeutil.today(), "series": sorted(series.values(), key=lambda s: s["title"].casefold())}


def full(connection):
    """La vitrine et les descriptifs de ses séries."""
    data = build(connection)
    return {**data, "summaries": _summaries(connection, {s["id"] for s in data["series"]})}


def _summaries(connection, wanted):
    """{série: {text, source, url}} : descriptifs déjà en cache, dans la langue choisie pour la collection. Le cache
    connaît aussi des séries retirées ou jamais ajoutées : elles ne sortent pas."""
    language = enrich.content_language(connection)
    found = {}
    for row in connection.execute("SELECT series_id, anilist_json, wiki_json FROM series_info"):
        if row["series_id"] not in wanted:
            continue
        chosen = enrich.synopsis(json.loads(row["wiki_json"]) if row["wiki_json"] else None, json.loads(row["anilist_json"]) if row["anilist_json"] else None, language)
        if chosen["text"]:
            found[row["series_id"]] = {k: chosen[k] for k in ("text", "source", "url")}
    return found
