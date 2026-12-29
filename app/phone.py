"""Démarrage du moteur dans l'application Android (MangaTrack sans serveur).

L'APK embarque ce même code Python : il tourne dans le processus de l'application et n'écoute que
sur 127.0.0.1. Les autres applications du téléphone peuvent joindre cette adresse ; toute requête
sans le cookie de session, remis au seul navigateur interne, est donc refusée (app/main.py)."""
import json
import os
import socket
import threading
import time
from pathlib import Path

_running = {}
_made = None   # archive de travail confiée à Vault.kt


def _listen(directory):
    """Port gardé d'un lancement à l'autre (le stockage du navigateur en dépend), changé s'il est pris.
    La page n'est ouverte qu'une fois le port tenu par ce processus : personne ne peut répondre à sa place."""
    saved = directory / "port"
    try:
        wanted = int(saved.read_text())
    except (OSError, ValueError):
        wanted = 0
    for port in dict.fromkeys((wanted, 0)):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "posix":  # reprise immédiate du port après un arrêt ; sous Windows, l'option permettrait le partage
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError:
            listener.close()
            continue
        saved.write_text(str(listener.getsockname()[1]))
        return listener
    raise RuntimeError("Aucun port disponible sur le téléphone.")


def configure(directory, timezone="Europe/Paris", code=0):
    """Réglages lus par app/config.py : avant tout autre appel de ce module. `code` : versionCode installé."""
    Path(directory).mkdir(parents=True, exist_ok=True)
    os.environ.update(MANGATRACK_PHONE="1", DATA_DIR=str(directory), TZ=timezone, COOKIE_SECURE="false",
                      SESSION_HOURS=str(24 * 365), MANGATRACK_CODE=str(code))


def start(directory, timezone="Europe/Paris", code=0):
    """Lance le moteur (une seule fois par processus). → JSON {origin, cookie}."""
    if not _running:
        directory = Path(directory)
        configure(directory, timezone, code)
        import uvicorn

        from . import main  # lit la configuration ci-dessus : pas avant
        listener = _listen(directory)
        server = uvicorn.Server(uvicorn.Config(main.app, log_config=None, access_log=False, lifespan="on"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, name="moteur", daemon=True)
        thread.start()
        while not server.started:
            if not thread.is_alive():
                raise RuntimeError("Le moteur n'a pas démarré.")
            time.sleep(0.02)
        _running.update(server=server, thread=thread, origin=f"http://127.0.0.1:{listener.getsockname()[1]}")
        from . import releases
        releases.forget_installed()
        exchange()
    from . import auth
    return json.dumps({"origin": _running["origin"], "cookie": f"{auth.COOKIE}={auth.issue(auth.PHONE_USER)}"})


def stop():
    """Arrêt propre (tests)."""
    if _running:
        _running["server"].should_exit = True
        _running["thread"].join(10)
        _running.clear()


def exchange():
    """Application ouverte ou quittée : échange avec le serveur, si une synchronisation est configurée."""
    from . import link
    link.trigger_all()


# ---- appelé par les tâches Android (Jobs.kt), application fermée ou non --------------------------------------
def _recover():
    """Sans moteur lancé, personne n'a encore défait une restauration coupée en plein remplacement."""
    if not _running:
        from . import vault
        vault.recover()


def save(phrase=None):
    """Sauvegarde complète vérifiée, à copier par Vault.kt. → JSON {path, name, size, sha256, encrypted, missing}.
    `missing` : noms des collections illisibles, absentes de cette copie."""
    global _made
    _recover()
    from . import vault
    made = vault.create(phrase or None)
    _made = made["path"]
    return json.dumps({k: made[k] for k in ("path", "name", "size", "sha256", "encrypted", "missing")})


def saved():
    """Copie faite ou abandonnée : son archive de travail est effacée. Vault.kt n'en traite qu'une à la fois."""
    global _made
    from . import vault
    if _made:
        vault.clear(_made)
        _made = None


def phrase_problem(phrase):
    """Ce qui empêche de garder cette phrase, ou None : même règle qu'au moment de chiffrer."""
    from . import sealed
    try:
        sealed.check_phrase(phrase)
    except ValueError as error:
        return str(error)
    return None


def update_settings():
    """→ JSON {auto, wifi} : quand la tâche de mise à jour doit tourner."""
    from . import releases
    return json.dumps({"auto": releases.enabled(), "wifi": releases.settings()["wifi"]})


def update():
    """Contrôle périodique et téléchargement permis. → JSON {install, notify} : faut-il installer sans attendre ?
    Version à annoncer ({version, ready}) ou null ; l'application ne l'annonce qu'une fois."""
    _recover()
    from . import releases
    releases.tick()
    state = releases.status()
    latest, kept, notice = state["latest"], state["ready"], None
    if state["notify"] and not state["postponed"]:
        if latest and latest["newer"]:
            if not latest.get("problem"):  # le serveur associé doit d'abord suivre : rien à faire sur le téléphone
                notice = {"version": latest["version"], "ready": bool(kept and kept["sha256"] == latest["sha256"])}
        elif kept:
            notice = {"version": kept["version"], "ready": True}
    return json.dumps({"install": bool(state["install"] and kept and not state["postponed"]), "notify": notice})


def apk():
    """Mise à jour prête, relue juste avant l'installation. → JSON {path, code, size, silent} ou « null »."""
    from . import releases
    return json.dumps(releases.recheck())
