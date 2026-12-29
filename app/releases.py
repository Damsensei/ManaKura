"""Application Android : version stable la plus récente, téléchargée et vérifiée avant d'être proposée.

Même source pour tous, la version GitHub du dépôt (`config.UPDATE_REPO`) ; un téléphone associé peut aussi la prendre
sur son serveur. Rien n'est proposé avant quatre contrôles : taille, SHA-256 annoncé, nom du paquet et `versionCode`
lus dans le fichier, et surtout signature de l'éditeur, comparée à une référence indépendante du téléchargement
(`SIGNER` sur un serveur, le certificat de l'application installée sur un téléphone).

`DATA_DIR/apk/` : `MangaTrack-<code>.apk`, sa fiche `fiche.json` et `etat.json`. La fiche n'est remplacée qu'après
vérification : une panne laisse servir le dernier fichier vérifié. Docs : docs/MISES-A-JOUR.md."""
import contextlib
import errno
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, connectors, db, migrations, registry, timeutil, updates

log = logging.getLogger("mangatrack.releases")
PACKAGE = "fr.mangatrack.app"
# Certificat de la clé de publication (SHA-256), aussi contrôlé par la CI. Public ; la clé, elle, n'est nulle part ici.
SIGNER = "f069548305909d06976272fdd5f8e7faa7a292d01d143a32215e1c40d28efdfe"
APK_NAME = "MangaTrack.apk"
SHEET_NAME = "MangaTrack.json"   # publié avec l'APK : code et version de données connus avant de télécharger
MAX_SIZE = 200 * 1024 * 1024
MARGIN = 50 * 1024 * 1024
STABLE = re.compile(r"v?[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}")   # « v0.12.0-rc1 » ou « nightly-… » ne sont pas proposées
CHECK_EVERY = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)
DEFAULTS = {"notify": True, "download": True, "wifi": True, "install": False}
progress = {"running": False, "done": 0, "total": 0, "error": None}
_lock = threading.Lock()


class ReleaseError(Exception):
    """Message affiché tel quel. `retry` : date avant laquelle ne pas réessayer (limite de GitHub)."""

    def __init__(self, message, retry=None):
        super().__init__(message)
        self.retry = retry


# ---- état sur disque ------------------------------------------------------------------------------------
def directory():
    return Path(config.DATA_DIR) / "apk"


def _read(name):
    try:
        found = json.loads((directory() / name).read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name, value):
    """Remplacement atomique : un lecteur voit l'ancienne fiche ou la nouvelle, jamais une moitié."""
    directory().mkdir(parents=True, exist_ok=True)
    partial = directory() / f".{name}.{os.getpid()}.{threading.get_ident()}.part"
    partial.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    partial.replace(directory() / name)


def _update(**values):
    _write("etat.json", {**_read("etat.json"), **values})


_known = {}   # chemin → (état du fichier, empreinte)


def _digest(path):
    """Empreinte du fichier, relue au démarrage puis dès que sa taille, ses dates ou son inode changent."""
    found = path.stat()
    state = (found.st_size, found.st_mtime_ns, found.st_ctime_ns, found.st_ino)
    if _known.get(path, (None,))[0] != state:
        with open(path, "rb") as file:
            _known[path] = (state, hashlib.file_digest(file, "sha256").hexdigest())
    return _known[path][1]


def ready():
    """Dernier APK vérifié : {code, version, schema, size, sha256, path}, ou None. Un fichier changé depuis n'est plus servi."""
    sheet = _read("fiche.json")
    try:
        path = directory() / f"MangaTrack-{int(sheet['code'])}.apk"
        return {**sheet, "path": path} if path.stat().st_size == sheet["size"] and _digest(path) == sheet["sha256"] else None
    except (OSError, KeyError, TypeError, ValueError):
        return None


def installed():
    """versionCode de l'application en cours (téléphone), donné par Android au démarrage du moteur."""
    return int(os.getenv("MANGATRACK_CODE") or 0)


# ---- GitHub ------------------------------------------------------------------------------------------------
def _expected(url):
    """GitHub et ses serveurs de fichiers, en HTTPS."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host in ("github.com", "api.github.com") or host.endswith(".githubusercontent.com"))


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, target):
        if not _expected(target):
            raise ReleaseError("GitHub renvoie vers une adresse inattendue : téléchargement refusé.")
        return super().redirect_request(request, fp, code, message, headers, target)


_github = urllib.request.build_opener(_Redirects)


def _open(url, opener=None, headers=None, timeout=30):
    request = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, **(headers or {})})
    try:
        return (opener or _github.open)(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            raise ReleaseError("GitHub limite les demandes : nouvel essai plus tard.", _retry_date(error.headers)) from None
        raise ReleaseError(f"GitHub a répondu par une erreur (HTTP {error.code}).") from None
    except (OSError, ValueError, http.client.HTTPException):
        raise ReleaseError("GitHub injoignable : vérifiez la connexion.") from None


def _retry_date(headers):
    now = datetime.now(timezone.utc)
    with contextlib.suppress(TypeError, ValueError, OverflowError, OSError, AttributeError):
        if headers.get("Retry-After"):
            return (now + timedelta(seconds=min(86400, int(headers["Retry-After"])))).isoformat()
        if headers.get("X-RateLimit-Remaining") == "0":
            return min(now + timedelta(days=1), datetime.fromtimestamp(int(headers["X-RateLimit-Reset"]), timezone.utc)).isoformat()
    return (now + RETRY_AFTER).isoformat()


def _small(url, opener, limit, **headers):
    try:
        with _open(url, opener, headers) as response:
            return response.read(limit)
    except (OSError, http.client.HTTPException):
        raise ReleaseError("Connexion interrompue : réessayez.") from None


def _asset_url(asset):
    """Adresse de téléchargement, seulement si elle est celle du dépôt attendu."""
    url = str(asset.get("browser_download_url") or "")
    return url if url.startswith(f"https://github.com/{config.UPDATE_REPO}/releases/download/") else None


def _size(value):
    """Taille annoncée, si elle est plausible (un booléen est un entier pour Python)."""
    return value if type(value) is int and 0 < value <= MAX_SIZE else None


def _sheet(value):
    """{code, schema} de la fiche publiée ; indicatif, revérifié dans l'APK."""
    return {k: value[k] for k in ("code", "schema") if type(value.get(k)) is int} if isinstance(value, dict) else {}


def from_github(opener=None):
    """Version stable la plus récente avec un APK, ou None. Brouillons, préversions, étiquettes autres que vX.Y.Z et
    réponses de forme inattendue sont ignorés."""
    try:
        found = json.loads(_small(f"https://api.github.com/repos/{config.UPDATE_REPO}/releases?per_page=20", opener, 5_000_000,
                                  Accept="application/vnd.github+json"))
    except (ValueError, RecursionError):
        raise ReleaseError("Réponse de GitHub illisible.") from None
    usable = []
    for release in found if isinstance(found, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease") or not STABLE.fullmatch(str(release.get("tag_name"))):
            continue
        listed = release.get("assets")
        assets = {str(a.get("name")): a for a in (listed if isinstance(listed, list) else []) if isinstance(a, dict) and a.get("state", "uploaded") == "uploaded" and _asset_url(a)}
        if APK_NAME in assets:
            usable.append((updates.parse_version(release["tag_name"]), release, assets))
    if not usable:
        return None
    _, release, assets = max(usable, key=lambda u: u[0])
    apk = assets[APK_NAME]
    digest = str(apk.get("digest") or "").removeprefix("sha256:")
    if not digest and f"{APK_NAME}.sha256" in assets:
        digest = _small(_asset_url(assets[f"{APK_NAME}.sha256"]), opener, 200).decode("ascii", "replace").split(" ")[0]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or not _size(apk.get("size")):
        raise ReleaseError("La version publiée est incomplète (taille ou empreinte absente).")
    sheet = {}
    if SHEET_NAME in assets:
        with contextlib.suppress(ReleaseError, ValueError):
            sheet = _sheet(json.loads(_small(_asset_url(assets[SHEET_NAME]), opener, 4000)))
    return {"source": "github", "version": release["tag_name"].removeprefix("v"), "name": str(release.get("name") or release["tag_name"])[:200],
            "notes": str(release.get("body") or "")[:4000], "published_at": str(release.get("published_at") or "")[:40] or None, "page": f"https://github.com/{config.UPDATE_REPO}/releases/tag/{urllib.parse.quote(release['tag_name'])}",
            "url": _asset_url(apk), "size": apk["size"], "sha256": digest, "code": None, "schema": None, **sheet}


# ---- serveur associé (téléphone) -----------------------------------------------------------------------------
def _linked():
    """(association, présentation) du premier serveur associé qui répond ; (association, None) s'il est muet."""
    if not config.PHONE:
        return None, None
    from . import link
    for collection in registry.active_collections():
        with db.use(collection):
            found = link.current()
        if found:
            try:
                return found, link._presented(found["origin"], found.get("ca"))
            except link.LinkError:
                return found, None
    return None, None


def _from_server(link, info):
    apk = (info or {}).get("apk")
    if not isinstance(apk, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(apk.get("sha256"))) or not _size(apk.get("size")):
        return None
    return {"source": "serveur", "version": str(apk.get("version"))[:20], "name": f"MangaTrack {str(apk.get('version'))[:20]}", "notes": "", "published_at": None,
            "page": None, "url": link["origin"] + "/telecharger/MangaTrack.apk", "size": apk["size"], "sha256": apk["sha256"], "code": None, "schema": None, **_sheet(apk)}


# ---- comparer --------------------------------------------------------------------------------------------------
def _newer(offer):
    """Plus récent que l'application installée (téléphone) ou que l'APK déjà servi (serveur) ?"""
    if config.PHONE:
        return offer["code"] > installed() if offer.get("code") and installed() else updates.is_newer(offer["version"], config.APP_VERSION)
    from . import mobile
    served = mobile.apk_info()
    if not served:
        return True
    return offer["code"] > served["code"] if offer.get("code") else updates.is_newer(offer["version"], served["version"])


def problem(offer, server=None, verified=False):
    """Pourquoi cette version ne s'accorderait pas avec le serveur (données de versions différentes), ou None.
    `verified` : fiche lue dans l'APK. Avant, une version de données inconnue n'empêche pas de télécharger pour la lire."""
    schema = offer.get("schema")
    if schema is None and not verified:
        return None
    if not config.PHONE:
        if schema == migrations.LATEST or (schema is None and offer["version"] == config.APP_VERSION):
            return None
        return "Cette version de l'application n'échange pas avec ce serveur : mettez d'abord le serveur à jour."
    if server is None or schema is None or offer["source"] == "serveur" or schema == server.get("schema"):
        return None
    return "Votre serveur associé n'a pas encore cette version de données : la synchronisation attendrait sa mise à jour."


def check(opener=None):
    """Cherche une version. Demande explicite ou contrôle périodique (`tick`). → état."""
    link, server = _linked()
    now = timeutil.now_iso()
    try:
        offers = [_from_server(link, server)] if link else []
        try:
            offers.append(from_github(opener))
        except ReleaseError:
            if not any(offers):
                raise
        offers = [o for o in offers if o]
        best = max(offers, key=lambda o: (o.get("code") or 0, updates.parse_version(o["version"]) or (), o["source"] == "serveur")) if offers else None
        if best:
            best["problem"] = problem(best, server)
        _update(checked_at=now, attempted_at=now, error=None, retry_at=None, latest=best)
        if not progress["running"]:
            progress["error"] = None  # l'échec d'avant concernait peut-être un autre fichier
    except ReleaseError as error:
        _update(attempted_at=now, error=str(error), retry_at=error.retry)
    return status()


# ---- télécharger et vérifier -------------------------------------------------------------------------------------
def identify(path):
    """{package, code, version, schema, trusted}. Sur Android : PackageManager, face à l'application installée."""
    if config.PHONE:
        from java import jclass  # fourni par Chaquopy
        return json.loads(str(jclass("fr.mangatrack.app.Updates").identify(str(path))))
    from . import apkfile
    try:
        found = apkfile.identify(path)
    except apkfile.BadApk as error:
        raise ReleaseError(f"Fichier refusé : {error}.") from error
    return {**found, "trusted": found["signer"] == SIGNER}


def _transfer(offer, target, opener):
    """Reprend un téléchargement interrompu quand le serveur le permet ; l'empreinte finale juge le tout."""
    link, _ = _linked() if offer["source"] == "serveur" else (None, None)
    done = target.stat().st_size if target.exists() else 0
    if done >= offer["size"]:
        target.unlink()
        done = 0
    headers = {"Accept-Encoding": "identity", **({"Range": f"bytes={done}-"} if done else {})}
    if link:
        from . import link as server
        try:
            response = server._open(link["origin"], "/telecharger/MangaTrack.apk", link.get("ca"), headers=headers, timeout=60)
        except (OSError, server.LinkError, http.client.HTTPException) as error:
            raise ReleaseError("Votre serveur ne répond pas : réessayez.") from error
    else:
        response = _open(offer["url"], opener, headers, timeout=60)
    with response:
        resumed = done and getattr(response, "status", 200) == 206
        done = done if resumed else 0
        progress.update(done=done, total=offer["size"])
        with open(target, "ab" if resumed else "wb") as file:
            try:
                while chunk := response.read(1 << 16):
                    done += len(chunk)
                    if done > offer["size"]:
                        break
                    file.write(chunk)
                    progress["done"] = done
            except http.client.IncompleteRead as error:
                raise ReleaseError("Téléchargement interrompu : il reprendra où il s'est arrêté.") from error
            except OSError as error:
                if error.errno in (errno.ENOSPC, errno.EDQUOT):
                    raise ReleaseError("Espace de stockage insuffisant.") from error
                raise ReleaseError("Téléchargement interrompu : il reprendra où il s'est arrêté.") from error
    if done < offer["size"]:
        raise ReleaseError("Téléchargement interrompu : il reprendra où il s'est arrêté.")


def _verify(offer, path):
    with open(path, "rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    if path.stat().st_size != offer["size"] or digest != offer["sha256"]:
        raise ReleaseError("Fichier refusé : il ne correspond pas à la version publiée.")
    try:
        found = identify(path)
        if found["package"] != PACKAGE:
            raise ReleaseError("Fichier refusé : ce n'est pas l'application MangaTrack.")
        if not found["trusted"]:
            raise ReleaseError("Fichier refusé : il n'est pas signé par l'éditeur de MangaTrack.")
        if config.PHONE and found["code"] <= installed():
            raise ReleaseError("Cette version n'est pas plus récente que celle installée.")
    except ReleaseError as error:  # fichier conforme à l'annonce : le reprendre donnerait la même réponse
        _update(refused={"sha256": digest, "reason": str(error)})
        raise
    return {"code": found["code"], "version": found["version"], "schema": found["schema"], "size": offer["size"], "sha256": digest}


def forget_installed():
    """Au démarrage du téléphone : le fichier d'une mise à jour faite ne sert plus, ni l'erreur qui la concernait."""
    kept = ready()
    if kept and kept["code"] <= installed():
        kept["path"].unlink(missing_ok=True)
    state = _read("etat.json")
    if state.get("error") and state.get("latest") and not _newer(state["latest"]):
        _update(error=None)


def recheck():
    """Fichier prêt, relu en entier juste avant l'installation. → {path, code, size, silent}, ou None (absent ou changé)."""
    _known.clear()
    kept = ready()
    if not kept:
        return None
    return {"path": str(kept["path"]), "code": kept["code"], "size": kept["size"], "silent": settings()["install"]}


def fetch(force=False, opener=None):
    """Télécharge la version trouvée par `check`, la vérifie, puis en fait le fichier proposé. → fiche."""
    if not _lock.acquire(blocking=False):
        raise ReleaseError("Un téléchargement est déjà en cours.")
    partial = None
    try:
        offer = _read("etat.json").get("latest")
        if not offer or not _newer(offer):
            raise ReleaseError("Aucune version plus récente.")
        if offer.get("problem") and not (force and config.PHONE):
            raise ReleaseError(offer["problem"])
        kept = ready()
        if kept and kept["sha256"] == offer["sha256"]:
            return kept
        progress.update(running=True, done=0, total=offer["size"], error=None)
        directory().mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(directory()).free < offer["size"] + MARGIN:
            raise ReleaseError("Espace de stockage insuffisant.")
        partial = directory() / f"{offer['sha256']}.part"
        for old in directory().glob("*.part"):
            if old != partial and time.time() - old.stat().st_mtime > 3600:
                old.unlink(missing_ok=True)
        _transfer(offer, partial, opener)
        try:
            sheet = _verify(offer, partial)
            # Le code et la version de données lus dans l'APK signé font foi, pas ceux de la fiche publiée.
            real = {**offer, **{k: sheet[k] for k in ("code", "version", "schema")}}
            real["problem"] = problem(real, _linked()[1], verified=True) if offer["source"] == "github" else None
            if real["problem"] and not (force and config.PHONE):
                _update(latest=real)
                raise ReleaseError(real["problem"])
            if not config.PHONE and not _newer(real):
                raise ReleaseError("Cette version n'est pas plus récente que celle déjà proposée.")
        except Exception:  # refusé, ou illisible au point de faire échouer sa lecture : ne pas le garder
            partial.unlink(missing_ok=True)
            raise
        partial.replace(directory() / f"MangaTrack-{sheet['code']}.apk")
        _write("fiche.json", sheet)
        _update(latest=real, error=None, refused=None)
        for old in directory().glob("MangaTrack-*.apk"):
            if old.name != f"MangaTrack-{sheet['code']}.apk":
                with contextlib.suppress(OSError):  # encore lu par quelqu'un (Windows) : retiré la fois suivante
                    old.unlink()
        return ready()
    except OSError as error:
        raise ReleaseError("Enregistrement impossible : vérifiez l'espace de stockage.") from error
    finally:
        progress["running"] = False
        _lock.release()


def start_fetch(force=False):
    """Téléchargement en arrière-plan ; l'écran suit `progress`."""
    if _lock.locked():
        raise ReleaseError("Un téléchargement est déjà en cours.")
    progress.update(running=True, error=None, done=0)

    def work():
        try:
            fetch(force)
        except ReleaseError as error:
            progress["error"] = str(error)
        except Exception:  # noqa: BLE001 - l'état doit toujours dire comment cela s'est terminé
            log.exception("Téléchargement de l'application")
            progress["error"] = "Téléchargement impossible."
        finally:
            progress["running"] = False
    db.spawn(work, "application", collections=False)


# ---- périodique ----------------------------------------------------------------------------------------------------
def enabled():
    """Contrôle périodique = connecteur « github », réglé sur la collection par défaut. Inactif : aucune requête."""
    with db.use(db.DEFAULT):
        return connectors.is_enabled("github")


def _past(value, delay=timedelta(0)):
    try:
        return datetime.now(timezone.utc) >= datetime.fromisoformat(value) + delay
    except (TypeError, ValueError):
        return True


def tick(opener=None):
    """Appelé souvent, agit au plus une fois par jour (une heure après un échec). Ne lève jamais.
    Serveur : par le planificateur. Téléphone : par la tâche Android, qui attend le réseau permis (Wi-Fi)."""
    state = _read("etat.json")
    if not enabled() or not _past(state.get("retry_at")):
        return None
    # Téléphone : l'accueil vient peut-être de chercher (maj.js) ; il reste à télécharger ce qu'il a trouvé.
    recent = not _past(state.get("checked_at"), CHECK_EVERY)
    if (recent and not config.PHONE) or not _past(state.get("attempted_at"), RETRY_AFTER):
        return None
    try:
        if not recent and check(opener)["error"]:
            return None
        state = _read("etat.json")
        latest, refused = state.get("latest"), state.get("refused") or {}
        if latest and not latest.get("problem") and _newer(latest) and (not config.PHONE or settings()["download"]):
            if recent and (kept := ready()) and kept["sha256"] == latest["sha256"]:
                return kept
            if refused.get("sha256") == latest["sha256"]:  # déjà refusé : seule une demande explicite le reprend
                raise ReleaseError(refused["reason"])
            return fetch(opener=opener)
    except ReleaseError as error:
        _update(error=str(error), retry_at=error.retry)
    except Exception:  # noqa: BLE001
        log.exception("Contrôle de la version de l'application")
    return None


# ---- réglages et état --------------------------------------------------------------------------------------------------
def settings():
    saved = _read("etat.json").get("settings") or {}
    return {k: bool(saved.get(k, v)) for k, v in DEFAULTS.items()}


def configure(auto=None, postpone=None, **values):
    if auto is not None:
        with db.use(db.DEFAULT):
            connectors.set_enabled("github", auto)
    _update(settings={**settings(), **{k: v for k, v in values.items() if v is not None}},
            **({"postponed_until": (datetime.now(timezone.utc) + timedelta(days=postpone)).isoformat() if postpone else None} if postpone is not None else {}))
    return status()


def _started(offer):
    """Un téléchargement interrompu de cette version attend-il sa suite ?"""
    try:
        return (directory() / f"{offer['sha256']}.part").stat().st_size > 0
    except OSError:
        return False


def status():
    from . import mobile
    state, latest = _read("etat.json"), _read("etat.json").get("latest")
    kept = ready()
    if kept and config.PHONE and installed() and kept["code"] <= installed():
        kept = None  # déjà installée
    if latest:
        latest = {k: v for k, v in latest.items() if k != "url"} | {"newer": _newer(latest), "started": _started(latest)}
    return {"phone": config.PHONE, "installed": {"version": config.APP_VERSION, "code": installed() or None}, "auto": enabled(), **settings(),
            "checked_at": state.get("checked_at"), "error": state.get("error"), "retry_at": state.get("retry_at"), "latest": latest,
            "ready": {k: kept[k] for k in ("code", "version", "size", "sha256")} if kept else None, "progress": dict(progress),
            "postponed": not _past(state["postponed_until"]) if state.get("postponed_until") else False,
            "served": None if config.PHONE else mobile.apk_info(), "releases_url": f"https://github.com/{config.UPDATE_REPO}/releases"}
