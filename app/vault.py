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
from pathlib import Path

from . import config, covers, db, dbcopy, migrations, registry, runtime, sealed, timeutil

log = logging.getLogger("mangatrack.vault")
FORMAT, VERSION = "mangatrack/coffre", 1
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


def create(phrase=None, collection=None):
    """Archive vérifiée dans coffre/envoi/. `collection` : cette seule collection. → {path, name, size, sha256, manifest}."""
    if phrase:
        sealed.check_phrase(phrase)
    with _exclusive():
        out = home() / "envoi"
        shutil.rmtree(out, ignore_errors=True)
        work = out / "copie"
        work.mkdir(parents=True)
        try:
            return _create(out, work, phrase, collection)
        except BaseException:
            shutil.rmtree(out, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)


def _create(out, work, phrase, collection):
    chosen = [c for c in _collections() if collection in (None, c["id"])]
    if not chosen:
        raise VaultError("Collection inconnue.")
    size = 0
    for item in chosen:
        with db.use(item["id"]):
            size += db.path().stat().st_size if db.path().exists() else 0
            size += sum(p.stat().st_size for p in covers.directory().glob("*") if p.is_file())
    _need(size * 3)
    files = {}
    with db.LOCK:  # un seul instant pour toutes les bases : elles se répondent (suivis, collections)
        if collection is None:
            with registry.session() as connection:
                dbcopy.copy(connection, work / "comptes.db")
            files["comptes.db"] = work / "comptes.db"
        for item in chosen:
            copied = work / f"{item['id']}.db"
            with db.use(item["id"]), db.session() as connection:
                dbcopy.copy(connection, copied)
            files[f"collections/{item['id']}/base.db"] = copied
    if "comptes.db" in files:
        _strip_registry(files["comptes.db"])
        _check(files["comptes.db"])
    for item in chosen:
        copied = files[f"collections/{item['id']}/base.db"]
        dbcopy.strip_secrets(copied)
        _check(copied)
        with closing(sqlite3.connect(copied)) as connection:
            item.update(_counts(connection), schema=migrations.LATEST)
        with db.use(item["id"]):
            kept = [p for p in sorted(covers.directory().glob("*")) if covers.NAME.match(p.name)]
        files.update({f"collections/{item['id']}/covers/{p.name}": p for p in kept})
        item["covers"] = len(kept)
    manifest = {"format": FORMAT, "version": VERSION, "created_at": timeutil.now_iso(), "app_version": config.APP_VERSION,
                "schema": migrations.LATEST, "scope": "collection" if collection else "complet", "origin": "telephone" if config.PHONE else "serveur",
                "collections": chosen, "files": {n: {"size": p.stat().st_size, "sha256": _digest(p)} for n, p in files.items()}}
    name = f"mangatrack-{'collection' if collection else 'complet'}-{timeutil.now().strftime('%Y%m%d-%H%M%S')}.zip"
    target = out / name
    _write(target, files, manifest)
    if phrase:
        clear, target = target, out / f"{name}.chiffre"
        sealed.seal(clear, target, phrase)
        sealed.unseal(target, work / "relu", phrase)
        if _digest(work / "relu") != _digest(clear):
            raise VaultError("La sauvegarde chiffrée relue ne correspond pas à l'original : recommencez.")
        clear.unlink()
    return {"path": str(target), "name": target.name, "size": target.stat().st_size, "sha256": _digest(target),
            "encrypted": bool(phrase), "manifest": {k: v for k, v in manifest.items() if k != "files"}}


def nightly(directory, keep):
    """Archive complète dans le dossier de sauvegarde monté, à côté des formats historiques (app/backup.py)."""
    made = create()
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
        shutil.rmtree(home() / "envoi", ignore_errors=True)
    for old in sorted(Path(directory).glob("mangatrack-complet-*.zip"))[:-keep]:
        old.unlink(missing_ok=True)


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
    _save(root / token, {"user": user, "at": time.time()})
    return token, root / token / "recu"


def owner_of(token):
    return _deposit(token)[1].get("user")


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
                except (sealed.WrongPhrase, sealed.Damaged) as error:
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
                _check_registry(zone / "comptes.db", manifest["collections"])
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
                raise VaultError("Ce fichier n'est pas une sauvegarde complète de MangaTrack.")
            if len(names) != len(set(names)) or len(names) > MAX_FILES or archive.getinfo(MANIFEST).file_size > MAX_MANIFEST:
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
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise VaultError("Ce fichier n'est pas une sauvegarde complète de MangaTrack.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION or not isinstance(data.get("schema"), int) or data["schema"] > migrations.LATEST:
        raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez MangaTrack à jour, puis réessayez.")
    try:
        files = {str(n): {"size": int(f["size"]), "sha256": str(f["sha256"])} for n, f in data["files"].items()}
        listed = [{"id": str(c["id"]), "name": str(c["name"])[:80], "archived": bool(c.get("archived")), "covers": int(c.get("covers", 0))}
                  for c in data["collections"]]
        scope = {"complet": "complet", "collection": "collection"}[data["scope"]]
        result = {"format": FORMAT, "version": data["version"], "schema": data["schema"], "scope": scope, "created_at": str(data["created_at"])[:40],
                  "app_version": str(data["app_version"])[:20], "origin": str(data.get("origin", ""))[:20], "collections": listed, "files": files}
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise VaultError("Sauvegarde refusée : manifeste incomplet.") from error
    if any(not MEMBER.fullmatch(n) or f["size"] < 0 for n, f in files.items()):
        raise VaultError("Sauvegarde refusée : nom de fichier interdit.")
    bases = {m.group(1) for n in files if (m := MEMBER.fullmatch(n)) and n.endswith("/base.db")}
    owners = {m.group(1) for n in files if (m := MEMBER.fullmatch(n)) and m.group(1)}
    ids = [c["id"] for c in listed]
    if not ids or len(ids) != len(set(ids)) or bases != set(ids) or owners != bases or ("comptes.db" in files) != (scope == "complet"):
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
            raise VaultError("Cette base n'est pas celle de MangaTrack.")
        schema = migrations.current_version(connection)
    return {"format": "base", "version": 0, "schema": schema, "scope": "collection", "created_at": None, "app_version": None, "origin": "",
            "collections": [{"id": db.DEFAULT, "name": "Base complète (.db)", "archived": False, "covers": 0}], "files": {}}


def _code(connection):
    """Ce qui s'exécute dans une base : déclencheurs, vues, tables virtuelles."""
    return {(r[0], r[1], " ".join((r[2] or "").split())) for r in connection.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger','view') OR sql LIKE 'CREATE VIRTUAL%'")}


def _upgrade(path):
    """Amène une base extraite au schéma courant, sans secret, avant tout remplacement. → schéma d'origine."""
    with db.session() as connection:
        expected = _code(connection)
    try:
        with closing(sqlite3.connect(path)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA trusted_schema=OFF")
            version = migrations.current_version(connection)
            if version > migrations.LATEST:
                raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez MangaTrack à jour, puis réessayez.")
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


def _check_registry(path, listed):
    try:
        with closing(sqlite3.connect(path)) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] > len(registry.MIGRATIONS):
                raise VaultError("Cette sauvegarde vient d'une version plus récente : mettez MangaTrack à jour, puis réessayez.")
            with registry.session() as current:
                if _code(connection) - _code(current):
                    raise VaultError("Sauvegarde refusée : une base contient du code inconnu.")
            names = dict(connection.execute("SELECT id, name FROM collections").fetchall())
            if set(names) != {c["id"] for c in listed}:
                raise VaultError("Sauvegarde refusée : manifeste incohérent.")
            for item in listed:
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


def _working():
    """Une tâche de fond en cours écrirait dans les nouvelles données ce qu'elle a lu des anciennes."""
    from . import link, sync
    return any(running() if callable(running := getattr(module, "running", None)) else module.state.get("running") for module in (sync, link))


def restore(token, target=None, source=None):
    """Bascule vers le contenu contrôlé par `inspect`. Sans `target` : toute l'instance. Avec `target` : cette
    seule collection reçoit la collection `source` de l'archive."""
    folder, state = _deposit(token)
    preview = state.get("preview")
    if not preview or not (folder / "zone").is_dir():
        raise VaultError("Contrôlez d'abord le fichier.")
    if _working():
        raise Busy("Une synchronisation est en cours : réessayez dans un instant.")
    archived = {c["id"]: c for c in preview["collections"]}
    if target is None and preview["scope"] != "complet":
        raise VaultError("Cette sauvegarde contient une seule collection : choisissez celle à remplacer.")
    if target is not None:
        source = source or (next(iter(archived)) if len(archived) == 1 else None)
        if source not in archived:
            raise VaultError("Choisissez la collection à reprendre dans cette sauvegarde.")
    with _exclusive():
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
                 "reason": f"Avant la restauration du {timeutil.today()}"}
        _switch(ready, target, list(pairs.values()), label)
    discard(token)
    chosen = [archived[i] for i in pairs]
    return {"scope": label["scope"], "collections": [{k: c[k] for k in ("name", "volumes", "copies", "read", "purchases")} for c in chosen]}


def returns():
    """Points de retour, du plus récent au plus ancien."""
    found = []
    for folder in sorted(home().glob("retour-*"), reverse=True):
        with contextlib.suppress(OSError, ValueError):
            found.append({"name": folder.name, **json.loads((folder / "retour.json").read_text(encoding="utf-8"))})
    return found


def go_back(name):
    """Remet l'état d'avant une restauration ; l'état quitté devient à son tour un point de retour."""
    point = next((p for p in returns() if p["name"] == name), None) if RETURN.fullmatch(name or "") else None
    if not point:
        raise LookupError("Ce point de retour n'existe plus.")
    if _working():
        raise Busy("Une synchronisation est en cours : réessayez dans un instant.")
    with _exclusive():
        ready = home() / "pret"
        shutil.rmtree(ready, ignore_errors=True)
        shutil.copytree(home() / name, ready, ignore=shutil.ignore_patterns("retour.json"))
        try:
            _switch(ready, point["target"], point["collections"], {"scope": point["scope"], "target": point["target"], "reason": f"Avant le retour arrière du {timeutil.today()}"})
        finally:
            shutil.rmtree(ready, ignore_errors=True)
    return {"scope": point["scope"], "reason": point["reason"]}


def _graft(ready, collections, complete):
    """Reprend de l'instance en place ce qu'une sauvegarde ne contient pas : comptes, session et clés. Sans cela,
    restaurer un serveur ouvrirait l'assistant de première installation au premier venu."""
    keep = [k for k in runtime.SECRET_KEYS if k != "server_link"]
    marks = ",".join("?" * len(keep))
    for collection in collections:
        base = ready / _items(collection)[0]
        if not base.exists():  # collection créée mais jamais ouverte
            continue
        live_exists = db.path(collection).exists()
        with closing(sqlite3.connect(base)) as staged:
            staged.execute(f"DELETE FROM meta WHERE key IN ({marks},'server_link',?)", (*keep, dbcopy.RESTORED_MARK))  # noqa: S608
            staged.execute("DELETE FROM account")
            staged.execute("DELETE FROM devices")
            if live_exists:
                with db.use(collection), db.session() as live:
                    staged.executemany("INSERT INTO meta(key, value) VALUES(?,?)", [tuple(r) for r in live.execute(f"SELECT key, value FROM meta WHERE key IN ({marks})", keep)])  # noqa: S608
                    staged.executemany("INSERT INTO account VALUES(?,?,?,?)", [tuple(r) for r in live.execute("SELECT * FROM account")])
            staged.commit()
    if complete:
        with registry.session() as live:
            known = {r["id"]: (r["hash"], r["session_version"]) for r in live.execute("SELECT id, hash, session_version FROM users")}
            meta = [tuple(r) for r in live.execute("SELECT key, value FROM meta")]
        with closing(sqlite3.connect(ready / registry.FILE)) as staged:
            staged.execute("DELETE FROM meta")
            staged.executemany("INSERT INTO meta(key, value) VALUES(?,?)", meta)
            for (user, version) in staged.execute("SELECT id, session_version FROM users").fetchall():
                password, current = known.get(user, (None, 0))
                staged.execute("UPDATE users SET hash=?, session_version=? WHERE id=?", (password, max(version, current) + 1, user))
            # Un compte de serveur devient un profil sur un téléphone, et inversement (sans mot de passe : à définir).
            staged.execute("UPDATE users SET kind=? WHERE kind IN ('compte','local')", ("local" if config.PHONE else "compte",))
            staged.commit()


def _close_all():
    for collection in list(db._connections):
        db.close(collection)
    registry.close()


def _switch(ready, target, collections, label):
    """Remplace les fichiers en place par ceux de `ready`. Toute erreur remet l'état d'avant."""
    complete = target is None
    root = Path(config.DATA_DIR)
    with db.LOCK:
        involved = list(dict.fromkeys([*collections, *([c["id"] for c in _collections()] if complete else [])]))
        items = [i for c in involved for i in _items(c)] + (REGISTRY_ITEMS if complete else [])
        _graft(ready, collections, complete)
        point = home() / f"retour-{timeutil.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        point.mkdir(parents=True)
        present = [c["id"] for c in _collections() if c["id"] in involved] if complete else [target]
        (point / "retour.json").write_text(json.dumps({**label, "at": timeutil.now_iso(), "collections": present}, ensure_ascii=False), encoding="utf-8")
        _close_all()  # vide aussi les journaux -wal dans les bases
        journal = home() / "bascule.json"
        plan = {"point": point.name, "items": items, "absent": [i for i in items if not (root / i).exists()]}
        temporary = journal.with_suffix(".part")
        temporary.write_text(json.dumps(plan), encoding="utf-8")
        temporary.replace(journal)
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
            if complete and {c["id"] for c in _collections()} != set(collections):
                raise VaultError("Le registre restauré ne correspond pas aux collections.")
        except BaseException as error:
            log.exception("Restauration abandonnée : état précédent remis en place")
            recover()
            if isinstance(error, VaultError) or not isinstance(error, Exception):
                raise
            raise VaultError("Restauration abandonnée : vos données d'avant sont en place.") from error
        journal.unlink()
    for old in sorted(home().glob("retour-*"))[:-KEEP_RETURNS]:
        shutil.rmtree(old, ignore_errors=True)


def recover():
    """Défait une bascule interrompue (arrêt, coupure). À appeler avant la première ouverture d'une base."""
    journal = home() / "bascule.json"
    if not journal.exists():
        return False
    with db.LOCK:
        _close_all()
        plan = json.loads(journal.read_text(encoding="utf-8"))
        root, point = Path(config.DATA_DIR), home() / plan["point"]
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
        journal.unlink()
        shutil.rmtree(point, ignore_errors=True)
    log.warning("Bascule interrompue : l'état d'avant la restauration a été remis en place.")
    return True


# ---- état ------------------------------------------------------------------------------------------------
def status(admin):
    with db.session() as connection:
        last = db.get_meta(connection, "last_backup")
    points = [p for p in returns() if admin or (p["scope"] == "collection" and p["target"] == db.COLLECTION.get())]
    directory = os.getenv("BACKUP_DIR")
    return {"phone": config.PHONE, "admin": admin, "included": INCLUDED, "excluded": EXCLUDED, "free": shutil.disk_usage(Path(config.DATA_DIR)).free,
            "min_phrase": sealed.MIN_PHRASE, "returns": points,
            "collections": _collections() if admin else [], "nightly": bool(directory and Path(directory).is_dir()), "last_nightly": last}

