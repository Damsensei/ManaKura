"""Copies de la base SQLite : copie cohérente, retrait des secrets, purge des copies d'avant
migration. Utilisé par `migrations` (avant migration) et `backup` (nuit, téléchargement)."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

PRE_MIGRATION_KEEP = 5
# Posé dans toute copie sans secrets ; lu au démarrage par auth.ensure_session_secret : la base vient
# d'être restaurée, toutes les sessions antérieures sont alors invalidées.
RESTORED_MARK = "copied_without_secrets"
_PRE_MIGRATION = re.compile(r"pre-migration-v\d+-(\d{8}-\d{6})\.db")


def copy(connection, target):
    """Copie cohérente (API de sauvegarde SQLite), même en cours d'écriture."""
    with closing(sqlite3.connect(target)) as destination:
        connection.backup(destination)


def strip_secrets(path):
    """Retire le compte et les secrets d'une copie, puis la compacte (VACUUM) pour qu'aucune page
    libre ne les contienne encore."""
    from . import runtime  # import tardif : runtime dépend de db, qui dépend de migrations
    with closing(sqlite3.connect(path)) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "meta" in tables:
            connection.execute(f"DELETE FROM meta WHERE key IN ({','.join('?' * len(runtime.SECRET_KEYS))})", runtime.SECRET_KEYS)  # noqa: S608
            connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, '1')", (RESTORED_MARK,))
        if "devices" in tables:
            connection.execute("DELETE FROM devices")
        if "account" in tables:
            connection.execute("DELETE FROM account")
        connection.commit()
        connection.execute("VACUUM")


def purge_pre_migration(directory, keep=PRE_MIGRATION_KEEP):
    """Garde les `keep` copies d'avant migration les plus récentes. Tri par date du nom, pas par
    nom : « v9 » suivrait « v10 ». Les fichiers renommés à la main ne sont jamais touchés."""
    dated = []
    for path in Path(directory).glob("pre-migration-*.db"):
        match = _PRE_MIGRATION.fullmatch(path.name)
        if match:
            dated.append((match.group(1), path.name, path))
    for _, _, old in sorted(dated)[:-keep]:
        old.unlink(missing_ok=True)
