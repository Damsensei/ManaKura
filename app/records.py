"""Fiches échangées entre un téléphone et un serveur ManaKura (app/link.py, app/devices.py).

Chaque ligne synchronisée devient une fiche : une clé identique sur les deux appareils et un contenu.
Les numéros automatiques (`id`) sont propres à chaque base et ne circulent jamais : une ligne sans
clé naturelle est désignée par son `uid` (migration v21), un lien vers une autre ligne par la clé de
celle-ci. Les deux côtés comparent des empreintes ; seules les fiches différentes sont transmises.

Ne circulent pas : compte, sessions, clés, jetons, préférences d'affichage, journaux, rapports."""
import contextlib
import hashlib
import json
import math
import sqlite3
from dataclasses import dataclass

from . import config, db, ledger, mangacollec, migrations, sales

LOCAL = "local-"
# Dates techniques : transmises, mais une différence sur elles seules n'est pas une modification.
SOFT = ("created_at", "updated_at", "added_at", "seen_at", "sale")


@dataclass(frozen=True)
class Table:
    """`conflict` : même fiche modifiée des deux côtés — « ask » (l'utilisateur choisit), « server »,
    ou « latest » (colonne `stamp` la plus récente). « mirror » : le serveur décide, rien n'est envoyé.
    Pour le catalogue, seules les fiches créées dans l'application (local-…) sont à arbitrer."""
    key: tuple = ()          # vide : colonne uid
    conflict: str = "ask"
    stamp: str = ""
    columns: tuple = ()      # vide : toutes
    where: str = ""


# Ordre d'écriture : une fiche vient après celles auxquelles elle renvoie.
TABLES = {
    **{name: Table(("id",)) for name in ("types", "kinds", "publishers", "jobs", "authors", "series", "editions",
                                         "volumes", "boxes", "tasks")},
    "follows": Table(("edition_id",), "server"),
    "possessions": Table(("volume_id",), "server"),
    "box_possessions": Table(("box_id",), "server"),
    "external_ids": Table(("entity", "entity_id", "source"), "server"),
    "overrides": Table(("entity", "entity_id", "field")),
    "local_follows": Table(("edition_id",)),
    "local_possessions": Table(("volume_id",)),
    "local_box_possessions": Table(("box_id",)),
    "series_personal": Table(("series_id",)),
    "volume_notes": Table(("volume_id",)),
    "edition_prices": Table(("edition_id",)),
    "reads": Table(("volume_id",)),
    "reading": Table(("edition_id",), "server"),
    "reading_queue": Table(("edition_id",), "server"),
    "dismissed": Table(("kind", "ref_id"), "server"),
    "source_decisions": Table(("source", "kind", "ref_id"), "server"),
    "new_editions": Table(("edition_id",), "server"),
    "outbox": Table((), "server"),
    "budgets": Table(),
    "loans": Table(),
    "copies": Table(),
    # Une vente valable par exemplaire : sa clé est l'exemplaire, deux appareils ne peuvent pas en garder deux.
    # Une vente annulée est de l'historique, désignée par son uid.
    "sales": Table(),
    "todos": Table(),
    "lists": Table(),
    "list_items": Table(("list", "ref_kind", "ref_id"), "server"),
    # Recette d'une vente dont l'exemplaire n'existe plus : chaque appareil la déduit de la vente (ledger.sync_sale).
    "ledger": Table((), "server", where="source <> 'vente'"),
    "settings": Table(("key",)),
    "prices": Table(("volume_id", "shop", "condition"), "latest", "fetched_at"),
    "price_history": Table(("volume_id", "shop", "condition", "fetched_at"), "server"),
    "series_info": Table(("series_id",), "latest", "anilist_at"),
    "official_prices": Table(("isbn",), "latest", "fetched_at"),
    "book_info": Table(("isbn",), "latest", "fetched_at"),
    # Sources activées sur le serveur : reprises par le téléphone. Services qui demandent une clé : chacun les siens.
    "connectors": Table(("id",), "mirror", columns=("id", "enabled"),
                        where="id NOT IN ('discord','smtp','ebay','github') AND enabled IS NOT NULL"),
    "meta": Table(("key",), "server",
                  where="key IN ('mangacollec_disabled','user','last_collection_sync','gift_title')"),
}
CATALOG = ("types", "kinds", "publishers", "jobs", "authors", "series", "editions", "volumes", "boxes", "tasks")
UID_TABLES = migrations.UID_TABLES
# Même chose saisie séparément avant le premier échange : reconnue pour ne pas créer de doublon.
TWINS = {"lists": ("kind", "name"), "budgets": ("period", "scope", "scope_id", "label"),
         "loans": ("volume_id", "borrower", "lent_at")}
PARENTS = {"todo": "todos", "copie": "copies"}  # lignes du registre rattachées à une autre fiche


class Stale(Exception):
    """Une fiche a changé depuis la comparaison : refaire l'échange."""


def policy(table, key):
    if table in CATALOG:
        return "ask" if key.startswith(LOCAL) else "server"
    return TABLES[table].conflict


def columns(connection, table):
    spec = TABLES[table]
    return spec.columns or tuple(r["name"] for r in connection.execute(f"PRAGMA table_info({table})"))  # noqa: S608 - noms internes


def fingerprint(content):
    kept = {k: v for k, v in content.items() if k not in SOFT}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _todo_key(row):
    return f"{row['kind']}|{row['ref_id']}" if row["ref_id"] else row["uid"]


def _parents(connection):
    """{table: {id: clé}} des lignes désignées par d'autres."""
    return {"todos": {r["id"]: _todo_key(r) for r in connection.execute("SELECT id, uid, kind, ref_id FROM todos")},
            **{t: {r["id"]: r["uid"] for r in connection.execute(f"SELECT id, uid FROM {t}")} for t in ("copies", "lists")}}  # noqa: S608


def _ledger_key(row, parents):
    """(clé, clé de la ligne d'origine). La dépense d'un article supprimé est conservée : elle n'a plus
    d'origine, son uid la désigne."""
    if row["source"] in PARENTS:
        number = str(row["source_id"])
        origin = parents[PARENTS[row["source"]]].get(int(number)) if number.isdigit() else None
        if origin is None:
            return f"uid|{row['uid']}", None
        return f"{row['source']}|{origin}|{row['kind']}", origin
    return f"{row['source']}|{row['source_id']}|{row['kind']}", row["source_id"]


def rows(connection, table, parents=None):
    """(clé, numéro de ligne, contenu) de chaque fiche d'une table."""
    spec, names = TABLES[table], columns(connection, table)
    if parents is None and table in ("ledger", "list_items"):
        parents = _parents(connection)
    query = f"SELECT rowid AS _row, {', '.join(names)} FROM {table}" + (f" WHERE {spec.where}" if spec.where else "")  # noqa: S608
    for row in connection.execute(query).fetchall():
        content = {name: row[name] for name in names}
        if table in UID_TABLES:
            content.pop("id")
        if table == "todos":
            key = _todo_key(row)
        elif table == "ledger":
            key, content["source_id"] = _ledger_key(row, parents)
        elif table == "list_items":
            content["list"] = parents["lists"].get(content.pop("list_id"))
            if content["list"] is None:
                continue
            key = "|".join(str(content[c]) for c in spec.key)
        elif table == "sales":
            content.pop("request_id")  # ne sert qu'à l'appareil qui a reçu la demande
            content["sale"] = row["uid"]
            key = row["uid"] if row["cancelled_at"] else f"copie|{row['copy_uid']}"
        elif spec.key:
            key = "|".join(str(content[c]) for c in spec.key)
        else:
            key = row["uid"]
        if table == "meta" and key == "user":  # profil enregistré en entier par les versions précédentes
            content["value"] = json.dumps(mangacollec.public_profile(json.loads(content["value"] or "null")), ensure_ascii=False)
        if table == "copies":  # déduits de la vente (app/sales.py)
            content.pop("sold_price")
            content.pop("sold_at")
        content.pop("uid", None)
        yield key, row["_row"], content


_cache = db.PerCollection(version=None, index=None)


def build(connection):
    parents = _parents(connection)
    return {t: {k: fingerprint(c) for k, _, c in rows(connection, t, parents)} for t in TABLES}


def index():
    """{table: {clé: empreinte}} ; gardé tant que la base n'a pas changé.

    Lu par une connexion à part (WAL), hors du verrou commun : sur un téléphone, une grande collection
    demande quelques secondes, pendant lesquelles l'interface doit répondre. Une écriture survenue
    entre-temps est sans danger : `apply` revérifie chaque fiche."""
    with db.session() as connection:
        # Écritures de l'application, puis celles d'un autre programme (intervention directe sur la base).
        version = (db.data_version(connection), connection.execute("PRAGMA data_version").fetchone()[0])
    if _cache["version"] != version:
        with contextlib.closing(sqlite3.connect(db.path(), timeout=30)) as reader:
            reader.row_factory = sqlite3.Row
            _cache.update(version=version, index=build(reader))
    return _cache["index"]


def digest(keys):
    return hashlib.sha256("\n".join(f"{k}\t{h}" for k, h in sorted(keys.items())).encode()).hexdigest()


def read(connection, wanted):
    """{table: {clé: contenu}} pour les clés demandées (absentes si la fiche n'existe pas)."""
    result = {}
    for table, keys in wanted.items():
        if table not in TABLES:
            raise ValueError(f"Table inconnue : {table}")
        keys = set(keys)
        if keys:
            result[table] = {k: c for k, _, c in rows(connection, table) if k in keys}
    return result


def _check(connection, table, key, content):
    allowed = set(columns(connection, table)) - {"id" if table in UID_TABLES else "", "uid"}
    if table == "list_items":
        allowed = allowed - {"list_id"} | {"list"}
    if table == "sales":
        allowed = allowed - {"request_id"} | {"sale"}
    if not isinstance(content, dict) or set(content) - allowed:
        raise ValueError(f"Fiche illisible ({table}).")
    if any(isinstance(v, (dict, list)) for v in content.values()):
        raise ValueError(f"Fiche illisible ({table}).")
    number = content.get("number") if table == "volumes" else None
    if number is not None and (isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number)):
        raise ValueError("Numéro de tome illisible.")  # SQLite garderait le texte tel quel, jusque dans les pages
    spec = TABLES[table]
    if spec.key and "|".join(str(content.get(c)) for c in spec.key) != key:
        raise ValueError(f"Fiche mal désignée ({table}).")
    if table == "sales" and key != (content.get("sale") if content.get("cancelled_at") else f"copie|{content.get('copy_uid')}"):
        raise ValueError("Fiche mal désignée (sales).")
    if table == "meta" and f"'{key}'" not in spec.where or table == "connectors" and f"'{key}'" in spec.where:
        raise ValueError("Fiche non synchronisée.")


def apply(connection, changes, expected):
    """Écrit les fiches (contenu, ou None pour supprimer), dans la transaction en cours.

    `expected` = empreinte attendue de chaque fiche avant écriture (None : absente) ; à la moindre
    différence, `Stale` et rien n'est écrit. → fiches laissées de côté car leur fiche d'origine manque ici."""
    unknown = set(changes) - set(TABLES)
    if unknown:
        raise ValueError(f"Table inconnue : {sorted(unknown)[0]}")
    parents = _parents(connection)
    current = {t: {k: (n, c) for k, n, c in rows(connection, t, parents)} for t in changes if changes[t]}
    for table, items in changes.items():
        for key, content in items.items():
            if content is not None:
                _check(connection, table, key, content)
            found = current[table].get(key)
            if (fingerprint(found[1]) if found else None) != expected.get(table, {}).get(key):
                raise Stale(table)
    touched = {"todos": set(), "copies": set(), "sales": set(), "volume_notes": set(), "local_box_possessions": set()}
    for table in reversed(TABLES):
        gone = [k for k, content in changes.get(table, {}).items() if content is None and k in current[table]]
        connection.executemany(f"DELETE FROM {table} WHERE rowid=?", [(current[table][k][0],) for k in gone])  # noqa: S608
        if table in ("volume_notes", "local_box_possessions"):
            touched[table].update(gone)
        elif table == "sales":
            touched[table].update(current[table][k][1]["copy_uid"] for k in gone)
        elif table == "copies":  # comme purchases.delete_copy ; une vente encore valable garde sa recette
            for key in gone:
                ledger.sync_copy(connection, current[table][key][0])
            touched["sales"].update(gone)
    skipped = []
    for table in TABLES:
        items = {k: c for k, c in changes.get(table, {}).items() if c is not None}
        if not items:
            continue
        if table in ("ledger", "list_items"):
            numbers = {t: {k: i for i, k in found.items()} for t, found in _parents(connection).items()}
        for key, content in items.items():
            values, found = dict(content), current[table].get(key)
            if table == "list_items":
                values["list_id"] = numbers["lists"].get(values.pop("list"))
                missing = values["list_id"] is None
            elif table == "ledger" and values["source"] in PARENTS:
                origin = values["source_id"]
                values["source_id"] = numbers[PARENTS[values["source"]]].get(origin) if origin else f"supprime-{key[4:]}"
                missing = values["source_id"] is None
                values["source_id"] = str(values["source_id"])
            else:
                missing = False
            if missing:
                skipped.append([table, key])
                continue
            if table == "sales":
                values["uid"] = values.pop("sale", None) or key
                touched[table].add(values["copy_uid"])
                # Vente modifiée ici, annulée là-bas : l'uid part avec l'annulation, celle d'ici en reçoit un autre.
                connection.execute("UPDATE sales SET uid=lower(hex(randomblob(16))) WHERE uid=? AND rowid IS NOT ?",
                                   (values["uid"], found[0] if found else None))
            if found:
                connection.execute(f"UPDATE {table} SET {', '.join(f'{c}=?' for c in values)} WHERE rowid=?",  # noqa: S608 - colonnes vérifiées
                                   [*values.values(), found[0]])
            else:
                if table in UID_TABLES:
                    # Clé = uid, sauf article lié à un tome et ligne de registre rattachée (uid propre à chaque base).
                    own = key[4:] if table == "ledger" and key.startswith("uid|") else key
                    if table != "ledger" and not (table == "todos" and content.get("ref_id")) or own != key:
                        values["uid"] = own
                verb = "INSERT OR REPLACE" if table == "connectors" else "INSERT"
                connection.execute(f"{verb} INTO {table}({', '.join(values)}) VALUES({','.join('?' * len(values))})",  # noqa: S608
                                   list(values.values()))
            if table in touched and table != "sales":
                touched[table].add(key)
    _recompute(connection, touched)
    return skipped


def _recompute(connection, touched):
    """Registre des dépenses : lignes déduites des fiches reçues, comme après une saisie ici."""
    numbers = {t: {k: i for i, k in found.items()} for t, found in _parents(connection).items()}
    for key in touched["volume_notes"]:
        ledger.sync_volume_note(connection, key)
    for key in touched["local_box_possessions"]:
        ledger.sync_box(connection, key)
    for key in touched["copies"] | touched["sales"]:
        sales.settle(connection, key)
    for key in touched["todos"]:
        if key in numbers["todos"]:
            ledger.sync_todo(connection, numbers["todos"][key])


def adopt_twins(connection, remote):
    """Premier échange : une liste, un budget ou un prêt identiques des deux côtés prennent l'uid du serveur.
    `remote` = {table: {clé: contenu}} des fiches du serveur."""
    for table, signature in TWINS.items():
        theirs = {}
        for key, content in remote.get(table, {}).items():
            theirs.setdefault(tuple(content.get(c) for c in signature), key)
        mine = {k: (n, c) for k, n, c in rows(connection, table)}
        for key, (number, content) in mine.items():
            twin = theirs.pop(tuple(content.get(c) for c in signature), None)
            if twin and twin not in mine:
                connection.execute(f"UPDATE {table} SET uid=? WHERE rowid=?", (twin, number))  # noqa: S608


def merge_progress(mine, theirs):
    """Deux appareils peuvent éveiller des esprits différents hors connexion."""
    left, right = (json.loads(row["value"]) for row in (mine, theirs))
    awards = dict(left["awards"])
    ranks = dict(left["ranks"])
    for key, day in right["awards"].items():
        awards[key] = min(day, awards.get(key, day))
    for edition, rank in right["ranks"].items():
        ranks[edition] = max(rank, ranks.get(edition, rank), key="EDCBAS".index)
    return {**mine, "value": json.dumps({"awards": awards, "ranks": ranks}, sort_keys=True)}


def merge(base, mine, theirs):
    """Fusion champ par champ. → (contenu, champs modifiés différemment des deux côtés).
    Un champ vide d'un seul côté, sans état commun connu, est complété par l'autre."""
    merged, clashes = {}, []
    for field in dict.fromkeys((*theirs, *mine)):
        a, b = mine.get(field), theirs.get(field)
        before = (base or {}).get(field)
        if a == b or field in SOFT:
            merged[field] = a if a == b else max(filter(None, (a, b)), key=str, default=None)
        elif base is not None and a == before or base is None and a is None:
            merged[field] = b
        elif base is not None and b == before or base is None and b is None:
            merged[field] = a
        else:
            merged[field] = b
            clashes.append(field)
    return merged, clashes


# ---- présentation d'un écart -----------------------------------------------------------------
NAMES = {"todos": "Liste d'achats", "loans": "Prêt", "copies": "Exemplaire", "sales": "Vente", "budgets": "Budget", "lists": "Liste",
         "settings": "Réglage", "series_personal": "Avis sur la série", "volume_notes": "Fiche du tome",
         "local_possessions": "Possession", "local_box_possessions": "Coffret possédé", "local_follows": "Suivi",
         "reads": "Lecture", "edition_prices": "Prix de l'édition", "overrides": "Correction", "series": "Série",
         "editions": "Édition", "volumes": "Tome", "boxes": "Coffret"}


def _title(connection, kind, key):
    if kind == "series":
        row = connection.execute("SELECT title FROM series WHERE id=?", (key,)).fetchone()
    elif kind in ("edition", "box"):
        source = "editions" if kind == "edition" else "boxes"
        row = connection.execute(
            f"SELECT s.title || COALESCE(' — ' || NULLIF(x.title, ''), '') FROM {source} x "  # noqa: S608 - noms fixes
            + ("" if kind == "edition" else "JOIN editions e ON e.id=x.edition_id ")
            + f"JOIN series s ON s.id={'x' if kind == 'edition' else 'e'}.series_id WHERE x.id=?", (key,)).fetchone()
    else:
        row = connection.execute("""SELECT s.title || ' — tome ' || COALESCE(v.number, '?') FROM volumes v
            JOIN editions e ON e.id=v.edition_id JOIN series s ON s.id=e.series_id WHERE v.id=?""", (key,)).fetchone()
    return row[0] if row else None


def describe(connection, table, key, content):
    """« Fiche du tome · Naruto — tome 3 »."""
    content = content or {}
    if (table, key) == ("settings", "character_name"):  # app/characters.py
        return "Nom du personnage"
    if (table, key) == ("settings", "character_feminine"):
        return "Style du portrait"
    if table == "settings" and key in ("character_progress", "character_path"):
        return "Records du personnage" if key == "character_progress" else "Voie consacrée"
    kinds = {"series_id": "series", "edition_id": "edition", "volume_id": "volume", "box_id": "box"}
    subject = content.get("label") or content.get("name")
    if not subject and table == "overrides":
        subject = _title(connection, content.get("entity"), content.get("entity_id"))
    if not subject and table in ("series", "editions", "volumes", "boxes"):
        subject = _title(connection, {"series": "series", "editions": "edition", "volumes": "volume", "boxes": "box"}[table], key)
    if not subject and table not in ("editions", "volumes"):
        for column, kind in kinds.items():
            if content.get(column):
                subject = _title(connection, kind, content[column])
                break
    return f"{NAMES.get(table, 'Fiche')} · {subject or content.get('title') or key}"
