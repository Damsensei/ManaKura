"""Toutes les collections d'une personne, réunies pour être comparées à une source qui n'en connaît qu'une (app/sources_diff.py).

MangaCollec garde une collection par pseudo ; ManaKura, plusieurs par personne. L'union porte sur les collections dont elle est
propriétaire, archivées comprises : archivés ou non, ces tomes sont chez elle. Celles qu'on lui partage n'en sont pas.

Un même tome n'a pas toujours le même identifiant partout : `local-…` là où il a été saisi à la main ou importé d'un fichier,
celui de la source ailleurs. `_aliases` rapproche les deux par ISBN, puis par numéro dans une édition déjà rapprochée. Au moindre
doute, rien n'est rapproché : l'écart reste à l'écran et la personne tranche."""
import threading
from collections import Counter, defaultdict
from contextlib import contextmanager

from . import catalog as catalog_module
from . import db, overrides, registry, rejoin, shelves, timeutil

KINDS = ("volume", "edition", "box")
KEPT = 16
_LOCK = threading.Lock()
_known = {}  # collection → (version, contenu)


def local(ref):
    """Élément créé dans ManaKura : il n'existe sur aucune source."""
    return str(ref or "").startswith(overrides.LOCAL)


def series_of(found, kind, ref):
    if kind == "edition":
        return (found["editions"].get(ref) or {}).get("series_id")
    edition = ((found["volumes"] if kind == "volume" else found["boxes"]).get(ref) or {}).get("edition_id")
    return (found["editions"].get(edition) or {}).get("series_id")


def _read(connection):
    cat = catalog_module.Catalog(connection)
    found = {
        "series": {k: {"title": s["title"]} for k, s in cat.series.items()},
        "editions": {k: {"series_id": e["series_id"], "title": e["title"]} for k, e in cat.editions.items()},
        "volumes": {k: {"edition_id": v["edition_id"], "number": v["number"], "title": v["title"], "isbn": rejoin.isbn13(v["isbn"])}
                    for k, v in cat.volumes.items()},
        "boxes": {k: {"edition_id": b["edition_id"], "title": b["title"]} for k, b in cat.boxes.items()},
        "removed": cat.removed_series,
    }

    def kept(kind, ref):  # une série retirée d'une collection n'y compte plus
        return series_of(found, kind, ref) not in cat.removed_series

    found["state"] = {
        "volume": {ref: True for ref in cat.possessions if kept("volume", ref)},
        "edition": {ref: bool(value) for ref, value in cat.follows.items() if kept("edition", ref)},
        "box": {ref: True for ref in cat.collection_boxes},
    }
    found["present"] = cat.collection_series | {series_of(found, "box", ref) for ref in cat.collection_boxes}
    return found


class View:
    """Une collection, telle que la personne la voit."""

    def __init__(self, item, connection):
        self.id, self.name, self.archived = item["id"], item["name"], bool(item["archived_at"])
        version = (db.data_version(connection), timeutil.today())
        with _LOCK:
            known = _known.get(self.id)
        if not known or known[0] != version:
            known = (version, _read(connection))
            with _LOCK:
                _known.pop(self.id, None)
                while len(_known) >= KEPT:
                    _known.pop(next(iter(_known)))
                _known[self.id] = known
        self.__dict__.update(known[1])  # series, editions, volumes, boxes, removed, state, present
        self.linked = bool(db.get_meta(connection, "server_link"))
        self.source = {}  # rempli par app/sources_diff.py
        self.alias = {}


def owned(collection_id):
    """Collections du propriétaire de celle-ci, dans son ordre. Base d'essai sans compte : elle seule."""
    found = registry.collection(collection_id)
    if not found:
        return [{"id": collection_id, "name": "Ma collection", "archived_at": None}]
    return [c for c in registry.visible(found["owner_id"]) if c["owner_id"] == found["owner_id"] and c["role"] == "proprietaire"] or [found]


@contextmanager
def plainly(collection_id):
    """Dans cette collection, hors lecture seule : les connecteurs s'y disent tous coupés (app/connectors.py). L'appelant ne fait que lire."""
    token = db.READ_ONLY.set(False)
    try:
        with db.use(collection_id), db.session() as connection:
            yield connection
    finally:
        db.READ_ONLY.reset(token)


def views(collection_id, describe):
    """(collections lues, collections illisibles). `describe(view, connection)` y ajoute ce que la source en dit."""
    items = owned(collection_id)
    by_id = {item["id"]: item for item in items}

    def read(key):
        with db.session() as connection:
            view = View(by_id[key], connection)
        with plainly(key) as connection:
            view.source = describe(connection)
        return view
    found, broken = shelves.gather(items, read)
    return [view for _, view in found], broken


# ---- rapprochement des identifiants --------------------------------------------------------------
def _once(pairs):
    """Ne garde que les correspondances sans concurrent : {de: vers}."""
    pairs = {mine: next(iter(theirs)) for mine, theirs in pairs.items() if len(theirs) == 1}
    count = Counter(pairs.values())
    return {mine: theirs for mine, theirs in pairs.items() if count[theirs] == 1}


class Index:
    """Éléments connus des collections reliées à la source, sous l'identifiant de la source."""

    def __init__(self, sources):
        self.editions, self.volumes, self.boxes = {}, {}, {}
        for view in reversed(sources):
            self.editions.update({k: e for k, e in view.editions.items() if not local(k)})
            self.volumes.update({k: v for k, v in view.volumes.items() if not local(k)})
            self.boxes.update({k: b for k, b in view.boxes.items() if not local(k)})
        self.by_isbn, self.by_number, self.boxes_by_edition = defaultdict(set), defaultdict(set), defaultdict(set)
        for key, volume in self.volumes.items():
            if volume["isbn"]:
                self.by_isbn[volume["isbn"]].add(key)
            if volume["number"] is not None:
                self.by_number[volume["edition_id"], volume["number"]].add(key)
        for key, box in self.boxes.items():
            self.boxes_by_edition[box["edition_id"], catalog_module.normalize(box["title"])].add(key)


def match(view, index):
    """{identifiant dans cette collection: celui de la source}, pour ce qui a été créé ici."""
    mine = {k: v for k, v in view.volumes.items() if local(k)}
    pairs = defaultdict(set)
    for key, volume in mine.items():
        for other in index.by_isbn.get(volume["isbn"], ()) if volume["isbn"] else ():
            theirs, numbers = index.volumes[other], (volume["number"], index.volumes[other]["number"])
            doubt = None not in numbers and numbers[0] != numbers[1]
            # Même édition que la source : app/rejoin.py les aurait déjà réunis s'il n'y avait pas de doute.
            doubt = doubt or (not local(volume["edition_id"]) and (volume["edition_id"] != theirs["edition_id"] or other in view.volumes))
            pairs[key].add(None if doubt else other)
    volumes = {k: v for k, v in _once(pairs).items() if v}
    places = defaultdict(set)
    for key, other in volumes.items():
        if local(mine[key]["edition_id"]):
            places[mine[key]["edition_id"]].add(index.volumes[other]["edition_id"])
    editions = _once(places)
    taken, pairs = set(volumes.values()), defaultdict(set)
    for key, volume in mine.items():
        edition = editions.get(volume["edition_id"]) if local(volume["edition_id"]) else volume["edition_id"]
        if key in volumes or edition is None or volume["number"] is None:
            continue
        for other in index.by_number.get((edition, volume["number"]), ()):
            theirs = index.volumes[other]
            doubt = (other in taken or (volume["isbn"] and theirs["isbn"]) or rejoin._title(volume) != rejoin._title(theirs)
                     or (other in view.volumes and not local(volume["edition_id"])))
            pairs[key].add(None if doubt else other)
    volumes.update({k: v for k, v in _once(pairs).items() if v})
    places = defaultdict(set)
    for key, other in editions.items():
        if key in view.editions and local(view.editions[key]["series_id"]) and other in index.editions:
            places[view.editions[key]["series_id"]].add(index.editions[other]["series_id"])
    boxes = defaultdict(set)
    for key, box in view.boxes.items():
        if local(key):
            edition = editions.get(box["edition_id"], box["edition_id"])
            boxes[key] |= index.boxes_by_edition.get((edition, catalog_module.normalize(box["title"])), set())
    return {**volumes, **editions, **_once(places), **_once(boxes)}


# ---- union -----------------------------------------------------------------------------------------
class Union:
    """Ce que la personne possède et suit, toutes ses collections réunies."""

    def __init__(self, found, sources):
        self.views = found
        index = Index(sources)
        self.state = {kind: {} for kind in KINDS}
        self.holders = defaultdict(list)  # (sorte, élément) → [(collection, identifiant là-bas, valeur)]
        for view in found:
            view.alias = match(view, index)
            view.back = {theirs: mine for mine, theirs in view.alias.items()}
            view.home = {view.alias.get(s, s) for s in view.present}
            for kind in KINDS:
                for ref, value in view.state[kind].items():
                    key = view.alias.get(ref, ref)
                    self.holders[kind, key].append((view, ref, value))
                    # Suivie quelque part l'emporte sur abandonnée.
                    self.state[kind][key] = self.state[kind].get(key, False) or value
        self.order = [*sources, *(v for v in found if v not in sources)]

    def _first(self, table, key):
        for view in self.order:
            row = getattr(view, table).get(key) or getattr(view, table).get(view.back.get(key))
            if row:
                return view, row
        return None, {}

    def place(self, kind, ref):
        """(fiche, série, édition), sous les identifiants de la source quand ils sont connus."""
        row = {}
        if kind == "edition":
            edition = ref
        else:
            view, row = self._first("volumes" if kind == "volume" else "boxes", ref)
            edition = row.get("edition_id")
            edition = view.alias.get(edition, edition) if view else None
        view, found = self._first("editions", edition)
        series = found.get("series_id")
        return row, (view.alias.get(series, series) if view else None), edition

    def title(self, table, key):
        return self._first(table, key)[1].get("title")

    def living(self, series_id):
        """Collections où cette série se trouve, telle que la personne la voit."""
        return [v for v in self.views if series_id and series_id in v.home]
