"""Rééditions (audit 2026-12, B6) : nouvelle édition d'une série dont l'utilisateur possède des tomes.

`detect` est appelé par `sync.store_catalog` avant l'enregistrement d'une page : une édition
inconnue n'est « nouvelle » que si la page de sa série avait déjà été lue en entier
(`series.fetched_at`) ; première lecture d'une série ou première synchronisation ne signalent rien.
`visible` écarte ensuite les faux positifs : série non possédée, édition déjà suivie ou possédée,
édition ancienne ajoutée tardivement au catalogue."""
from datetime import date, timedelta

from . import timeutil

RECENT_DAYS = 90     # un tome sorti depuis moins de 90 jours (ou à venir) à la découverte
SHOWN_DAYS = 180     # au-delà, l'annonce n'est plus affichée


def detect(connection, editions):
    """Éditions de la page encore inconnues, pour des séries déjà lues : [(edition_id, series_id)]."""
    known = {r[0] for r in connection.execute("SELECT id FROM editions")}
    read = {r[0] for r in connection.execute("SELECT id FROM series WHERE fetched_at IS NOT NULL")}
    return [(e["id"], e["series_id"]) for e in editions if e["id"] not in known and e.get("series_id") in read]


def remember(connection, found):
    now = timeutil.now_iso()
    connection.executemany("INSERT OR IGNORE INTO new_editions(edition_id, series_id, found_at) VALUES(?,?,?)",
                           [(edition_id, series_id, now) for edition_id, series_id in found])


def visible(cat):
    """Annonces à montrer, la plus récente d'abord. `cat` : Catalog déjà chargé."""
    since = (timeutil.now() - timedelta(days=SHOWN_DAYS)).isoformat()
    rows = cat.connection.execute("SELECT * FROM new_editions WHERE dismissed=0 AND found_at>=? ORDER BY found_at DESC, edition_id",
                                  (since,)).fetchall()
    if not rows:
        return []
    owned_editions = {cat.volumes[v]["edition_id"] for v in cat.possessions if v in cat.volumes}
    owned_series = {cat.editions[e]["series_id"] for e in owned_editions if e in cat.editions}
    found = []
    for row in rows:
        edition = cat.editions.get(row["edition_id"])
        if not edition or edition["series_id"] not in owned_series or edition["series_id"] in cat.removed_series:
            continue
        if edition["id"] in owned_editions or edition["id"] in cat.follows or edition["id"] in cat.removed_editions:
            continue
        volumes = cat.volumes_by_edition.get(edition["id"], [])
        dates = sorted(v["release_date"] for v in volumes if v["release_date"])
        limit = (date.fromisoformat(row["found_at"][:10]) - timedelta(days=RECENT_DAYS)).isoformat()
        if dates and dates[-1] < limit:
            continue
        found.append({
            "id": edition["id"], "series_id": edition["series_id"], "series": cat.series.get(edition["series_id"], {}).get("title") or "?",
            "edition": edition.get("title") or "Édition simple", "publisher": cat.publishers.get(edition["publisher_id"]),
            "volumes": edition["volumes_count"] or len(volumes), "release_date": dates[0] if dates else None,
            "image": next((v["image_url"] for v in volumes if v["image_url"]), None), "found_at": row["found_at"]})
    return found


def dismiss(connection, edition_id):
    """« Vu » : l'annonce n'est plus affichée. False si elle n'existe pas."""
    return bool(connection.execute("UPDATE new_editions SET dismissed=1 WHERE edition_id=?", (edition_id,)).rowcount)
