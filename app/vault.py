"""Sauvegarde complète et restauration : toutes les collections, le registre et les couvertures dans une archive.

Archive = zip : `manifeste.json` (format, version, schéma, collections, quantités, empreintes), `comptes.db`,
puis `collections/<id>/base.db` et `collections/<id>/covers/…`. Aucun mot de passe, session, jeton ni clé.
Elle est relue et vérifiée avant d'être livrée, et chiffrée au besoin (app/sealed.py).

Restaurer : dépôt → contrôle et mise à niveau dans une zone temporaire → aperçu → bascule par renommages, l'état
d'avant restant dans un point de retour. Un journal permet de défaire une bascule interrompue (`recover`).
Docs : docs/SAUVEGARDES.md."""
import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import zipfile
import zlib
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import config, covers, db, dbcopy, legacy, migrations, registry, runtime, sealed, timeutil

log = logging.getLogger("manakura.vault")
FORMAT, VERSION = "manakura/coffre", 1
FORMATS = (FORMAT, legacy.VAULT_FORMAT)
MANIFEST = "manifeste.json"
MEMBER = re.compile(r"(?:comptes\.db|collections/(principale|[0-9a-f]{16})/(?:base\.db|covers/([0-9a-f]{32}\.(?:png|jpg|webp))))")
TOKEN = re.compile(r"[0-9a-f]{32}")
RETURN = re.compile(r"retour-\d{8}-\d{6}-[0-9a-f]{6}")
MAX_UPLOAD = 2 * 1024 ** 3
MAX_EXPANDED = 4 * 1024 ** 3
MAX_FILES = 100_000
MAX_MANIFEST = 32 * 1024 ** 2
MARGIN = 20 * 1024 ** 2       # place laissée au reste de l'application
KEEP_RETURNS = 2
DEPOSIT_HOURS = 2
INCLUDED = ["Toutes les collections : catalogue, possession, lecture, prêts, exemplaires, ventes, achats et budget",
            "Couvertures ajoutées", "Réglages, listes et préférences", "Noms des comptes ou profils, droits, suivis de créateurs"]
EXCLUDED = ["Mots de passe et sessions", "Clés et jetons des services connectés, adresses secrètes",
            "Association entre un téléphone et un serveur", "Thème et affichage choisis sur chaque appareil"]
_busy = threading.Lock()


class VaultError(ValueError):
    """Message affiché tel quel ; les données en place n'ont pas changé."""


class Busy(VaultError):
    pass


# ---- outils -----------------------------------------------------------------------------------------
def home():
    return Path(config.DATA_DIR) / "coffre"


@contextlib.contextmanager
def _exclusive():
    if not _busy.acquire(blocking=False):
        raise Busy("Une sauvegarde ou une restauration est déjà en cours.")
    try:
        yield
    except OSError as error:
        if error.errno in (errno.ENOSPC, errno.EDQUOT):
            raise VaultError("Espace de stockage insuffisant : rien n'a été modifié.") from error
        raise
    finally:
        _busy.release()


def _need(size):
    free = shutil.disk_usage(Path(config.DATA_DIR)).free
    if free < size + MARGIN:
        raise VaultError(f"Espace insuffisant : {_mb(size + MARGIN)} nécessaires, {_mb(free)} libres. Rien n'a été modifié.")


def _mb(size):
    return f"{max(1, round(size / 1e6))} Mo"


def _digest(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _collections():
    """[{id, name, archived}] : tout ce que contient l'instance."""
    with registry.session() as connection:
        return [{"id": r["id"], "name": r["name"], "archived": bool(r["archived_at"])}
                for r in connection.execute("SELECT id, name, archived_at FROM collections ORDER BY position, created_at")]


def _counts(connection):
    def one(sql):
        return connection.execute(sql).fetchone()[0]
    return {"volumes": one("""SELECT COUNT(*) FROM (SELECT volume_id FROM possessions UNION SELECT volume_id FROM local_possessions WHERE owned=1
                              EXCEPT SELECT volume_id FROM local_possessions WHERE owned=0)"""),
            "copies": one("SELECT COUNT(*) FROM copies WHERE COALESCE(status, 'possede') != 'vendu'"),
            "read": one("SELECT COUNT(DISTINCT volume_id) FROM reads"),
            "purchases": one("SELECT COUNT(*) FROM ledger")}


def _check(path):
    """La base s'ouvre et ses pages sont saines."""
    try:
        with closing(sqlite3.connect(path)) as connection:
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise VaultError("Une base de cette sauvegarde est abîmée.")
    except sqlite3.DatabaseError as error:
        raise VaultError("Une base de cette sauvegarde est abîmée.") from error


# ---- sauvegarder -------------------------------------------------------------------------------------
def _strip_registry(path):
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("UPDATE users SET hash=NULL, session_version=0")
        connection.execute("DELETE FROM meta")
        connection.commit()
        connection.execute("VACUUM")


def _write(target, files, manifest):
    """Écrit l'archive puis la relit entièrement : un support défaillant se voit maintenant, pas le jour de la restauration."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
        for name, path in files.items():
            archive.write(path, name, zipfile.ZIP_DEFLATED if name.endswith(".db") else zipfile.ZIP_STORED)
    with zipfile.ZipFile(target) as archive:
        for name, wanted in manifest["files"].items():
            with archive.open(name) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != wanted["sha256"]:
                    raise VaultError("La sauvegarde relue ne correspond pas à l'original : recommencez.")


def create(phrase=None, collection=None, lock=None):
    """Archive vérifiée, dans son propre dossier de coffre/envoi/ : une autre sauvegarde peut partir pendant qu'on la copie.
    L'appelant l'efface (`clear`). `collection` : cette seule collection. `lock` : chiffrée sans la phrase (`night_lock`). → {path, name, size, sha256, manifest}."""
    if phrase:
        sealed.check_phrase(phrase)
    with _exclusive():
        for old in (home() / "envoi").glob("*"):  # restes d'un arrêt ou d'un téléchargement coupé
            if time.time() - old.stat().st_mtime > DEPOSIT_HOURS * 3600:
                shutil.rmtree(old, ignore_errors=True)
        out = home() / "envoi" / secrets.token_hex(8)
        work = out / "copie"
        work.mkdir(parents=True)
        try:
            return _create(out, work, phrase, collection, lock)
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)


def clear(path):
    """Efface cette archive de travail (`path` rendu par `create`), une fois copiée ailleurs."""
    folder = Path(path).parent
    if folder.parent == home() / "envoi":
        shutil.rmtree(folder, ignore_errors=True)


def _create(out, work, phrase, collection, lock):
    chosen = [c for c in _collections() if collection in (None, c["id"])]
    if not chosen:
        raise VaultError("Collection inconnue.")
    size = 0
    for item in chosen:
        with db.use(item["id"]):
            size += db.path().stat().st_size if db.path().exists() else 0
            size += sum(p.stat().st_size for p in covers.directory().glob("*") if p.is_file())
    _need(size * 3)
    files, missing = {}, []

    def skip(item, error):  # une base abîmée ne prive pas les autres de sauvegarde ; elle est nommée partout
        if collection:
            raise VaultError(f"La collection « {item['name']} » est illisible : sauvegarde impossible.") from error
        log.error("Collection %s illisible : absente de cette sauvegarde", item["id"])
        missing.append({"id": item["id"], "name": item["name"]})
        files.pop(f"collections/{item['id']}/base.db", None)

    with db.LOCK:  # un seul instant pour toutes les bases : elles se répondent (suivis, collections)
        if collection is None:
            with registry.session() as connection:
                dbcopy.copy(connection, work / "comptes.db")
            files["comptes.db"] = work / "comptes.db"
        for item in chosen:
            copied = work / f"{item['id']}.db"
            try:
                with db.use(item["id"]), db.session() as connection:
                    dbcopy.copy(connection, copied)
                files[f"collections/{item['id']}/base.db"] = copied
            except registry.DAMAGED as error:
                skip(item, error)
    if "comptes.db" in files:
        _strip_registry(files["comptes.db"])
        _check(files["comptes.db"])
    for item in [c for c in chosen if f"collections/{c['id']}/base.db" in files]:
        copied = files[f"collections/{item['id']}/base.db"]
        try:  # une page abîmée peut ne se voir qu'ici
            _check(copied)
            dbcopy.strip_secrets(copied)
            with closing(sqlite3.connect(copied)) as connection:
                item.update(_counts(connection), schema=migrations.LATEST)
        except (VaultError, *registry.DAMAGED) as error:
            skip(item, error)
            continue
        with db.use(item["id"]):
            kept = [p for p in sorted(covers.directory().glob("*")) if covers.NAME.match(p.name)]
        files.update({f"collections/{item['id']}/covers/{p.name}": p for p in kept})
        item["covers"] = len(kept)
    chosen = [c for c in chosen if f"collections/{c['id']}/base.db" in files]
    if not chosen:
        raise VaultError("Aucune collection n'est lisible : sauvegarde impossible.")
    # Un autre nom de contenu et de fichier : une archive partielle ne passe jamais pour complète.
    scope = "collection" if collection else "partiel" if missing else "complet"
    manifest = {"format": FORMAT, "version": VERSION, "created_at": timeutil.now_iso(), "app_version": config.APP_VERSION,
                "schema": migrations.LATEST, "scope": scope, "origin": "telephone" if config.PHONE else "serveur",
                "collections": chosen, **({"missing": missing} if missing else {}), "files": {n: {"size": p.stat().st_size, "sha256": _digest(p)} for n, p in files.items()}}
    name = f"manakura-{scope}-{timeutil.now().strftime('%Y%m%d-%H%M%S')}.zip"
    target = out / name
    _write(target, files, manifest)
    if phrase or lock:
        clear, target = target, out / f"{name}.chiffre"
        try:
            key = sealed.seal_for(clear, target, lock) if lock else sealed.seal(clear, target, phrase)
            sealed.unseal(target, work / "relu", phrase, key)
        except ValueError as error:  # mémoire insuffisante, relecture refusée
            raise VaultError(str(error)) from error
        if _digest(work / "relu") != _digest(clear):
            raise VaultError("La sauvegarde chiffrée relue ne correspond pas à l'original : recommencez.")
        clear.unlink()
    return {"path": str(target), "name": target.name, "size": target.stat().st_size, "sha256": _digest(target),
            "encrypted": bool(phrase or lock), "missing": [c["name"] for c in missing], "manifest": {k: v for k, v in manifest.items() if k != "files"}}


def nightly(directory, keep, lock=None):
    """Archive de tout le serveur dans le dossier de sauvegarde monté, à côté des formats historiques (app/backup.py).
    → noms des collections illisibles, donc absentes. Chaque sorte d'archive ne remplace que les siennes : une suite de
    nuits partielles n'efface pas la dernière complète. `lock` (`night_lock`) : archive chiffrée, ou échec."""
    for old in legacy.glob(directory, ".manakura-*.part"):  # copie coupée par un arrêt brutal, peut-être en clair
        if time.time() - old.stat().st_mtime > DEPOSIT_HOURS * 3600:
            old.unlink(missing_ok=True)
    made = create(lock=lock)
    try:
        partial = Path(directory) / f".{made['name']}.part"
        try:
            shutil.copyfile(made["path"], partial)
            if _digest(partial) != made["sha256"]:
                raise OSError("copie différente de l'original")
            partial.replace(Path(directory) / made["name"])
        finally:
            partial.unlink(missing_ok=True)
    finally:
        clear(made["path"])
    def same(pattern):
        return sorted(legacy.glob(directory, pattern), key=lambda p: p.name.split("-", 1)[1])  # par date, quel que soit le nom
    scope = made["manifest"]["scope"]
    for old in sorted([*same(f"manakura-{scope}-*.zip"), *same(f"manakura-{scope}-*.zip.chiffre")], key=lambda p: p.name.split("-", 1)[1])[:-keep]:
        old.unlink(missing_ok=True)
    if lock and scope == "complet" and keep > 0:
        # Plus aucun .db ni .json n'est écrit : chaque nuit chiffrée prend la place d'une ancienne, sinon ils resteraient toujours.
        room = max(0, keep - len(same("manakura-complet-*.zip.chiffre")))
        for pattern in ("manakura-*.db", "manakura-*.json"):
            found = same(pattern)
            for old in found[:max(0, len(found) - room)]:
                old.unlink(missing_ok=True)
    return made["missing"]


# ---- chiffrer la sauvegarde de nuit --------------------------------------------------------------------
# Écrits par ManaKura dans le dossier de sauvegarde, et lisibles par qui y accède.
_READABLE = re.compile(r"\.?(?:manakura|" + legacy.NAMES[0] + r")-[\w-]+\.(?:db|json|zip)(?:\.part)?|pre-migration-[\w-]+\.(?:db|part)")


def night_lock():
    """Serrure de la sauvegarde de nuit (app/sealed.py), None tant qu'aucune phrase n'est définie. Abîmée : une erreur,
    jamais None, qui ferait repartir la nuit en clair."""
    kept = registry.get_meta("nightly_lock")
    if not kept:
        return None
    try:
        lock = json.loads(kept)
        sealed.check_lock(lock)
    except ValueError as error:
        raise VaultError("La clé de chiffrement gardée par le serveur est abîmée : définissez de nouveau la phrase secrète.") from error
    return lock


def set_night_phrase(phrase):
    """La phrase n'est pas gardée : seulement de quoi chiffrer. Les archives déjà faites gardent l'ancienne."""
    if config.PHONE:
        raise LookupError("La sauvegarde de nuit n'existe que sur un serveur.")
    with _exclusive():
        try:
            night_lock()
        except VaultError:
            registry.set_meta("nightly_error", "")  # c'était la cause, elle disparaît
        registry.set_meta("nightly_lock", json.dumps({**sealed.make_lock(phrase), "since": timeutil.now_iso()}))
    log.info("Phrase secrète de la sauvegarde de nuit définie")


def night_failed(message):
    registry.set_meta("nightly_error", json.dumps({"at": timeutil.now_iso(), "message": message}, ensure_ascii=False) if message else "")


def _in_backups(pattern):
    directory = os.getenv("BACKUP_DIR")
    return legacy.glob(directory, pattern) if directory and Path(directory).is_dir() else []


def _last_night():
    """Archive chiffrée la plus récente, complète ou partielle."""
    return max(_in_backups("manakura-*.zip.chiffre"), key=lambda p: p.name.split("-", 2)[2], default=None)


def check_night_phrase(phrase):
    """Ouvre et authentifie toute la dernière archive, sans rien écrire. → {name}"""
    if config.PHONE:
        raise LookupError("La sauvegarde de nuit n'existe que sur un serveur.")
    with _exclusive():
        last = _last_night()
        if not last:
            raise VaultError("Aucune archive chiffrée pour le moment : la première sera faite la nuit prochaine.")
        try:
            sealed.unseal(last, os.devnull, phrase)
        except sealed.WrongPhrase as error:
            lock = night_lock()
            before = lock and not sealed.made_with(last, lock)
            raise VaultError(f"Cette phrase n'ouvre pas {last.name}." + (" Cette archive date d'avant votre dernier changement de phrase : essayez l'ancienne." if before else "")) from error
        except (sealed.Damaged, sealed.NoMemory) as error:
            raise VaultError(f"{last.name} : {error}") from error
        except OSError as error:
            raise VaultError(f"{last.name} n'a pas pu être lue dans le dossier de sauvegarde.") from error
    return {"name": last.name}


def _night():
    """Pour l'administrateur : phrase, dernière erreur, dernière archive chiffrée, fichiers restés lisibles."""
    lock, broken = None, False
    try:
        lock = night_lock()
    except VaultError:
        broken = True
    found = {"since": lock["since"] if lock else None, "broken": broken, "last": None, "readable": 0, "readable_migrations": 0,
             "error": json.loads(registry.get_meta("nightly_error") or "null")}
    try:
        last = _last_night()
        if last:
            made = datetime.strptime("-".join(last.name.split(".")[0].split("-")[2:4]), "%Y%m%d-%H%M%S").replace(tzinfo=timeutil.now().tzinfo)
            found["last"] = {"name": last.name, "at": made.isoformat(), "current": bool(lock) and sealed.made_with(last, lock)}
        names = [p.name for p in _in_backups("*") if _READABLE.fullmatch(p.name)]
        found["readable_migrations"] = sum(n.startswith("pre-") for n in names)
        found["readable"] = len(names) - found["readable_migrations"]
    except (OSError, ValueError):  # dossier démonté, fichier renommé à la main
        log.warning("Dossier de sauvegarde impossible à examiner", exc_info=True)
    return found


# ---- déposer et contrôler ------------------------------------------------------------------------------
def _deposit(token):
    if not TOKEN.fullmatch(token or ""):
        raise LookupError("Fichier à choisir de nouveau.")
    folder = home() / "depots" / token
    try:
        return folder, json.loads((folder / "depot.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LookupError("Fichier à choisir de nouveau.") from None


def _save(folder, state):
    (folder / "depot.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def new_deposit(user):
    """Dossier d'un fichier à restaurer. Un seul par personne ; les oubliés sont effacés."""
    root = home() / "depots"
    root.mkdir(parents=True, exist_ok=True)
    for folder in root.iterdir():
        try:
            state = json.loads((folder / "depot.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if state.get("user") == user or time.time() - state.get("at", 0) > DEPOSIT_HOURS * 3600:
            shutil.rmtree(folder, ignore_errors=True)
    token = secrets.token_hex(16)
    (root / token).mkdir()
    _save(root / token, {"user": user, "collection": db.COLLECTION.get(), "at": time.time()})
    return token, root / token / "recu"


def belongs(token, user):
    """Un dépôt ne sert qu'à la personne et dans la collection où il a été fait : changer de collection entre l'aperçu
    et la confirmation ne redirige pas la restauration."""
    state = _deposit(token)[1]
    return state.get("user") == user and state.get("collection") == db.COLLECTION.get()


def discard(token):
    folder, _ = _deposit(token)
    shutil.rmtree(folder, ignore_errors=True)


def inspect(token, phrase=None):
    """Contrôle complet du fichier déposé, dans son dossier. → aperçu, ou {encrypted: True} s'il manque la phrase."""
    folder, state = _deposit(token)
    received = folder / "recu"
    with _exclusive():
        zone, clear = folder / "zone", folder / "clair"
        shutil.rmtree(zone, ignore_errors=True)
        try:
            source = received
            if sealed.is_sealed(received):
                if not phrase:
                    return {"id": token, "encrypted": True}
                _need(received.stat().st_size)
                try:
                    sealed.unseal(received, clear, phrase)
                except (sealed.WrongPhrase, sealed.Damaged, sealed.NoMemory) as error:
                    raise VaultError(str(error)) from error
                source = clear
            zone.mkdir()
            manifest = _unpack(source, zone)
            for item in manifest["collections"]:
                base = zone / "collections" / item["id"] / "base.db"
                item["schema"] = _upgrade(base)
                with closing(sqlite3.connect(base)) as connection:
                    item.update(_counts(connection))
            if (zone / "comptes.db").exists():
                _check_registry(zone / "comptes.db", manifest["collections"], manifest["missing"])
        except BaseException:
            shutil.rmtree(zone, ignore_errors=True)
            raise
        finally:
            clear.unlink(missing_ok=True)
        state["preview"] = {k: v for k, v in manifest.items() if k != "files"}
        _save(folder, state)
    return {"id": token, "encrypted": False, **state["preview"]}


def _unpack(source, zone):
    """Extrait seulement ce que le manifeste annonce, sous des noms connus, dans les tailles annoncées."""
    with open(source, "rb") as file:
        if file.read(16) == b"SQLite format 3\0":
            return _legacy(source, zone)
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            names = [i.filename for i in infos]
            if MANIFEST not in names:
                raise VaultError("Ce fichier n'est pas une sauvegarde complète de ManaKura.")
            # Une sauvegarde n'emploie que ces deux méthodes ; les autres décompresseurs n'ont pas à lire un fichier inconnu.
            if any(i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in infos) or len(names) != len(set(names)) or len(names) > MAX_FILES or archive.getinfo(MANIFEST).file_size > MAX_MANIFEST:
                raise VaultError("Sauvegarde refusée : contenu anormal.")
            manifest = _manifest(json.loads(archive.read(MANIFEST)))
            files = manifest["files"]
            if set(names) - {MANIFEST} != set(files):
                raise VaultError("Sauvegarde refusée : son contenu ne correspond pas à son manifeste.")
            total = sum(f["size"] for f in files.values())
            if total > MAX_EXPANDED or any(archive.getinfo(n).file_size != f["size"] for n, f in files.items()):
                raise VaultError("Sauvegarde refusée : tailles anormales.")
            _need(total * 2)
            for name, wanted in files.items():
                target = zone / name
                target.parent.mkdir(parents=True, exist_ok=True)
                digest, left = hashlib.sha256(), wanted["size"]
                with archive.open(name) as member, open(target, "wb") as out:
                    while chunk := member.read(min(1 << 20, left + 1)):
                        left -= len(chunk)
                        if left < 0:  # plus de données qu'annoncé : bombe de décompression
                            raise VaultError("Sauvegarde refusée : tailles anormales.")
                        digest.update(chunk)
                        out.write(chunk)
                if left or digest.hexdigest() != wanted["sha256"]:
                    raise VaultError("Sauvegarde incomplète ou modifiée : une empreinte ne correspond pas.")
                if name.endswith(".db"):
                    _check(target)
                elif target.suffix[1:] != covers.sniff(target.read_bytes()[:16]):
                    raise VaultError("Sauvegarde refusée : une couverture n'est pas une image.")
            return manifest
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, UnicodeDecodeError, json.JSONDecodeError, RuntimeError, zlib.error) as error:
        raise VaultError("Fichier illisible ou tronqué.") from error


def _manifest(data):
    """Forme attendue, sinon refus : tout vient d'un fichier non fiable."""
    if not isinstance(data, dict) or data.get("format") not in FORMATS:
        raise VaultError("Ce fichier n'est pas une sauvegarde complète de ManaKura.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION or not isinstance(data.get("schema"), int) or data["schema"] > migrations.LATEST:
        raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez ManaKura à jour, puis réessayez.")
    try:
        files = {str(n): {"size": int(f["size"]), "sha256": str(f["sha256"])} for n, f in data["files"].items()}
        listed = [{"id": str(c["id"]), "name": str(c["name"])[:80], "archived": bool(c.get("archived")), "covers": int(c.get("covers", 0))}
                  for c in data["collections"]]
        missing = [{"id": str(c["id"]), "name": str(c["name"])[:80]} for c in data.get("missing", [])]
        scope = {"complet": "complet", "partiel": "partiel", "collection": "collection"}[data["scope"]]
        result = {"format": FORMAT, "version": data["version"], "schema": data["schema"], "scope": scope, "created_at": str(data["created_at"])[:40],
                  "app_version": str(data["app_version"])[:20], "origin": str(data.get("origin", ""))[:20], "collections": listed, "missing": missing, "files": files}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        raise VaultError("Sauvegarde refusée : manifeste incomplet.") from error
    if any(not MEMBER.fullmatch(n) or f["size"] < 0 for n, f in files.items()):
        raise VaultError("Sauvegarde refusée : nom de fichier interdit.")
    bases = {m.group(1) for n in files if (m := MEMBER.fullmatch(n)) and n.endswith("/base.db")}
    owners = {m.group(1) for n in files if (m := MEMBER.fullmatch(n)) and m.group(1)}
    ids = [c["id"] for c in listed]
    if not ids or len(ids) != len(set(ids)) or bases != set(ids) or owners != bases or ("comptes.db" in files) != (scope != "collection") \
            or bool(missing) != (scope == "partiel") or len({*ids, *(c["id"] for c in missing)}) != len(ids) + len(missing):
        raise VaultError("Sauvegarde refusée : manifeste incohérent.")
    return result


def _legacy(source, zone):
    """« Base complète (.db) » d'une version précédente : une seule collection, sans couvertures."""
    size = os.path.getsize(source)
    _need(size * 2)
    target = zone / "collections" / db.DEFAULT / "base.db"
    target.parent.mkdir(parents=True)
    shutil.copyfile(source, target)
    _check(target)
    with closing(sqlite3.connect(target)) as connection:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"meta", "volumes", "possessions"} <= tables:
            raise VaultError("Cette base n'est pas celle de ManaKura.")
        schema = migrations.current_version(connection)
    return {"format": "base", "version": 0, "schema": schema, "scope": "collection", "created_at": None, "app_version": None, "origin": "",
            "collections": [{"id": db.DEFAULT, "name": "Base complète (.db)", "archived": False, "covers": 0}], "missing": [], "files": {}}


def _code(connection):
    """Ce qui s'exécute dans une base : déclencheurs, vues, tables virtuelles."""
    return {(r[0], r[1], " ".join((r[2] or "").split())) for r in connection.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger','view') OR sql LIKE 'CREATE VIRTUAL%'")}


def _upgrade(path):
    """Amène une base extraite au schéma courant, sans secret, avant tout remplacement. → schéma d'origine."""
    with closing(sqlite3.connect(":memory:")) as model:  # et non la collection affichée : c'est peut-être elle, abîmée, qu'on restaure
        model.row_factory = sqlite3.Row
        model.executescript(db.SCHEMA)
        migrations.apply(model)
        expected = _code(model)
    try:
        with closing(sqlite3.connect(path)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA trusted_schema=OFF")
            version = migrations.current_version(connection)
            if version > migrations.LATEST:
                raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez ManaKura à jour, puis réessayez.")
            if _code(connection) - expected:
                raise VaultError("Sauvegarde refusée : une base contient du code inconnu.")
            connection.executescript(db.SCHEMA)
            migrations.apply(connection)
            connection.execute("DELETE FROM sync_base")       # l'association au serveur n'est pas restaurée
            connection.execute("DELETE FROM sync_conflicts")
            connection.commit()
    except sqlite3.Error as error:
        raise VaultError("Cette sauvegarde ne peut pas être mise à niveau.") from error
    dbcopy.strip_secrets(path)  # un fichier venu d'ailleurs n'apporte jamais de compte ni de jeton
    _check(path)
    return version


def _check_registry(path, listed, missing):
    try:
        with closing(sqlite3.connect(path)) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] > len(registry.MIGRATIONS):
                raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez ManaKura à jour, puis réessayez.")
            with registry.session() as current:
                if _code(connection) - _code(current):
                    raise VaultError("Sauvegarde refusée : une base contient du code inconnu.")
            names = dict(connection.execute("SELECT id, name FROM collections").fetchall())
            if set(names) != {c["id"] for c in [*listed, *missing]}:
                raise VaultError("Sauvegarde refusée : manifeste incohérent.")
            for item in [*listed, *missing]:
                item["name"] = names[item["id"]]
    except sqlite3.Error as error:
        raise VaultError("Une base de cette sauvegarde est abîmée.") from error


# ---- restaurer --------------------------------------------------------------------------------------------
def _items(collection):
    """Chemins, relatifs à DATA_DIR, de tout ce qui fait une collection."""
    base = db.path(collection)
    root = Path(config.DATA_DIR)
    return [(base.parent / n).relative_to(root).as_posix() for n in (base.name, base.name + "-wal", base.name + "-shm", "covers")]


REGISTRY_ITEMS = [registry.FILE, registry.FILE + "-wal", registry.FILE + "-shm"]


@contextlib.contextmanager
def _alone():
    """Aucune tâche de fond, d'aucune collection, pendant le remplacement : elle écrirait dans les nouvelles données ce
    qu'elle a lu des anciennes. Une tâche demandée entre-temps attend, puis travaille sur les données restaurées."""
    with db.replacing() as free:
        if not free:
            raise Busy("Une synchronisation ou un relevé est en cours : réessayez dans un instant.")
        with _exclusive():
            yield


def restore(token, target=None, source=None):
    """Bascule vers le contenu contrôlé par `inspect`. Sans `target` : toute l'instance. Avec `target` : cette
    seule collection reçoit la collection `source` de l'archive."""
    folder, state = _deposit(token)
    preview = state.get("preview")
    if not preview or not (folder / "zone").is_dir():
        raise VaultError("Contrôlez d'abord le fichier.")
    archived = {c["id"]: c for c in preview["collections"]}
    if target is None and preview["scope"] == "collection":
        raise VaultError("Cette sauvegarde contient une seule collection : choisissez celle à remplacer.")
    if target is not None:
        source = source or (next(iter(archived)) if len(archived) == 1 else None)
        if source not in archived:
            raise VaultError("Choisissez la collection à reprendre dans cette sauvegarde.")
    with _alone():
        ready = folder / "pret"
        shutil.rmtree(ready, ignore_errors=True)
        ready.mkdir()
        pairs = {source: target} if target is not None else {i: i for i in archived}
        for origin, destination in pairs.items():
            base, _, _, pictures = _items(destination)
            (ready / base).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / "zone" / "collections" / origin / "base.db", ready / base)
            if (folder / "zone" / "collections" / origin / "covers").is_dir():
                shutil.copytree(folder / "zone" / "collections" / origin / "covers", ready / pictures)
        if target is None:
            shutil.copyfile(folder / "zone" / "comptes.db", ready / registry.FILE)
        label = {"scope": "collection" if target is not None else "complet", "target": target,
                 "reason": "Avant une restauration"}
        _switch(ready, target, list(pairs.values()), label, untouched=[c["id"] for c in preview.get("missing", [])] if target is None else [])
        if target is None and preview["scope"] == "partiel":
            _give_a_collection()
    discard(token)
    chosen = [archived[i] for i in pairs]
    return {"scope": label["scope"], "collections": [{k: c[k] for k in ("name", "volumes", "copies", "read", "purchases")} for c in chosen]}


def _give_a_collection():
    """Sa seule collection manquait à l'archive et n'existe pas ici : ce compte en reçoit une vide, comme un nouveau.
    Sans collection, il ne pourrait plus rien ouvrir."""
    with registry.session() as connection:
        alone = [r[0] for r in connection.execute("SELECT id FROM users WHERE id NOT IN (SELECT owner_id FROM collections)")]
    for user in alone:
        registry.create_collection(user, "Ma collection")


def returns():
    """Points de retour, du plus récent au plus ancien. Un point sans toutes ses bases (bascule en cours ou jamais
    faite) n'en est pas un : y revenir viderait la collection."""
    found = []
    for folder in sorted(home().glob("retour-*"), reverse=True):
        with contextlib.suppress(OSError, ValueError, KeyError):
            point = json.loads((folder / "retour.json").read_text(encoding="utf-8"))
            bases = point.pop("bases", [registry.FILE] if point["scope"] == "complet" else [_items(point["target"])[0]])
            if all((folder / b).is_file() for b in bases):
                found.append({"name": folder.name, **point})
    return found


def _erase(folder):
    """Efface un point de retour. Il perd d'abord son nom : un arrêt au milieu ne laisse pas un point incomplet."""
    gone = home() / f"efface-{secrets.token_hex(6)}"
    try:
        folder.rename(gone)
    except OSError:
        gone = folder
    shutil.rmtree(gone, ignore_errors=True)


def go_back(name):
    """Remet l'état d'avant une restauration ; l'état quitté devient à son tour un point de retour."""
    point = next((p for p in returns() if p["name"] == name), None) if RETURN.fullmatch(name or "") else None
    if not point:
        raise LookupError("Ce point de retour n'existe plus.")
    with _alone():
        ready = home() / "pret"
        shutil.rmtree(ready, ignore_errors=True)
        shutil.copytree(home() / name, ready, ignore=shutil.ignore_patterns("retour.json"))
        try:
            _switch(ready, point["target"], point["collections"],
                    {"scope": point["scope"], "target": point["target"], "reason": "Avant le retour arrière"},
                    own_point=True, untouched=point.get("untouched", []))
        finally:
            shutil.rmtree(ready, ignore_errors=True)
    return {"scope": point["scope"], "reason": point["reason"]}


def _rights(staged, live, own_point=False):
    """Une restauration n'augmente jamais les droits d'un compte existant, et ne les réduit pas non plus : rôle,
    désactivation, mot de passe et partages d'aujourd'hui restent. Un compte absent d'aujourd'hui revient désactivé :
    l'administrateur le réactive (et lui donne un mot de passe). Sur un téléphone, les profils ne protègent rien et
    reviennent ouverts. `own_point` : point de retour écrit ici, ses mots de passe sont ceux de cette instance."""
    now = timeutil.now_iso()
    today = {r["id"]: r for r in live.execute("SELECT id, hash, role, disabled_at, session_version FROM users")}
    restored = staged.execute("SELECT id, hash, role, kind, disabled_at, session_version FROM users").fetchall()
    for user, password, role, kind, disabled, version in restored:
        current = today.get(user)
        if user == registry.OWNER:  # toujours un administrateur
            kind, role, disabled, password = "historique", "admin", None, None
        elif config.PHONE:  # profil : un choix d'affichage
            kind, role, disabled, password = "local", "admin", current["disabled_at"] if current else disabled, None
        elif current:
            kind, role, disabled, password = "compte", current["role"], current["disabled_at"], current["hash"]
        else:
            role = role if kind == "compte" else "membre"  # tout profil de téléphone est administrateur chez lui
            kind, disabled, password = "compte", disabled or now, password if own_point else None
        version = max(version, current["session_version"] if current else 0) + 1
        staged.execute("UPDATE users SET kind=?, role=?, disabled_at=?, hash=?, session_version=? WHERE id=?", (kind, role, disabled, password, version, user))
    kept = {r[0] for r in restored}
    for collection, owner in live.execute("SELECT id, owner_id FROM collections").fetchall():
        staged.execute("UPDATE collections SET owner_id=? WHERE id=?", (owner if owner in kept else registry.OWNER, collection))
        if not staged.execute("SELECT 1 FROM collections WHERE id=?", (collection,)).fetchone():
            continue
        for user in today:
            staged.execute("DELETE FROM members WHERE collection_id=? AND user_id=?", (collection, user))
        staged.executemany("INSERT INTO members(collection_id, user_id, role, added_at) VALUES(?,?,?,?)",
                           [tuple(r) for r in live.execute("SELECT collection_id, user_id, role, added_at FROM members WHERE collection_id=?", (collection,))
                            if r["user_id"] in kept])


def accounts_effect(token):
    """Ce qu'une restauration complète ferait des comptes, pour l'aperçu : ceux qui reviennent désactivés, ceux qui
    disparaissent (créés depuis la sauvegarde). None sans objet : téléphone, ou sauvegarde d'une seule collection."""
    path = _deposit(token)[0] / "zone" / registry.FILE
    if config.PHONE or not path.exists():
        return None
    with closing(sqlite3.connect(path)) as staged, registry.session() as live:
        saved, today = (dict(c.execute("SELECT id, username FROM users ORDER BY username").fetchall()) for c in (staged, live))
    return {"disabled": [n for i, n in saved.items() if i not in today and i != registry.OWNER],
            "removed": [n for i, n in today.items() if i not in saved and i != registry.OWNER]}


def _leave(staged, live, untouched):
    """Collections absentes d'une archive partielle : leur inscription d'aujourd'hui reste, comme leur fichier. Inconnue
    ici, une telle collection est retirée du registre : elle n'aurait pas de fichier."""
    for collection in untouched:
        row = live.execute("SELECT name, archived_at, position FROM collections WHERE id=?", (collection,)).fetchone()
        if row:
            staged.execute("UPDATE collections SET name=?, archived_at=?, position=? WHERE id=?", (*row, collection))
        else:
            staged.execute("DELETE FROM members WHERE collection_id=?", (collection,))
            staged.execute("DELETE FROM collections WHERE id=?", (collection,))


def _graft(ready, collections, complete, own_point=False, untouched=()):
    """Reprend de l'instance en place ce qu'une sauvegarde ne contient pas : comptes, session et clés. Sans cela,
    restaurer un serveur ouvrirait l'assistant de première installation au premier venu."""
    keep = [k for k in runtime.SECRET_KEYS if k != "server_link"]
    marks = ",".join("?" * len(keep))
    for collection in collections:
        base = ready / _items(collection)[0]
        if not base.exists():  # collection créée mais jamais ouverte
            continue
        private, account = [], []
        if db.path(collection).exists():
            try:
                with db.use(collection), db.session() as live:
                    private = [tuple(r) for r in live.execute(f"SELECT key, value FROM meta WHERE key IN ({marks})", keep)]  # noqa: S608
                    account = [tuple(r) for r in live.execute("SELECT * FROM account")]
            except registry.DAMAGED as error:  # base abîmée : la restaurer est justement le remède
                if collection == db.DEFAULT and not config.PHONE:  # elle porte le compte principal
                    raise VaultError("La base principale est illisible : arrêtez le serveur et remettez-la depuis une sauvegarde (docs/SAUVEGARDES.md).") from error
        with closing(sqlite3.connect(base)) as staged:
            staged.execute(f"DELETE FROM meta WHERE key IN ({marks},'server_link',?)", (*keep, dbcopy.RESTORED_MARK))  # noqa: S608
            staged.execute("DELETE FROM account")
            staged.execute("DELETE FROM devices")
            staged.executemany("INSERT INTO meta(key, value) VALUES(?,?)", private)
            staged.executemany("INSERT INTO account VALUES(?,?,?,?)", account)
            staged.commit()
    if complete:
        with registry.session() as live:
            with closing(sqlite3.connect(ready / registry.FILE)) as staged:
                staged.execute("DELETE FROM meta")
                staged.executemany("INSERT INTO meta(key, value) VALUES(?,?)", [tuple(r) for r in live.execute("SELECT key, value FROM meta")])
                _rights(staged, live, own_point)
                _leave(staged, live, untouched)
                staged.commit()


def _close_all():
    for collection in list(db._connections):
        db.close(collection)
    registry.close()


def _switch(ready, target, collections, label, own_point=False, untouched=()):
    """Remplace les fichiers en place par ceux de `ready`. Toute erreur remet l'état d'avant. `untouched` : collections
    absentes d'une archive partielle, inconnues d'ici comprises (elles quittent le registre restauré)."""
    complete = target is None
    root = Path(config.DATA_DIR)
    with db.LOCK:
        here = [c["id"] for c in _collections()]
        kept = [c for c in here if c in untouched]
        involved = [c for c in dict.fromkeys([*collections, *(here if complete else [])]) if c not in kept]
        items = [i for c in involved for i in _items(c)] + (REGISTRY_ITEMS if complete else [])
        _graft(ready, collections, complete, own_point, untouched)
        point = home() / f"retour-{timeutil.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        present = [c["id"] for c in _collections() if c["id"] in involved] if complete else [target]
        bases = [i for i in items if i.endswith(".db") and (root / i).exists()]
        journal = home() / "bascule.json"
        try:
            point.mkdir(parents=True)
            (point / "retour.json").write_text(json.dumps({**label, "at": timeutil.now_iso(), "collections": present, "untouched": kept, "bases": bases},
                                                          ensure_ascii=False), encoding="utf-8")
            db.replaced([*involved, *([db.REGISTRY] if complete else [])])
            _close_all()  # vide aussi les journaux -wal dans les bases
            plan = {"point": point.name, "items": items, "absent": [i for i in items if not (root / i).exists()]}
            temporary = journal.with_suffix(".part")
            temporary.write_text(json.dumps(plan), encoding="utf-8")
            temporary.replace(journal)
        except BaseException:  # rien n'a bougé : ce point n'aurait rien à rendre
            _erase(point)
            raise
        try:
            for item in items:
                if (root / item).exists():
                    (point / item).parent.mkdir(parents=True, exist_ok=True)
                    (root / item).replace(point / item)
                if (ready / item).exists():
                    (root / item).parent.mkdir(parents=True, exist_ok=True)
                    (ready / item).replace(root / item)
            for collection in collections:
                _check(db.path(collection))
                with db.use(collection), db.session() as connection:
                    _counts(connection)
            if complete and {c["id"] for c in _collections()} != {*collections, *kept}:
                raise VaultError("Le registre restauré ne correspond pas aux collections.")
            journal.unlink()  # la bascule est faite ; s'il reste, le prochain démarrage la déferait : autant la défaire ici
        except BaseException as error:
            log.exception("Restauration abandonnée : état précédent remis en place")
            recover()
            if isinstance(error, VaultError) or not isinstance(error, Exception):
                raise
            raise VaultError("Restauration abandonnée : vos données d'avant sont en place.") from error
    for old in sorted(home().glob("retour-*"))[:-KEEP_RETURNS]:
        _erase(old)


def recover():
    """Défait une bascule interrompue (arrêt, coupure). À appeler avant la première ouverture d'une base.
    Un journal ne vaut que tant que son point de retour existe : le rejouer effacerait ce qui a été saisi depuis."""
    journal = home() / "bascule.json"
    for old in home().glob("efface-*"):
        shutil.rmtree(old, ignore_errors=True)
    if not journal.exists():
        return False
    with db.LOCK:
        _close_all()
        plan = json.loads(journal.read_text(encoding="utf-8"))
        root, point = Path(config.DATA_DIR), home() / plan["point"]
        if not point.exists():  # déjà défaite, seul le journal n'avait pu être effacé
            with contextlib.suppress(OSError):
                journal.unlink()
            return False
        for item in plan["items"]:
            live, saved = root / item, point / item
            if saved.exists() or item in plan["absent"]:
                if live.is_dir():
                    shutil.rmtree(live)
                else:
                    live.unlink(missing_ok=True)
                if saved.exists():
                    live.parent.mkdir(parents=True, exist_ok=True)
                    saved.replace(live)
        _erase(point)
        try:
            journal.unlink()
        except OSError:
            if point.exists():  # ni l'un ni l'autre ne s'efface : le dire, plutôt que rejouer ce journal plus tard en silence
                raise
    log.warning("Bascule interrompue : l'état d'avant la restauration a été remis en place.")
    return True


# ---- état ------------------------------------------------------------------------------------------------
def status(admin):
    last = None
    with contextlib.suppress(*registry.DAMAGED), db.session() as connection:  # une collection abîmée doit rester restaurable
        last = db.get_meta(connection, "last_backup")
    points = [p for p in returns() if admin or (p["scope"] == "collection" and p["target"] == db.COLLECTION.get())]
    directory = os.getenv("BACKUP_DIR")
    return {"phone": config.PHONE, "admin": admin, "night": _night() if admin and not config.PHONE else None, "included": INCLUDED, "excluded": EXCLUDED, "free": shutil.disk_usage(Path(config.DATA_DIR)).free,
            "min_phrase": sealed.MIN_PHRASE, "returns": points,
            "collections": _collections() if admin else [], "nightly_missing": json.loads(registry.get_meta("nightly_missing") or "[]") if admin else [],
            "unreadable": [c["name"] for c in _collections() if not registry.readable(c["id"])] if admin else [], "nightly": bool(directory and Path(directory).is_dir()), "last_nightly": last}

