"""Suppression définitive d'une collection archivée : son dossier, ses partages et tout accès qui passait par elle ;
ou d'un compte (profil sur un téléphone), avec toutes ses collections d'un coup.

Ordre : dossier mis à l'écart (un renommage, refusé par Windows tant qu'un fichier est ouvert), puis registre (une
transaction, le point de non-retour), puis effacement. Coupé avant la transaction, le démarrage remet le dossier en place ;
coupé après, il finit d'effacer. La collection est donc entière ou absente, jamais entre les deux.

Il reste dans le registre une trace sans donnée de collection : la date, et les empreintes des téléphones associés, pour
leur répondre « supprimée » plutôt que « inconnu », et pour qu'une ancienne sauvegarde ne rende pas les partages (app/registry.py)."""
import json
import logging
import re
import shutil
import sqlite3
import time
from pathlib import Path

from . import auth, config, db, devices, link, matches, registry, timeutil, vault

log = logging.getLogger("manakura.erase")
ASIDE = re.compile(r"efface-([0-9a-f]{16})-[0-9a-f]{16}")
_OWNED = """SELECT COUNT(*) FROM (SELECT volume_id FROM possessions UNION SELECT volume_id FROM local_possessions WHERE owned=1)
            WHERE volume_id NOT IN (SELECT volume_id FROM local_possessions WHERE owned=0)"""
_COUNTS = {"volumes": _OWNED, "copies": "SELECT COUNT(*) FROM copies WHERE status<>'vendu'", "read": "SELECT COUNT(*) FROM reads",
           "purchases": "SELECT COUNT(*) FROM ledger WHERE kind='achat'", "sales": "SELECT COUNT(*) FROM sales WHERE cancelled_at IS NULL",
           "loans": "SELECT COUNT(*) FROM loans WHERE returned_at IS NULL"}


class Refused(ValueError):
    """Message affiché tel quel ; rien n'a été supprimé."""


def _root():
    return Path(config.DATA_DIR) / "collections"


def _folder(collection_id):
    """Dossier à effacer, contrôlé : jamais la collection par défaut, jamais un lien, jamais hors de DATA_DIR/collections."""
    if collection_id == db.DEFAULT:
        raise Refused("La collection principale ne se supprime pas : elle porte aussi le compte et les réglages du serveur.")
    folder = db.path(collection_id).parent  # ValueError si l'identifiant n'a pas la forme attendue
    if folder.resolve() != _root().resolve() / collection_id:
        raise Refused("Le dossier de cette collection n'est pas à sa place : suppression refusée.")
    return folder


def _check(found):
    if found["id"] == db.DEFAULT:
        _folder(found["id"])
    if not found["archived_at"]:
        raise Refused("Archivez d'abord cette collection.")


def _contents(collection_id):
    """Quantités, téléphones et serveur associés. Fichier illisible : quantités inconnues, la suppression reste possible."""
    try:
        with db.use(collection_id), db.session() as connection:
            counts = {name: connection.execute(sql).fetchone()[0] for name, sql in _COUNTS.items()}
            phones = [dict(r) for r in connection.execute("SELECT name, token_hash FROM devices ORDER BY created_at")]
            server = link.current() if config.PHONE else None
    except registry.DAMAGED as error:
        registry.mark_damaged(collection_id, error)
        return None, [], None
    return counts, phones, server


def preview(found):
    """Ce qui sera perdu, montré avant de confirmer."""
    _check(found)
    counts, phones, server = _contents(found["id"])
    with registry.session() as connection:
        members = [dict(r) for r in connection.execute(
            "SELECT u.*, m.role AS share FROM members m JOIN users u ON u.id=m.user_id WHERE m.collection_id=? ORDER BY u.username", (found["id"],))]
    return {"name": found["name"], "counts": counts, "members": [{"username": auth.public_user(m)["username"], "role": m["share"]} for m in members],
            "devices": [p["name"] for p in phones], "server": server and server["origin"]}


def _set_aside(folder):
    """Un antivirus ou un envoi d'image tient parfois un fichier un instant : quelques essais, puis refus."""
    aside = folder.with_name(f"efface-{folder.name}-{time.time_ns():016x}")
    for left in range(5, -1, -1):
        try:
            folder.rename(aside)
            return aside
        except FileNotFoundError:  # fichier déjà perdu : il reste à retirer la collection du registre
            return None
        except OSError as error:
            if not left:
                raise Refused("Un fichier de cette collection est encore utilisé : réessayez dans un instant. Rien n'a été supprimé.") from error
            time.sleep(0.2)


def erase(found, name):
    """Supprime la collection `found` (ligne du registre, propriétaire déjà vérifié). `name` : le nom retapé."""
    with vault._alone():  # ni tâche de fond, ni sauvegarde ; une requête en cours s'arrêtera (db.Replaced)
        server = _erase(found, name)
        recover()
    if server:  # le serveur garde sa collection ; il oublie seulement ce téléphone, s'il répond
        db.spawn(link.farewell, "dissociation", collections=False, server=server)


def _forget(connection, collection_id, phones):
    """Retire la collection du registre, dans la transaction ouverte."""
    connection.execute("DELETE FROM members WHERE collection_id=?", (collection_id,))
    connection.execute("UPDATE users SET active_collection=NULL WHERE active_collection=?", (collection_id,))
    connection.execute("DELETE FROM collections WHERE id=?", (collection_id,))
    connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)", (registry.ERASED + collection_id, json.dumps(
        {"at": timeutil.now_iso(), "devices": [p["token_hash"] for p in phones]})))


def _close_accesses(collection_id):
    """Après la transaction : ce qui tenait encore à cette collection en mémoire, et ses points de retour."""
    db.erased(collection_id)
    registry.damaged.discard(collection_id)
    devices.forget_code(collection_id)
    for point in vault.returns():  # point de retour de cette seule collection : il n'a plus où revenir
        if point["scope"] == "collection" and point["target"] == collection_id:
            vault._erase(vault.home() / point["name"])


def _erase(found, name):
    collection_id = found["id"]
    with db.LOCK:
        current = registry.collection(collection_id)
        if not current or current["owner_id"] != found["owner_id"]:
            raise LookupError("Collection introuvable.")
        _check(current)
        if " ".join(name.split()) != " ".join(current["name"].split()):
            raise Refused("Le nom saisi n'est pas celui de la collection.")
        folder = _folder(collection_id)
        _, phones, server = _contents(collection_id)
        db.close(collection_id)
        aside = _set_aside(folder)
        try:
            with registry.session() as connection:
                if not connection.execute("SELECT 1 FROM collections WHERE owner_id=? AND id<>? AND archived_at IS NULL",
                                          (current["owner_id"], collection_id)).fetchone():
                    raise Refused("C'est votre seule collection : créez-en une autre d'abord.")
                _forget(connection, collection_id, phones)
        except BaseException:
            if aside:
                aside.rename(folder)
            raise
        _close_accesses(collection_id)
    log.info("Collection %s supprimée", collection_id)
    return server


# ---- compte ou profil ------------------------------------------------------------------------------
def _account(user_id, me):
    """Compte à supprimer, contrôlé, et ses collections. Jamais le premier compte, ni celui qui demande."""
    row = registry.user(user_id)
    if not row:
        raise LookupError("Profil inconnu." if config.PHONE else "Compte inconnu.")
    if user_id == registry.OWNER:
        raise Refused("Le premier profil ne se supprime pas : il porte la collection principale." if config.PHONE
                      else "Le compte principal ne se supprime pas : il porte la collection principale et les réglages du serveur.")
    if user_id == me:
        raise Refused("Ouvrez d'abord un autre profil." if config.PHONE else "Vous ne pouvez pas supprimer votre propre compte.")
    if not config.PHONE and not row["disabled_at"]:
        raise Refused("Désactivez d'abord ce compte.")
    with registry.session() as connection:
        owned = [dict(r) for r in connection.execute("SELECT * FROM collections WHERE owner_id=? ORDER BY created_at, id", (user_id,))]
    return row, owned


def preview_account(user_id, me):
    """Ce qui sera perdu. Des quantités seulement : l'administrateur ne voit pas les collections des autres."""
    row, owned = _account(user_id, me)
    contents = [_contents(c["id"]) for c in owned]
    known = [counts for counts, _, _ in contents if counts]
    with registry.session() as connection:
        members = connection.execute("""SELECT COUNT(DISTINCT m.user_id) FROM members m JOIN collections c ON c.id=m.collection_id
                                        WHERE c.owner_id=?""", (user_id,)).fetchone()[0]
    return {"name": row["username"], "collections": len(owned), "counts": {k: sum(c[k] for c in known) for k in _COUNTS},
            "unreadable": len(owned) - len(known), "members": members, "devices": sum(len(phones) for _, phones, _ in contents)}


def erase_account(user_id, name, me):
    """Supprime le compte et toutes ses collections, ou rien : une seule transaction pour l'ensemble."""
    with vault._alone():
        phones = registry.account_devices(user_id)
        servers = _erase_account(user_id, name, me)
        registry.unbind_devices(phones)
        registry.invite(user_id)
        recover()
    for server in servers:
        db.spawn(link.farewell, "dissociation", collections=False, server=server)


def _erase_account(user_id, name, me):
    with db.LOCK:
        row, owned = _account(user_id, me)
        if " ".join(name.split()) != " ".join(row["username"].split()):
            raise Refused(f"Le nom saisi n'est pas celui du {'profil' if config.PHONE else 'compte'}.")
        folders = {c["id"]: _folder(c["id"]) for c in owned}
        contents = {c["id"]: _contents(c["id"]) for c in owned}
        aside = []
        try:
            for collection_id, folder in folders.items():
                db.close(collection_id)
                moved = _set_aside(folder)
                if moved:
                    aside.append((moved, folder))
            with registry.session() as connection:
                for collection_id in folders:
                    _forget(connection, collection_id, contents[collection_id][1])
                for table in ("members", "creator_follows", "creator_alerts"):
                    connection.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))  # noqa: S608 - noms fixes
                matches.forget(connection, user_id)
                connection.execute("DELETE FROM users WHERE id=?", (user_id,))
        except BaseException:
            for moved, folder in aside:
                moved.rename(folder)
            raise
        for collection_id in folders:
            _close_accesses(collection_id)
    log.info("Compte %s supprimé avec %d collection(s)", user_id, len(owned))
    return [server for _, _, server in contents.values() if server]


def _sweep():
    """Efface les dossiers mis à l'écart d'une collection retirée du registre ; remet en place ceux d'une suppression coupée."""
    root = _root()
    with db.LOCK:
        with registry.session() as connection:
            known = {r[0] for r in connection.execute("SELECT id FROM collections")}
        gone, erased = [], registry.erased()
        for folder in sorted(root.glob("efface-*"), reverse=True):
            match = ASIDE.fullmatch(folder.name)
            if not match:
                continue
            if match[1] in known and not (root / match[1]).exists():
                log.warning("Suppression interrompue de la collection %s : dossier remis en place", match[1])
                folder.rename(root / match[1])
            elif match[1] in erased:
                gone.append(folder)
            else:  # suppression jamais inscrite au registre : ces données sont peut-être les seules
                log.error("Dossier %s conservé : la suppression de cette collection n'a pas eu lieu", folder.name)
        # Dossier recréé vide par un envoi en cours pendant la suppression.
        gone += [folder for i in erased if i not in known and (folder := db.path(i).parent).exists()]
    for folder in gone:
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            log.warning("Dossier %s encore utilisé : effacé au prochain démarrage", folder.name)


def recover():
    """Au démarrage, après vault.recover et avant toute ouverture d'une collection ; et après chaque suppression."""
    if registry.path().exists() and _root().is_dir():
        try:
            _sweep()
        except (OSError, sqlite3.Error):  # ne doit pas empêcher de démarrer : nouvel essai la prochaine fois
            log.exception("Nettoyage des collections supprimées impossible")
