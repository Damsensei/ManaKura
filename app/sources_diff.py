"""Écarts entre ManaKura et les sources synchronisées (MangaCollec aujourd'hui, d'autres sites ensuite).

Une source ne connaît qu'une collection par pseudo ; une personne peut en avoir plusieurs ici. La comparaison porte donc sur
**toutes ses collections réunies** (app/profile_view.py), quelle que soit celle qui est ouverte : déplacer une série de l'une à
l'autre ne crée aucun écart. Trois types d'éléments :
- volume  : tome possédé (True) ou non (False) ;
- edition : édition suivie (True), abandonnée (False) ou absente (None) ;
- box     : coffret possédé (True) ou non (False).

Côté source : la dernière copie lue dans les collections où le connecteur est actif. Le même pseudo dans deux collections compte
une fois (la lecture la plus récente) ; deux pseudos différents sont réunis.

Arbitrage, écart par écart (table `source_decisions` de la collection reliée, identifiants de la source) :
- push   : ManaKura fait foi, l'écart est « à reporter » sur la source. Après la synchronisation
           suivante, `reconcile` le ferme si la source est à jour ;
- source : reprendre la valeur de la source, dans la ou les collections concernées (aucune décision gardée) ;
- ignore : écart assumé, plus proposé tant que la valeur ManaKura ne change pas ;
- reset  : annuler la décision.
Une décision porte la valeur ManaKura au moment du choix (`expected`) : si l'utilisateur change
ensuite l'élément dans ManaKura, la décision devient caduque et l'écart est à nouveau proposé.

Une collection illisible fausserait l'union : seuls les écarts certains sans elle (possédé ici, absent là-bas) sont montrés.
Une collection archivée compte, mais n'est jamais modifiée.

Rien n'est écrit sur une source : MangaCollec n'offre aucune écriture autorisée (pas d'API officielle,
API de l'application protégée contre les clients tiers ; docs/sources-et-limites.md). Le report se fait
par l'utilisateur, guidé par la liste `outgoing`.

Ajouter un site : une entrée dans SOURCES avec `snapshot(connection)` qui renvoie
({"volume": {...}, "edition": {...}, "box": {...}}, None) ou (None, raison), et `url(series_id)`.
"""
import json
from contextlib import ExitStack

from . import backup, config, connectors, db, library, profile_view, runtime, shelves, timeutil
from . import catalog as catalog_module
from .profile_view import KINDS, local

CHOICES = ("push", "source", "ignore", "reset")
_KIND_ORDER = {"edition": 0, "volume": 1, "box": 2}


INACTIVE = "Connecteur MangaCollec inactif."
UNNAMED = "Aucun profil MangaCollec : renseigner le pseudo dans Connecteurs."
UNREAD = "Collection MangaCollec pas encore lue : lancer une synchronisation."
UNREADABLE = "Une de vos collections est illisible : la comparaison reprendra quand elle sera revenue."
GUEST = "La comparaison porte sur toutes les collections du propriétaire : lui seul peut la voir."


# ---- sources comparables ---------------------------------------------------------------------
def _mangacollec_active(connection):
    return db.get_meta(connection, "mangacollec_disabled") != "1" and connectors.is_enabled("mangacollec", connection)


def _mangacollec_base(connection):
    """Dernière copie lue de la collection publique MangaCollec (tables follows, possessions, box_possessions)."""
    return {
        "volume": {r["volume_id"]: True for r in connection.execute("SELECT volume_id FROM possessions")},
        "edition": {r["edition_id"]: bool(r["following"]) for r in connection.execute("SELECT edition_id, following FROM follows")},
        "box": {r["box_id"]: True for r in connection.execute("SELECT box_id FROM box_possessions")},
    }


def _mangacollec_snapshot(connection):
    if not _mangacollec_active(connection):
        return None, INACTIVE
    if not runtime.mangacollec_user():
        return None, UNNAMED
    if not db.get_meta(connection, "user"):
        return None, UNREAD
    return _mangacollec_base(connection), None


SOURCES = {
    "mangacollec": {
        "name": "MangaCollec",
        "snapshot": _mangacollec_snapshot,
        "profile": lambda connection: runtime.mangacollec_user(),
        "last_sync": lambda connection: db.get_meta(connection, "last_collection_sync"),
        "url": lambda series_id: f"{config.MANGACOLLEC_BASE}/series/{series_id}",
    },
}


# ---- collections réunies ----------------------------------------------------------------------
def _describe(connection):
    """Ce que chaque source a laissé dans la collection ouverte."""
    found = {}
    for source_id, spec in SOURCES.items():
        snapshot, reason = spec["snapshot"](connection)
        found[source_id] = {"snapshot": snapshot, "reason": reason, "profile": spec["profile"](connection), "last_sync": spec["last_sync"](connection)}
    found["base"] = _mangacollec_base(connection) if _mangacollec_active(connection) else {}
    return found


def _readings(views, source_id):
    """Collections dont la copie fait foi : une par pseudo, la dernière lue. Une archivée ne se synchronise plus."""
    best = {}
    for view in views:
        found = view.source[source_id]
        if view.archived or found["snapshot"] is None:
            continue
        key = (found["profile"] or "").casefold()
        if key not in best or (found["last_sync"] or "") > (best[key].source[source_id]["last_sync"] or ""):
            best[key] = view
    return [v for v in views if v in best.values()]


def _merged(snapshots):
    result = {kind: {} for kind in KINDS}
    for snapshot in snapshots:
        for kind in KINDS:
            for ref, value in snapshot[kind].items():
                result[kind][ref] = result[kind].get(ref, False) or value
    return result


class _Comparison:
    """Une source face à toutes les collections de la personne."""

    def __init__(self, views, broken, source_id):
        self.source_id, self.views, self.broken = source_id, views, broken
        self.sources = _readings(views, source_id)
        self.reason = None
        if not self.sources:
            reasons = {v.source[source_id]["reason"] for v in views if not v.archived}
            self.reason = UNREADABLE if broken else next((r for r in (UNREAD, UNNAMED, INACTIVE) if r in reasons), INACTIVE)
            return
        self.union = profile_view.Union(views, self.sources)
        theirs = _merged([v.source[source_id]["snapshot"] for v in self.sources])
        self.current = {(kind, ref): (mine, other) for kind, ref, mine, other in _compare(self.union.state, theirs)
                        if not broken or mine is True}
        self.writable = [v for v in views if not v.archived]

    def host(self, kind=None, ref=None):
        """Collection reliée à la source : celle qui cite l'élément, sinon la première."""
        return next((v for v in self.sources if kind and ref in v.source[self.source_id]["snapshot"][kind]), self.sources[0])


def _load(collection_id):
    return profile_view.views(collection_id, _describe)


def _compare(mine, theirs):
    """(kind, ref, valeur ManaKura, valeur source) pour chaque élément qui diffère."""
    for kind in KINDS:
        a, b = mine.get(kind, {}), theirs.get(kind, {})
        for ref in set(a) | set(b):
            va, vb = a.get(ref), b.get(ref)
            if kind != "edition":
                va, vb = bool(va), bool(vb)
            if va != vb:
                yield kind, ref, va, vb


# ---- présentation ----------------------------------------------------------------------------
def _state_label(kind, value):
    if kind == "edition":
        return {True: "Suivie", False: "Abandonnée", None: "Absente"}[value]
    return "Possédé" if value else "Absent"


def _side(kind, mine, theirs):
    if kind == "edition":
        if mine is None:
            return "source_only"
        if theirs is None:
            return "manakura_only"
        return "different"
    return "manakura_only" if mine else "source_only"


def _pushable(union, kind, ref):
    """Un élément créé dans ManaKura (identifiant local-…), sans équivalent connu, n'existe pas sur la source."""
    _, series_id, edition_id = union.place(kind, ref)
    return not any(local(x) for x in (ref, edition_id, series_id))


def _item(union, kind, ref, mine, theirs):
    row, series_id, edition_id = union.place(kind, ref)
    living = union.living(series_id)
    holders = [view for view, _, value in union.holders.get((kind, ref), ()) if value] or living
    item = {
        "kind": kind, "ref_id": ref, "series_id": series_id,
        "series_title": union.title("series", series_id) or "Série inconnue du catalogue local",
        "edition_id": edition_id, "edition_title": union.title("editions", edition_id) or ("Édition simple" if union.place("edition", edition_id)[1] else None),
        "manakura": mine, "source": theirs,
        "manakura_label": _state_label(kind, mine), "source_label": _state_label(kind, theirs),
        "side": _side(kind, mine, theirs), "pushable": not any(local(x) for x in (ref, edition_id, series_id)),
        "series_removed": not living and any(series_id in v.removed for v in union.views),
        "collections": [v.name for v in holders],
    }
    if kind == "volume":
        item["number"] = row.get("number")
    elif kind == "box":
        item["box_title"] = row.get("title") or "Coffret"
    return item


def _sort_key(item):
    return (item["series_title"].casefold(), item["edition_title"] or "", _KIND_ORDER[item["kind"]],
            item.get("number") if item.get("number") is not None else float("inf"), item["ref_id"])


def _ranges(numbers):
    return library._ranges(numbers)


def _outgoing(spec, items):
    """Changements « à reporter », regroupés par série avec un lien vers la page de la source."""
    groups = {}
    for item in items:
        group = groups.setdefault(item["series_id"] or "", {
            "series_id": item["series_id"], "series_title": item["series_title"],
            "url": spec["url"](item["series_id"]) if item["series_id"] else None,
            "add": {}, "remove": {}, "actions": [], "count": 0})
        group["count"] += 1
        edition = item["edition_title"] or "Édition inconnue"
        if item["kind"] == "volume":
            target = group["add"] if item["manakura"] else group["remove"]
            target.setdefault(edition, []).append(item.get("number"))
        elif item["kind"] == "edition":
            verb = {True: "Suivre", False: "Marquer abandonnée", None: "Retirer de la collection"}[item["manakura"]]
            group["actions"].append(f"{verb} : {edition}")
        else:
            verb = "Cocher" if item["manakura"] else "Décocher"
            group["actions"].append(f"{verb} le coffret « {item['box_title']} » ({edition})")
    result = []
    for group in groups.values():
        lines = list(group.pop("actions"))
        for key, verb in (("add", "Cocher"), ("remove", "Décocher")):
            for edition, numbers in group.pop(key).items():
                known = [n for n in numbers if isinstance(n, int)]
                unknown = len(numbers) - len(known)
                text = f"{verb} t. {_ranges(known)}" if known else f"{verb} {unknown} tome(s)"
                if known and unknown:
                    text += f" et {unknown} tome(s) sans numéro"
                lines.append(f"{text} : {edition}")
        group["lines"] = sorted(lines)
        result.append(group)
    return sorted(result, key=lambda g: g["series_title"].casefold())


# ---- rapport, décisions, vérification ---------------------------------------------------------
def _decisions(views):
    """Décision la plus récente de chaque écart. Le connecteur a pu passer d'une collection à l'autre : toutes sont relues."""
    found = {}
    for view in views:
        with db.use(view.id), db.session() as connection:
            for row in map(dict, connection.execute("SELECT * FROM source_decisions")):
                key = (row["source"], row["kind"], row["ref_id"])
                if key not in found or (row["decided_at"] or "") > (found[key]["decided_at"] or ""):
                    found[key] = row
    return found


def report(collection_id=None, owner=True):
    """Écarts par source, avec la décision prise pour chacun et la liste à reporter. Le même quelle que soit la collection
    ouverte ; jamais montré à une personne invitée dans l'une d'elles."""
    nothing = {"items": [], "outgoing": [], "counts": {"total": 0, "to_decide": 0, "push": 0, "ignore": 0}}
    if not owner:
        return {"sources": [{"id": i, "name": s["name"], "last_sync": None, "available": False, "reason": GUEST, **nothing}
                            for i, s in SOURCES.items()], "to_decide": 0, "collections": [], "unavailable": [], "partial": False}
    sources = []
    with db.LOCK:  # toutes les collections au même instant
        views, broken = _load(collection_id or db.COLLECTION.get())
        decisions = _decisions([v for v in views if not v.archived])
        for source_id, spec in SOURCES.items():
            found = _Comparison(views, broken, source_id)
            if found.reason:
                last = max((v.source[source_id]["last_sync"] or "" for v in views), default="") or None
                sources.append({"id": source_id, "name": spec["name"], "last_sync": last, "available": False, "reason": found.reason, **nothing})
                continue
            items = []
            for (kind, ref), (mine, theirs) in found.current.items():
                item = _item(found.union, kind, ref, mine, theirs)
                decision = decisions.get((source_id, kind, ref))
                item["decision"] = decision["choice"] if decision and decision["expected"] == json.dumps(mine) else None
                items.append(item)
            items.sort(key=_sort_key)
            push = [i for i in items if i["decision"] == "push"]
            readings = [v.source[source_id] for v in found.sources]
            sources.append({"id": source_id, "name": spec["name"], "last_sync": min(r["last_sync"] or "" for r in readings) or None,
                            "profiles": [r["profile"] for r in readings], "readers": [v.id for v in found.sources],
                            "available": True, "reason": None, "items": items, "outgoing": _outgoing(spec, push),
                            "counts": {"total": len(items), "to_decide": sum(1 for i in items if not i["decision"]),
                                       "push": len(push), "ignore": sum(1 for i in items if i["decision"] == "ignore")}})
    return {"sources": sources, "to_decide": sum(s["counts"]["to_decide"] for s in sources),
            "collections": [{"id": v.id, "name": v.name, "archived": v.archived} for v in views],
            "unavailable": [item["name"] for item in broken],
            # Un téléphone ne connaît que les collections reçues du serveur.
            "partial": config.PHONE and any(v.linked for v in views)}


def _write_local(connection, view, kind, ref, value):
    """Applique dans une collection la valeur d'une source. La saisie locale est supprimée quand elle
    redevient identique à la copie MangaCollec (couche de base), sinon réécrite."""
    now, base = timeutil.now_iso(), view.source["base"]
    series_id = profile_view.series_of(view.__dict__, kind, ref)
    if series_id in view.removed and (value or (kind == "edition" and value is not None)):
        # Série retirée de la collection : reprendre la source la réintègre.
        connection.execute("DELETE FROM dismissed WHERE kind=? AND ref_id=?", (catalog_module.COLLECTION_REMOVED, series_id))
    same_as_base = base.get(kind, {}).get(ref) == value if kind == "edition" else bool(base.get(kind, {}).get(ref)) == bool(value)
    table, column = {"volume": ("local_possessions", "volume_id"), "edition": ("local_follows", "edition_id"),
                     "box": ("local_box_possessions", "box_id")}[kind]
    if same_as_base:
        connection.execute(f"DELETE FROM {table} WHERE {column}=?", (ref,))  # noqa: S608 - noms internes
        return
    if kind == "edition":
        stored = {True: 1, False: 0, None: -1}[value]
        connection.execute("INSERT OR REPLACE INTO local_follows VALUES(?,?,?)", (ref, stored, now))
    else:
        connection.execute(f"INSERT OR REPLACE INTO {table}({column}, owned, updated_at) VALUES(?,?,?)",  # noqa: S608
                           (ref, int(bool(value)), now))


TABLES = {"volume": "volumes", "edition": "editions", "box": "boxes"}


def _room(view, union, kind, ref):
    """Comment ranger cet élément dans une collection qui a déjà la série : (identifiant là-bas, fiches à copier), ou None."""
    own = getattr(view, TABLES[kind])
    if ref in own or ref in view.back:
        return (ref if ref in own else view.back[ref]), ()
    row, series_id, edition_id = union.place(kind, ref)
    here = edition_id if edition_id in view.editions else view.back.get(edition_id)
    if kind == "edition":
        return (ref, [("edition", ref)]) if series_id in view.series else None
    if here and not local(here):
        return ref, [(kind, ref)]
    if here and kind == "volume":  # édition saisie à la main : le tome y entre sous un identifiant local, rapproché par son numéro ou son ISBN
        twin = any(v["edition_id"] == here and v["number"] == row.get("number") for v in view.volumes.values())
        return None if twin or row.get("number") is None else (library.new_id(), [(kind, ref, here)])
    if not here and series_id in view.series:
        return ref, [("edition", edition_id), (kind, ref)]
    return None


def _targets(found, kind, ref, mine, theirs):
    """([(collection, identifiant là-bas, valeur, fiches à copier)], une collection archivée en a empêché une partie)."""
    union = found.union
    holders = union.holders.get((kind, ref), [])
    wrong = [(v, own) for v, own, value in holders if value != theirs]
    if mine is None or (kind != "edition" and theirs):  # à ajouter, là où vit la série
        living = union.living(union.place(kind, ref)[1])
        homes = [v for v in living if not v.archived]
        if living and not homes:
            return [], True
        if not homes:
            return [(found.host(kind, ref), ref, theirs, ())], False
        edition = union.place(kind, ref)[2]
        keeps = lambda v: any(h is v for h, _, _ in union.holders.get(("edition", edition), ())) or any(  # noqa: E731
            v.volumes[own]["edition_id"] in (edition, v.back.get(edition)) for own in v.state["volume"] if own in v.volumes)
        for view in sorted(homes, key=lambda v: (not keeps(v), v not in found.sources)):
            room = _room(view, union, kind, ref)
            if room:
                return [(view, room[0], theirs, room[1])], False
        return [], False
    return [(v, own, theirs, ()) for v, own in wrong if not v.archived], any(v.archived for v, _ in wrong)


def _copy(connections, union, view, own, copies):
    """Fiche de catalogue connue d'une autre collection, recopiée telle quelle (ou sous un identifiant local)."""
    for kind, ref, *edition in copies:
        donor = next(v for v in union.order if ref in getattr(v, TABLES[kind]))
        row = dict(connections[donor.id].execute(f"SELECT * FROM {TABLES[kind]} WHERE id=?", (ref,)).fetchone())  # noqa: S608
        if edition:
            row.update(id=own, edition_id=edition[0])
        if row.get("publisher_id"):
            publisher = connections[donor.id].execute("SELECT * FROM publishers WHERE id=?", (row["publisher_id"],)).fetchone()
            if publisher:
                _insert(connections[view.id], "publishers", dict(publisher))
        _insert(connections[view.id], TABLES[kind], row)


def _insert(connection, table, row):
    connection.execute(f"INSERT OR IGNORE INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", tuple(row.values()))  # noqa: S608


def _keep(connections, found, key, choice=None, expected=None):
    """Une décision au plus par écart, dans la collection reliée."""
    for view in found.writable:
        connections[view.id].execute("DELETE FROM source_decisions WHERE source=? AND kind=? AND ref_id=?", key)
    if choice:
        connections[found.host(*key[1:]).id].execute("INSERT INTO source_decisions(source, kind, ref_id, choice, expected, decided_at) VALUES(?,?,?,?,?,?)",
                                                     (*key, choice, expected, timeutil.now_iso()))


def decide(source_id, choice, refs, collection_id=None):
    """Applique un choix à une liste de (kind, ref_id). Ignore les éléments qui ne diffèrent plus. `archived` : ce qu'une
    collection archivée garde tel quel ; `unplaced` : ce qui n'a pas pu être rangé sans doute possible."""
    if source_id not in SOURCES:
        raise ValueError("Source inconnue.")
    if choice not in CHOICES:
        raise ValueError("Choix inconnu.")
    done = {"applied": 0, "skipped": 0, "not_pushable": 0, "archived": 0, "unplaced": 0}
    with db.LOCK:  # rien n'écrit entre la comparaison et les choix
        views, broken = _load(collection_id or db.COLLECTION.get())
        found = _Comparison(views, broken, source_id)
        if found.reason:
            raise ValueError(found.reason)
        plan = []
        for kind, ref in dict.fromkeys(refs):
            if (kind, ref) not in found.current:
                done["skipped"] += 1
                continue
            mine, theirs = found.current[kind, ref]
            targets = ()
            if choice == "push" and not _pushable(found.union, kind, ref):
                done["not_pushable"] += 1
                continue
            if choice == "source":
                targets, kept = _targets(found, kind, ref, mine, theirs)
                done["archived"] += kept
                if not targets:
                    done["unplaced"] += not kept
                    continue
            done["applied"] += 1
            plan.append(((source_id, kind, ref), mine, targets))
        touched = {view.id for _, _, targets in plan for view, *_ in targets}
        if len(touched) > 1:  # plusieurs collections à la fois : un retour en arrière à la main serait pénible
            for view in touched:
                with db.use(view):
                    backup.snapshot("avant-ecarts", keep=3)
        with ExitStack() as stack:
            connections = {}
            for view in found.writable:
                stack.enter_context(db.use(view.id))
                connections[view.id] = stack.enter_context(db.session())
            for (_, kind, ref), mine, targets in plan:
                for view, own, value, copies in targets:
                    _copy(connections, found.union, view, own, copies)
                    _write_local(connections[view.id], view, kind, own, value)
                _keep(connections, found, (source_id, kind, ref), *((choice, json.dumps(mine)) if choice in ("push", "ignore") else ()))
    return done


def reconcile(connection=None):
    """Après une synchronisation : ferme les décisions dont l'écart a disparu (report fait sur la
    source, ou même changement des deux côtés) et celles devenues caduques. Retourne le nombre
    de reports constatés sur la source. `connection` : celle de la collection synchronisée, déjà ouverte."""
    with db.LOCK:
        views, broken = _load(db.COLLECTION.get())
        writable = [v for v in views if not v.archived]
        decisions = _decisions(writable)
        if not decisions or broken:  # union incomplète : les décisions restent en attente
            return 0
        resolved = 0
        for source_id in SOURCES:
            found = _Comparison(views, broken, source_id)
            if found.reason:
                continue  # source illisible ou inactive : idem
            for key, decision in decisions.items():
                if key[0] != source_id:
                    continue
                gone = key[1:] not in found.current
                stale = not gone and decision["expected"] != json.dumps(found.current[key[1:]][0])
                if gone or stale:
                    for view in writable:
                        with db.use(view.id), db.session() as own:
                            own.execute("DELETE FROM source_decisions WHERE source=? AND kind=? AND ref_id=?", key)
                    resolved += int(gone and decision["choice"] == "push")
        return resolved


# ---- une source pour tout le profil ---------------------------------------------------------------
def series_here(connection):
    """Séries que cette collection a déjà, lues chez la source ou saisies ici, même pour les écarter."""
    return {r[0] for r in connection.execute(
        """SELECT e.series_id FROM editions e WHERE e.id IN (SELECT edition_id FROM follows UNION SELECT edition_id FROM local_follows
             UNION SELECT v.edition_id FROM volumes v WHERE v.id IN (SELECT volume_id FROM possessions UNION SELECT volume_id FROM local_possessions)
             UNION SELECT b.edition_id FROM boxes b WHERE b.id IN (SELECT box_id FROM box_possessions UNION SELECT box_id FROM local_box_possessions))""")}


def set_aside(before):
    """Après une lecture : une série que la source apporte ici pour la première fois, mais que la personne range déjà dans une
    autre de ses collections, n'y entre pas une seconde fois. Ses différences restent dans les écarts. → séries écartées."""
    here = db.COLLECTION.get()
    with db.LOCK:
        with db.session() as connection:
            arrived = series_here(connection) - before
        if not arrived or len(profile_view.owned(here)) < 2:
            return 0
        views, _ = _load(here)
        mine = next((v for v in views if v.id == here), None)
        if not mine:
            return 0
        union = profile_view.Union(views, [mine])
        # Une autre collection reliée elle aussi à la source, c'est un choix : chacune garde sa copie.
        others = [v for v in views if v is not mine and v.source["mangacollec"]["snapshot"] is None]
        found = [s for s in arrived if any(v in others for v in union.living(s))]
        with db.session() as connection:
            connection.executemany("INSERT OR IGNORE INTO dismissed VALUES(?,?)", [(catalog_module.COLLECTION_REMOVED, s) for s in found])
    return len(found)


def linked_elsewhere(collection_id):
    """Autres collections de la même personne déjà reliées à MangaCollec : [{id, name, user}]."""
    def read(key):
        with profile_view.plainly(key) as connection:
            return runtime.mangacollec_user() if _mangacollec_active(connection) else ""
    found, _ = shelves.gather([c for c in profile_view.owned(collection_id) if c["id"] != collection_id and not c["archived_at"]], read)
    return [{"id": item["id"], "name": item["name"], "user": user} for item, user in found if user]
