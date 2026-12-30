"""Anciens noms du projet, encore lus pour ne perdre aucune donnée. Rien n'est plus écrit sous ces noms, et ils ne
doivent apparaître nulle part ailleurs dans le code. À retirer quand plus aucune sauvegarde ne les porte."""
import threading
from pathlib import Path

_LOCK = threading.Lock()
NAMES = ("mangatrack", "mangacollec-addon")  # du plus récent au plus ancien
CSV_MARK = "Ligne MangaTrack v1"
VAULT_FORMAT = "mangatrack/coffre"
PERSONAL_FORMATS = tuple(f"{name}/personal-v{n}" for name in NAMES for n in (1, 2, 3))
# Onglet resté ouvert, ou écriture faite hors ligne, avec l'interface d'avant le changement de nom.
HEADERS = {"x-mangatrack-collection": "x-manakura-collection", "x-mangatrack-account": "x-manakura-account"}


def header(request, name):
    """En-tête de la requête, sous son nom actuel ou l'ancien."""
    return next((request.headers[k] for k in (name, *(old for old, new in HEADERS.items() if new == name)) if k in request.headers), None)


def adopt_db(path):
    """Chemin de la base ; si seul le fichier d'un ancien nom existe (avec ses -wal et -shm), il est d'abord renommé."""
    path = Path(path)
    if path.exists():
        return path
    with _LOCK:
        old = next((p for p in (path.with_name(f"{name}.db") for name in NAMES) if p.exists()), None)
        if old and not path.exists():
            for suffix in ("-wal", "-shm"):
                side = old.with_name(old.name + suffix)
                if side.exists():
                    side.replace(path.with_name(path.name + suffix))
            old.replace(path)
    return path


def patterns(pattern):
    """Le motif de fichiers donné, puis le même sous le nom précédent : les anciennes sauvegardes se remplacent aussi."""
    return dict.fromkeys((pattern, pattern.replace("manakura-", f"{NAMES[0]}-", 1)))


def glob(directory, pattern):
    return [p for one in patterns(pattern) for p in Path(directory).glob(one)]
