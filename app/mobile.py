"""Application Android servie par le conteneur : APK et fiche JSON déposés par `android/publier.ps1`.

Le même fichier signé est joint à la version GitHub : on peut passer de l'un à l'autre sans réinstaller."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).parent / "apk"
APK_NAME = "MangaTrack.apk"
APK_URL = f"/telecharger/{APK_NAME}"


def apk_path():
    path = DIRECTORY / APK_NAME
    return path if path.is_file() else None


def apk_info():
    """{version, code, sha256, size, url}, ou None si l'image ne contient pas d'APK."""
    path = apk_path()
    if not path:
        return None
    try:
        info = json.loads((DIRECTORY / "MangaTrack.json").read_text(encoding="utf-8"))
        return {"version": str(info["version"]), "code": int(info["code"]), "sha256": str(info["sha256"]),
                "size": path.stat().st_size, "url": APK_URL}
    except (OSError, ValueError, KeyError, TypeError):
        return None
