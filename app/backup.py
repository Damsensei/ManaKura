"""Sauvegardes : base SQLite complète, données personnelles en JSON, restauration, et
sauvegarde nocturne vers un dossier monté (NAS, dossier synchronisé Drive/Nextcloud…).

Les données « personnelles » sont celles que l'addon ne peut pas reconstruire depuis
MangaCollec : liste d'achats, notes, prêts, exemplaires, mode local, réglages, prix.
"""
import contextlib
import json
import logging
import os
import sqlite3
import tempfile
from pathlib import Path

from . import db, dbcopy, ledger, migrations, registry, sales, timeutil, vault

log = logging.getLogger("mangatrack.backup")
FORMAT = "mangatrack/personal-v3"
# v1 omettait les séries créées dans l'application ; v2 le registre des dépenses et les
# listes (reconstruit à la restauration) : relus pour compatibilité, y compris sous
# l'ancien nom du projet (mangacollec-addon, avant le renommage en MangaTrack).
LEGACY = ("mangacollec-addon/personal-v1", "mangacollec-addon/personal-v2", "mangacollec-addon/personal-v3")
ACCEPTED = LEGACY + ("mangatrack/personal-v1", "mangatrack/personal-v2", FORMAT)
PERSONAL_TABLES = ["todos", "series_personal", "volume_notes", "loans", "local_follows", "local_possessions",
                   "edition_prices", "reading", "dismissed", "settings", "prices", "price_history", "series_info",
                   "outbox", "imports", "overrides", "external_ids", "local_box_possessions", "copies",
                   "connectors", "budgets", "reads", "reading_queue", "ledger", "lists", "list_items",
                   "source_decisions", "bug_reports", "sales"]
SNAPSHOTS_KEEP = 10
# Catalogue créé dans l'application (identifiants local-…) : seule source de ces lignes,
# donc indispensable à la restauration ; les lignes des sources externes ne sont pas touchées.
LOCAL_CATALOG_TABLES = ["types", "publishers", "series", "editions", "volumes", "boxes", "authors", "jobs", "tasks"]
KEEP = int(os.getenv("BACKUP_KEEP", "14"))


def sqlite_bytes(include_secrets=True):
    """Copie cohérente de la base (API de sauvegarde SQLite), même en cours d'écriture.

    include_secrets=False : compte (hachage), clé de session, webhook, clés et jetons secrets
    sont retirés, puis la copie est compactée (VACUUM) pour qu'aucune page libre ne les
    contienne encore. Restaurer ce fichier ramène à l'assistant de première installation."""
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "copy.db"
        with db.session() as connection:
            dbcopy.copy(connection, target)
        if not include_secrets:
            dbcopy.strip_secrets(target)
        return target.read_bytes()


class CopyFailed(RuntimeError):
    """Copie de sécurité impossible : l'opération qu'elle protège n'a pas commencé."""


def snapshot(reason="pre-restore", keep=SNAPSHOTS_KEEP):
    """Instantané de la base courante dans DATA_DIR/backups (retour arrière d'une restauration).

    Intégral : il reste à côté de la base elle-même, qui contient les mêmes secrets."""
    directory = db.path().parent / "backups"
    target = directory / f"{reason}-{timeutil.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
    # Nom définitif une fois la copie entière : tronquée (disque plein), elle passerait pour bonne et en chasserait une vraie.
    partial = target.with_suffix(".part")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with db.session() as connection:
            connection.commit()
            dbcopy.copy(connection, partial)
        partial.replace(target)
    except (OSError, sqlite3.Error) as error:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        log.exception("Copie de sécurité %s impossible", reason)
        raise CopyFailed("La copie de sécurité n'a pas pu être faite : rien n'a été modifié. Libérez de l'espace de stockage "
                         "sur l'appareil où tourne MangaTrack, puis recommencez.") from error
    for old in sorted(directory.glob(f"{reason}-*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def personal_json():
    with db.session() as connection:
        tables = {}
        for table in PERSONAL_TABLES:
            tables[table] = [dict(r) for r in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608 - liste fixe
        for table in LOCAL_CATALOG_TABLES:
            tables["local_" + table] = [dict(r) for r in connection.execute(
                f"SELECT * FROM {table} WHERE id LIKE 'local-%'")]  # noqa: S608 - liste fixe
        preferences = db.get_meta(connection, "preferences")
    return {"format": FORMAT, "exported_at": timeutil.now_iso(), "tables": tables,
            "preferences": json.loads(preferences) if preferences else None}


def _check_sales(tables):
    """Ventes et exemplaires du fichier : refus avant toute écriture de ce que la base ne pourrait pas garder."""
    def twice(values):
        values = [v for v in values if v is not None]
        return len(values) != len(set(values))
    rows, copies = tables.get("sales") or [], tables.get("copies") or []
    if any(not isinstance(r, dict) for r in [*rows, *copies]):
        problem = "exemplaires ou ventes illisibles"
    elif any(not isinstance(r.get(k), str) for r in rows for k in ("uid", "copy_uid", "volume_id", "created_at")) or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) for r in rows for v in (r.get("fees", 0), r.get("price") or 0)):
        problem = "une vente est incomplète"
    elif twice(r["uid"] for r in rows) or twice((r["request_id"], r["copy_uid"]) if r.get("request_id") else None for r in rows):
        problem = "la même vente y figure deux fois"
    elif twice(None if r.get("cancelled_at") else r["copy_uid"] for r in rows):
        problem = "un exemplaire y est vendu deux fois"
    elif twice(r.get("uid") for r in copies):
        problem = "le même exemplaire y figure deux fois"
    else:
        return
    raise ValueError(f"Sauvegarde incohérente : {problem}. Rien n'a été modifié.")


def restore_personal(data, snapshot_first=True):
    """Remplace les données personnelles par celles du fichier (le catalogue n'est pas touché).

    Un instantané de la base courante est écrit avant toute écriture (DATA_DIR/backups/
    pre-restore-*.db). Sauvegarde sans registre (v1, v2) : le registre est reconstruit depuis
    les achats, exemplaires et coffrets restaurés (mêmes règles que la migration v6)."""
    if not isinstance(data, dict) or data.get("format") not in ACCEPTED:
        raise ValueError("Fichier non reconnu (format attendu : sauvegarde personnelle MangaTrack).")
    restored = {}
    tables_data = data.get("tables")
    if not isinstance(tables_data, dict):
        raise ValueError("Fichier incomplet : aucune table.")
    _check_sales(tables_data)
    if snapshot_first:
        restored["_snapshot"] = snapshot().name
    with db.session() as connection:
        for table in LOCAL_CATALOG_TABLES:
            rows = tables_data.get("local_" + table)
            if rows is None:
                continue
            columns = {r["name"] for r in connection.execute(f"PRAGMA table_info({table})")}  # noqa: S608
            connection.execute(f"DELETE FROM {table} WHERE id LIKE 'local-%'")  # noqa: S608
            for row in rows:
                if not str(row.get("id", "")).startswith("local-"):
                    continue  # jamais de ligne de source externe depuis une sauvegarde personnelle
                keys = [k for k in row if k in columns]
                connection.execute(f"INSERT OR REPLACE INTO {table}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",  # noqa: S608
                                   [row[k] for k in keys])
            restored["local_" + table] = len(rows)
        for table in PERSONAL_TABLES:
            rows = tables_data.get(table)
            if rows is None:
                continue
            columns = {r["name"] for r in connection.execute(f"PRAGMA table_info({table})")}  # noqa: S608
            connection.execute(f"DELETE FROM {table}")  # noqa: S608
            for row in rows:
                keys = [k for k in row if k in columns]  # colonnes inconnues ignorées (versions futures)
                if keys:
                    connection.execute(f"INSERT OR REPLACE INTO {table}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",  # noqa: S608
                                       [row[k] for k in keys])
            restored[table] = len(rows)
        if tables_data.get("copies") is not None:
            if tables_data.get("sales") is None:  # sauvegarde d'avant la v22 : ventes notées sur les exemplaires
                connection.execute("DELETE FROM sales")
        if tables_data.get("copies") is not None or tables_data.get("sales") is not None:
            # Les ventes font foi : un exemplaire du fichier qui les contredit est réaccordé, son registre aussi.
            for row in connection.execute("SELECT DISTINCT copy_uid FROM sales").fetchall():
                sales.settle(connection, row[0])
            migrations.adopt_sales(connection)
        if tables_data.get("ledger") is None:
            ledger.rebuild(connection)
            restored["ledger"] = "reconstruit"
        if isinstance(data.get("preferences"), dict):
            db.set_meta(connection, "preferences", json.dumps(data["preferences"], ensure_ascii=False))
    from . import rejoin  # import local : rejoin copie la base avec ce module
    rejoin.run()  # fichier d'avant la réunion d'un tome ajouté à la main avec celui de la source
    return restored


def run_scheduled():
    """Sauvegarde nocturne si BACKUP_DIR est monté ; conserve les KEEP dernières.

    Une fois par nuit, depuis la collection par défaut : l'archive complète (app/vault.py) contient toutes les autres.
    Sans secrets (décision D3, 26/12/2026) : le dossier est souvent un NAS ou un cloud. Phrase secrète définie
    (vault.night_lock) : l'archive chiffrée seule, qui contient les deux autres ; un échec est signalé, jamais remplacé
    par une copie en clair."""
    directory = os.getenv("BACKUP_DIR")
    for folder in filter(None, (directory, db.path().parent / "backups")):
        try:
            dbcopy.purge_pre_migration(folder, db.COLLECTION.get(), unfinished=migrations.unfinished(db.path()))
        except OSError:
            log.warning("Purge des sauvegardes d'avant migration impossible dans %s", folder, exc_info=True)
    if not directory or db.COLLECTION.get() != db.DEFAULT:
        return None
    if not Path(directory).is_dir():
        _night_failed("Le dossier de sauvegarde est introuvable (disque ou partage non monté ?).")
        return None
    stamp = timeutil.now().strftime("%Y%m%d-%H%M")
    target = Path(directory)
    try:
        lock = vault.night_lock()
        if not lock:
            _readable_copies(target, stamp)
        missing = vault.nightly(directory, KEEP, lock)
    except Exception as error:  # tout échec doit se voir dans Paramètres › Sauvegardes, pas seulement dans le journal
        log.exception("Sauvegarde vers %s impossible", directory)
        known = isinstance(error, (OSError, vault.VaultError))
        _night_failed(str(error) if isinstance(error, vault.VaultError) else "Erreur inattendue. Détail dans le journal du serveur." if not known else "Écriture impossible dans le dossier de sauvegarde (espace, droits, partage). Détail dans le journal du serveur.")
        if not known:
            raise
        return None
    vault.night_failed(None)
    registry.set_meta("nightly_missing", json.dumps(missing, ensure_ascii=False))
    if not missing:  # « dernière sauvegarde » = dernière complète
        with db.session() as connection:
            db.set_meta(connection, "last_backup", timeutil.now_iso())
    return stamp


def _night_failed(message):
    with contextlib.suppress(*registry.DAMAGED):  # registre illisible : le journal reste seul
        vault.night_failed(message)


def _readable_copies(target, stamp):
    """Formats historiques de la collection principale, en clair."""
    try:
        (target / f"mangatrack-{stamp}.db").write_bytes(sqlite_bytes(include_secrets=False))
        (target / f"mangatrack-{stamp}.json").write_text(json.dumps(personal_json(), ensure_ascii=False), encoding="utf-8")
    except registry.DAMAGED:  # collection par défaut abîmée : les autres sont tout de même sauvegardées
        log.exception("Collection principale illisible : ses fichiers .db et .json ne sont pas faits")
    else:
        for pattern in ("mangatrack-*.db", "mangatrack-*.json"):
            for old in sorted(target.glob(pattern))[:-KEEP]:
                old.unlink(missing_ok=True)
