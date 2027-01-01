"""Lecture de plusieurs collections à la fois : quelles collections cette personne peut voir, et les faits de chacune.

Seul endroit où une requête quitte « sa » collection pour en lire d'autres. Le droit est relu à chaque appel
(`registry.visible`), la lecture se fait base verrouillée (`db.READ_ONLY`), et une collection illisible est signalée au
lieu d'arrêter les autres. Rien n'est écrit ni enregistré : les faits gardés en mémoire suivent la version de la base.

Ne calcule ni total, ni classe : voir app/ensemble.py (statistiques) et core/classes.js (classes)."""
import threading
from contextlib import contextmanager

from . import auth, catalog, db, registry, timeutil

_LOCK = threading.Lock()
_facts = {}  # collection -> (version, faits)
KEPT = 64


def visible(user):
    """Collections ouvertes à cette personne, chacune une seule fois, sans rien d'interne."""
    found = {}
    for item in registry.visible(user["id"]):
        if item["id"] in found:
            continue
        owner = user["username"] if item["owner_id"] == user["id"] else auth.public_user(registry.user(item["owner_id"]))["username"]
        found[item["id"]] = {"id": item["id"], "name": item["name"], "role": item["role"], "owner": owner,
                             "archived": bool(item["archived_at"]), "shared": bool(item["shared"])}
    return list(found.values())


@contextmanager
def reading(collection_id):
    """Travaille dans une collection sans pouvoir y écrire."""
    token = db.READ_ONLY.set(True)
    try:
        with db.use(collection_id):
            yield
    finally:
        db.READ_ONLY.reset(token)


def _build(connection):
    cat = catalog.Catalog(connection)
    editions, volumes = cat.collection()
    series = {}
    for view in editions.values():
        item = series.setdefault(view["series_id"], {
            "id": view["series_id"], "title": view["series"], "demographic": view["demographic"],
            "genres": [{"id": i, "label": label} for i, label in zip(view["kind_ids"], view["kinds"])],
            "publishers": [], "cover": None, "owned": 0, "missing": 0})
        item["owned"] += view["owned"]
        item["missing"] += view["missing"]
        if view["publisher"] not in item["publishers"]:
            item["publishers"].append(view["publisher"])
        item["cover"] = item["cover"] or view["cover"]
    kept = ("id", "edition_id", "number", "title", "state", "read", "read_at", "read_on", "acquired_at", "loaned_to", "order_status",
            "copies", "price_new", "paid", "isbn")
    return {
        "series": series,
        "editions": {e: {"id": e, "series_id": v["series_id"], "title": v["edition"], "publisher": v["publisher"],
                         "status_label": v["status_label"], "following": v["following"], "owned": v["owned"]} for e, v in editions.items()},
        "volumes": [{k: v[k] for k in kept} for v in volumes],
    }


def facts(collection_id):
    """{series, editions, volumes} d'une collection ; recalculé seulement si elle a changé (ou le jour)."""
    with reading(collection_id), db.session() as connection:
        version = (db.data_version(connection), timeutil.today())
        with _LOCK:
            known = _facts.get(collection_id)
        if known and known[0] == version:
            return known[1]
        built = _build(connection)
    with _LOCK:
        _facts.pop(collection_id, None)
        while len(_facts) >= KEPT:
            _facts.pop(next(iter(_facts)))
        _facts[collection_id] = (version, built)
    return built


def gather(items, read=None):
    """(collections lues avec leurs faits, collections illisibles). `read(id)` : autre lecture que les faits."""
    found, broken = [], []
    for item in items:
        try:
            if read:
                with reading(item["id"]):
                    result = read(item["id"])
            else:
                result = facts(item["id"])
        except registry.DAMAGED as error:
            registry.mark_damaged(item["id"], error)
            broken.append(item)
        except db.Replaced:  # supprimée ou remplacée pendant la lecture
            broken.append(item)
        else:
            found.append((item, result))
    return found, broken
