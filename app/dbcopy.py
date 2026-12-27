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
# Date, collection, rang dans la même seconde. Sans collection : nom d'avant les collections multiples.
_PRE_MIGRATION = re.compile(r"pre-migration-v(?P<version>\d+)-(?P<stamp>\d{8}-\d{6})(?:-(?P<collection>principale|[0-9a-f]{16})(?:-(?P<rank>\d+))?)?\.db")


def pre_migration_target(directory, version, stamp, collection):
    """Chemin libre pour une copie d'avant migration : elle ne remplace jamais la précédente."""
    base = f"pre-migration-v{version}-{stamp}-{collection}"
    target, rank = Path(directory) / f"{base}.db", 1
    while target.exists():
        rank += 1
        target = Path(directory) / f"{base}-{rank}.db"
    return target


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


def pre_migration_copies(directory, collection="principale"):
    """[(date, rang, nom, schéma, chemin)] des copies de cette collection, de la plus ancienne à la plus récente."""
    found = []
    for path in Path(directory).glob("pre-migration-*.db"):
        match = _PRE_MIGRATION.fullmatch(path.name)
        if match and (match["collection"] or "principale") == collection:
            found.append((match["stamp"], int(match["rank"] or 1), path.name, int(match["version"]), path))
    return sorted(found)


def purge_pre_migration(directory, collection="principale", keep=PRE_MIGRATION_KEEP, unfinished=False):
    """Garde les `keep` copies d'avant migration les plus récentes de cette collection, sans toucher à celles des autres
    (dossier commun). Un ancien nom, sans collection, compte pour la collection par défaut. Tri par date du nom, pas
    par nom : « v9 » suivrait « v10 ». Les fichiers renommés à la main ne sont jamais touchés.

    `unfinished` (migration pas encore aboutie) : la première copie de chaque schéma reste aussi. Une migration interrompue
    après une étape laisse un schéma intermédiaire, que l'ancienne version refuse : seule la copie d'origine y ramène."""
    copies = pre_migration_copies(directory, collection)
    first = {}
    for *_, version, path in copies:
        first.setdefault(version, path)
    kept = set(first.values()) if unfinished else set()
    for *_, old in copies[:-keep]:
        if old not in kept:
            old.unlink(missing_ok=True)
