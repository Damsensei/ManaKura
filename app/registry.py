"""Comptes, collections, droits et suivis de créateurs : `DATA_DIR/comptes.db`, à côté des collections.

Une collection = un fichier SQLite (app/db.py). La base historique `mangatrack.db` reste à sa place : c'est
la collection par défaut, rattachée au propriétaire existant. Ici, seulement ce qui appartient à une
personne ou relie personnes et collections ; aucune donnée de collection."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config, db, timeutil

OWNER = "proprietaire"  # compte historique : ses identifiants restent gérés par app/auth.py
FILE = "comptes.db"

# PRAGMA user_version = nombre d'entrées appliquées. Ajouter une entrée, ne jamais en modifier une publiée.
MIGRATIONS = ["""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
-- kind : historique (identifiants de app/auth.py), compte (serveur), local (profil d'un téléphone, sans mot de passe).
CREATE TABLE users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE, hash TEXT, kind TEXT NOT NULL DEFAULT 'compte',
    role TEXT NOT NULL DEFAULT 'membre', color TEXT, created_at TEXT NOT NULL, disabled_at TEXT,
    session_version INTEGER NOT NULL DEFAULT 0, active_collection TEXT, preferences TEXT
);
CREATE TABLE collections (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, owner_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL, archived_at TEXT, position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE members (
    collection_id TEXT NOT NULL REFERENCES collections(id), user_id TEXT NOT NULL REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('contributeur','lecteur')), added_at TEXT NOT NULL,
    PRIMARY KEY (collection_id, user_id)
);
CREATE INDEX members_user ON members(user_id);
-- Suivi de créateurs (app/creators.py). creator_key : « source:identifiant » ; sources, roles, languages, kinds : JSON.
CREATE TABLE creator_follows (
    user_id TEXT NOT NULL REFERENCES users(id), creator_key TEXT NOT NULL, name TEXT NOT NULL, sources TEXT NOT NULL,
    roles TEXT, languages TEXT, kinds TEXT, created_at TEXT NOT NULL, seeded_at TEXT, checked_at TEXT,
    PRIMARY KEY (user_id, creator_key)
);
CREATE TABLE creator_works (
    creator_key TEXT NOT NULL, work_key TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, released_on TEXT,
    language TEXT, kind TEXT, source TEXT NOT NULL, url TEXT, first_seen TEXT NOT NULL,
    PRIMARY KEY (creator_key, work_key, role)
);
-- Une nouveauté = une alerte par personne, même si plusieurs créateurs suivis y ont travaillé.
CREATE TABLE creator_alerts (
    user_id TEXT NOT NULL REFERENCES users(id), work_key TEXT NOT NULL, title TEXT NOT NULL, creators TEXT NOT NULL,
    created_at TEXT NOT NULL, read_at TEXT, sent_at TEXT, PRIMARY KEY (user_id, work_key)
);
"""]

_connection = None
_opened = None


def path():
    return Path(config.DATA_DIR) / FILE


def _open():
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target, timeout=30, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(f"{FILE} vient d'une version plus récente de MangaTrack : démarrage refusé, fichier non modifié.")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            connection.executescript(f"BEGIN; {script} PRAGMA user_version={number}; COMMIT;")
        now = timeutil.now_iso()
        connection.execute("INSERT OR IGNORE INTO users(id, username, kind, role, created_at) VALUES(?,?,'historique','admin',?)",
                           (OWNER, OWNER, now))
        connection.execute("INSERT OR IGNORE INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)",
                           (db.DEFAULT, "Ma collection", OWNER, now))
        connection.commit()
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def session():
    """Même verrou que les collections : pas d'interblocage si les deux sont ouverts ensemble."""
    global _connection, _opened
    with db.LOCK:
        if _connection is None or _opened != path():
            close()
            _connection, _opened = _open(), path()
        try:
            yield _connection
            _connection.commit()
        except Exception:
            _connection.rollback()
            raise


def close():
    global _connection
    if _connection is not None:
        _connection.close()
    _connection = None


def active_collections():
    """Identifiants des collections non archivées (tâches périodiques)."""
    with session() as connection:
        return [r["id"] for r in connection.execute("SELECT id FROM collections WHERE archived_at IS NULL ORDER BY position, created_at")]
