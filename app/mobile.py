"""Application Android proposée par le serveur : la plus récente entre l'APK de l'image (`app/apk`, déposé par
`android/publier.ps1`) et celui récupéré de GitHub et vérifié (`DATA_DIR/apk`, app/releases.py).

Le même fichier signé est joint à la version GitHub : on peut passer de l'un à l'autre sans réinstaller."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).parent / "apk"
APK_NAME = "MangaTrack.apk"
APK_URL = f"/telecharger/{APK_NAME}"


def _bundled():
    path = DIRECTORY / APK_NAME
    try:
        info = json.loads((DIRECTORY / "MangaTrack.json").read_text(encoding="utf-8"))
        return {"version": str(info["version"]), "code": int(info["code"]), "sha256": str(info["sha256"]), "schema": info.get("schema"),
                "size": path.stat().st_size, "path": path}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _best():
    from . import releases  # import tardif : releases compare avec ce qui est servi ici
    cached = releases.ready()
    if cached and releases.problem({**cached, "source": "github"}, verified=True):
        cached = None  # serveur revenu en arrière : cet APK n'échangerait plus avec lui
    return max((a for a in (_bundled(), cached) if a), key=lambda a: a["code"], default=None)


def apk_path():
    found = _best()
    return found["path"] if found else None


def apk_info():
    """{version, code, sha256, size, schema, url}, ou None sans APK : le serveur démarre et fonctionne quand même."""
    found = _best()
    return {**{k: found[k] for k in ("version", "code", "sha256", "size", "schema")}, "url": APK_URL} if found else None
