"""Surveillance des prix : relevé régulier de quelques tomes que l'utilisateur veut acheter.

Seulement les tomes « à acheter » et ceux des envies qui ont un seuil d'alerte ; jamais toute la collection.
Rythme réglable (Paramètres › Prix et boutiques) : toutes les `price_watch_hours` heures, `price_watch_count` tomes
au plus, dont le dernier relevé a plus de `price_cache_days` jours. Mêmes règles que « Comparer les prix »
(robots.txt, 3 à 5 s par site, nom de MangaTrack) ; une boutique qui refuse n'est plus sollicitée jusqu'au
passage suivant."""
import json
import logging
from datetime import datetime, timedelta

from . import catalog as catalog_module, connectors, db, jobs, notify, pricing, timeutil

log = logging.getLogger("mangatrack.price_watch")
_job = jobs.Job("price-watch", "La surveillance des prix est déjà en cours.", total=0, done=0)


def _released(volume, today):
    return volume["release_date"] == catalog_module.PAST or bool(volume["release_date"] and volume["release_date"] <= today)


def candidates(connection, cat):
    """Tomes à relever, le plus utile d'abord : seuil d'alerte, priorité, relevé le plus ancien."""
    today, days = timeutil.today(), db.get_setting(connection, "price_cache_days")
    limit = (timeutil.now() - timedelta(days=days)).isoformat()
    wanted = pricing.used_targets(connection, cat)
    priorities = {r["ref_id"]: r["priority"] or 2 for r in connection.execute(
        "SELECT ref_id, priority FROM todos WHERE kind='volume' AND status='a_acheter'")}
    last = {r[0]: r[1] for r in connection.execute(
        "SELECT volume_id, MAX(MAX(fetched_at, COALESCE(tried_at, ''))) FROM prices GROUP BY volume_id")}
    rows = []
    for volume_id in dict.fromkeys([*wanted, *priorities]):
        volume = cat.volumes.get(volume_id)
        if not volume or volume_id in cat.possessions or not _released(volume, today) or (last.get(volume_id) or "") > limit:
            continue
        rows.append((volume_id not in wanted, priorities.get(volume_id, 2), last.get(volume_id) or "", volume_id))
    return [row[-1] for row in sorted(rows)]


def run():
    """Un passage. Retourne et enregistre le bilan {at, checked, found, refused[], waiting}."""
    with db.session() as connection:
        cat = catalog_module.Catalog(connection)
        ids = candidates(connection, cat)
        count = db.get_setting(connection, "price_watch_count")
        shop_list = pricing.scanned_shops(cat.settings["shops"])
        targets = [v for v in (pricing._volume(cat, i) for i in ids[:count]) if v]
    _job.update(total=len(targets))
    found, refused = 0, {}
    checked = 0
    for index, volume in enumerate(targets, start=1):
        open_shops = [s for s in shop_list if s["id"] not in refused]
        if not open_shops:   # aucune boutique ne répond : les tomes restants attendent le passage suivant
            break
        checked = index
        rows = pricing.shop_prices(volume, open_shops, refresh=False)
        refused.update({r["shop"]: r["name"] for r in rows if r["status"] == "refuse" and not r["cached"]})
        found += any(r["status"] == "ok" for r in rows)
        _job.update(done=index)
    summary = {"at": timeutil.now_iso(), "checked": checked, "found": found, "refused": sorted(refused.values()),
               "waiting": max(0, len(ids) - checked)}
    with db.session() as connection:
        db.set_meta(connection, "price_watch_last", json.dumps(summary, ensure_ascii=False))
        hits = pricing.target_hits(connection, [v["id"] for v in targets])
    notify.notify_targets(hits)
    return summary


def start():
    if not connectors.is_enabled("shops"):
        raise ValueError("Connecteur « Boutiques » désactivé (Paramètres › Services connectés).")
    return _job.start(run)


def status():
    with db.session() as connection:
        last = json.loads(db.get_meta(connection, "price_watch_last") or "null")
        waiting = len(candidates(connection, catalog_module.Catalog(connection)))
    return {**_job.status(), "last": last, "waiting": waiting, "available": connectors.is_enabled("shops")}


def tick():
    """Appelé chaque minute par le planificateur : lance un passage quand l'intervalle est écoulé."""
    with db.session() as connection:
        if not db.get_setting(connection, "price_watch_enabled"):
            return False
        hours = db.get_setting(connection, "price_watch_hours")
        started = db.get_meta(connection, "price_watch_started")
        if started and timeutil.now() - datetime.fromisoformat(started) < timedelta(hours=hours):
            return False
        if not connectors.is_enabled("shops", connection):
            return False
        # Écrit avant le passage : un redémarrage ne relance pas aussitôt les mêmes lectures.
        db.set_meta(connection, "price_watch_started", timeutil.now_iso())
    try:
        start()
    except RuntimeError:
        return False
    return True
