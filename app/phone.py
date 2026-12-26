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


def start(directory, timezone="Europe/Paris"):
    """Lance le moteur (une seule fois par processus). → JSON {origin, cookie}."""
    if not _running:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        os.environ.update(MANGATRACK_PHONE="1", DATA_DIR=str(directory), TZ=timezone, COOKIE_SECURE="false",
                          SESSION_HOURS=str(24 * 365))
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
    link.trigger()
