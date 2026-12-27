"""Stockage SQLite : copie locale du catalogue MangaCollec et données propres à l'addon."""
import json
import re
import secrets
import sqlite3
import threading
import weakref
from collections.abc import MutableMapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from pathlib import Path

from . import config, migrations

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS account (
    id INTEGER PRIMARY KEY CHECK (id = 1), username TEXT NOT NULL, hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS types (id TEXT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS kinds (id TEXT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS publishers (id TEXT PRIMARY KEY, title TEXT, closed INTEGER);
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS authors (
    id TEXT PRIMARY KEY, name TEXT, first_name TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS series (
    id TEXT PRIMARY KEY, title TEXT, type_id TEXT, adult INTEGER,
    kinds_ids TEXT, editions_count INTEGER, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, series_id TEXT, author_id TEXT, job_id TEXT
);
CREATE TABLE IF NOT EXISTS editions (
    id TEXT PRIMARY KEY, series_id TEXT, title TEXT, publisher_id TEXT,
    parent_edition_id TEXT, volumes_count INTEGER, last_volume_number INTEGER,
    commercial_stop INTEGER, not_finished INTEGER, follow_count INTEGER
);
CREATE TABLE IF NOT EXISTS volumes (
    id TEXT PRIMARY KEY, edition_id TEXT, number INTEGER, title TEXT,
    release_date TEXT, isbn TEXT, asin TEXT, image_url TEXT, nb_pages INTEGER,
    not_sold INTEGER, popularity INTEGER, first_seen TEXT
);
CREATE INDEX IF NOT EXISTS volumes_edition ON volumes(edition_id);
CREATE INDEX IF NOT EXISTS editions_series ON editions(series_id);
CREATE INDEX IF NOT EXISTS tasks_author ON tasks(author_id);

CREATE TABLE IF NOT EXISTS follows (edition_id TEXT PRIMARY KEY, following INTEGER);
CREATE TABLE IF NOT EXISTS possessions (volume_id TEXT PRIMARY KEY, created_at TEXT);
CREATE TABLE IF NOT EXISTS box_possessions (box_id TEXT PRIMARY KEY, created_at TEXT);

CREATE TABLE IF NOT EXISTS prices (
    volume_id TEXT, shop TEXT, condition TEXT, price REAL, in_stock INTEGER,
    url TEXT, status TEXT, fetched_at TEXT,
    PRIMARY KEY (volume_id, shop, condition)
);
CREATE TABLE IF NOT EXISTS shop_cache (url TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS edition_prices (edition_id TEXT PRIMARY KEY, unit_price REAL);

CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, ref_id TEXT,
    label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'a_acheter',
    priority INTEGER NOT NULL DEFAULT 2, price REAL, shop TEXT, note TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS todos_ref ON todos(kind, ref_id) WHERE ref_id IS NOT NULL;
-- Enrichissement (AniList, Wikipédia FR), mis en cache.
CREATE TABLE IF NOT EXISTS series_info (
    series_id TEXT PRIMARY KEY, anilist_id INTEGER, anilist_json TEXT, anilist_at TEXT, anilist_manual INTEGER DEFAULT 0,
    wiki_json TEXT, wiki_at TEXT
);
-- Données personnelles (jamais écrasées par une synchronisation).
CREATE TABLE IF NOT EXISTS series_personal (series_id TEXT PRIMARY KEY, rating INTEGER, note TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS volume_notes (
    volume_id TEXT PRIMARY KEY, paid_price REAL, purchase_date TEXT, shop TEXT, condition TEXT,
    special TEXT, location TEXT, note TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT, volume_id TEXT NOT NULL, borrower TEXT NOT NULL,
    lent_at TEXT NOT NULL, returned_at TEXT
);
-- Mode local : suivis et possessions propres à l'addon, appliqués par-dessus MangaCollec.
CREATE TABLE IF NOT EXISTS local_follows (edition_id TEXT PRIMARY KEY, following INTEGER NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS local_possessions (volume_id TEXT PRIMARY KEY, owned INTEGER NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS price_history (
    volume_id TEXT, shop TEXT, condition TEXT, price REAL, in_stock INTEGER, fetched_at TEXT
);
CREATE INDEX IF NOT EXISTS price_history_volume ON price_history(volume_id);
-- Historique des imports (CSV, Excel, liste d'ISBN, adoption MangaCollec…).
CREATE TABLE IF NOT EXISTS imports (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, label TEXT, at TEXT, summary TEXT);
-- Changements faits dans l'addon, à reporter sur les autres outils (propagation assistée).
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, series_id TEXT, label TEXT NOT NULL,
    detail TEXT, created_at TEXT NOT NULL, done TEXT NOT NULL DEFAULT '[]', closed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reading (edition_id TEXT PRIMARY KEY, read_upto INTEGER NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dismissed (kind TEXT, ref_id TEXT, PRIMARY KEY (kind, ref_id));
CREATE TABLE IF NOT EXISTS notified (volume_id TEXT, kind TEXT, sent_at TEXT, PRIMARY KEY (volume_id, kind));
CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT,
    mode TEXT, status TEXT, detail TEXT
);
"""

DEFAULT_SETTINGS = {
    "used_ratio": 0.55,
    # Aucun budget tant que l'utilisateur n'en a pas saisi un (jusqu'en 4.0 : 60 € fictifs
    # affichés comme un vrai budget). Lecture : `float(... or 0)` ; `budget_configured` le dit.
    "monthly_budget": None,
    "shipping_per_order": 0.0,
    "budget_strict": False,       # le plan d'achat ne dépasse jamais le budget du mois
    "budget_carry_over": False,   # le non-dépensé du mois précédent s'ajoute  # frais de port ajoutés une fois au plan d'achat
    # Autres outils de suivi où reporter les changements faits dans l'addon.
    # {query} = titre de la série ; {mangacollec} = page MangaCollec de la série si connue.
    "tools": [
        # Inactif par défaut : MangaCollec n'est qu'un outil facultatif parmi d'autres.
        {"id": "mangacollec", "name": "MangaCollec", "url": "{mangacollec}", "active": False},
        {"id": "nautiljon", "name": "Nautiljon", "url": "https://www.google.com/search?q=site%3Anautiljon.com%2Fmangas+{query}", "active": False},
        {"id": "manganews", "name": "Manga-news", "url": "https://www.google.com/search?q=site%3Amanga-news.com+{query}", "active": False},
    ],
    "notify_days_before": [7, 0],
    # Langue des résumés de séries : « fr » (défaut) ou « en ». Jamais de texte d'une autre langue.
    "content_language": "fr",
    "notify_new_volumes": True,
    "notify_new_editions": True,
    "notify_target_price": True,
    "notify_enabled": True,
    # Surveillance des prix (app/price_watch.py) : tomes à acheter et envies avec seuil, jamais la collection.
    "price_watch_enabled": True,
    "price_watch_hours": 24,      # intervalle entre deux passages
    "price_watch_count": 10,      # tomes relus par passage
    "price_cache_days": 3,        # 72 h : un prix plus récent n'est relu par aucun relevé ; plus ancien, il reste affiché
    "upcoming_days": 90,
    # Barème national de la « valeur estimée » (app/valuation.py) : prix public éditeur
    # moyen d'un tome neuf par catégorie, en euros. ESTIMATION (ordres de grandeur des prix
    # publics constatés en France, prix unique du livre), modifiable dans Réglages ;
    # voir docs/DECISIONS.md. Clés = catégories de valuation.CATEGORIES.
    "price_reference": {
        "poche": 7.50, "grand_format": 12.50, "kanzenban": 15.00, "collector": 13.50, "coffret": 8.00,
        "light_novel": 10.50, "artbook": 18.00, "manhwa": 10.95, "bd": 15.00,
    },
    # auto : boutique relevée par « Comparer les prix » (sinon simple lien).
    # preview : lecture de la page (« jsonld », « fnac », « abebooks », « vinted », vide = données produit si présentes).
    # search_url : page de recherche publique lue par le mode magasin (GET /api/shops/search,
    # app/pricing.py) ; {query} = ISBN ou texte saisi. Vide = pas de recherche directe
    # (refus constatés ci-dessous, ou page Google). robots.txt est vérifié à chaque appel.
    # Constat : Amazon (202 + vérification), Leboncoin (403) et Bazar du Manga (503) refusent les
    # requêtes automatiques (27/11/2026) ; FNAC, AbeBooks et Vinted répondent (26/12/2026).
    "shops": [
        {"id": "bdfugue", "name": "BDfugue", "condition": "neuf",
         "url": "https://www.bdfugue.com/catalogsearch/result/?q={isbn}",
         "auto": True, "preview": "jsonld", "browser_ua": False,
         "search_url": "https://www.bdfugue.com/catalogsearch/result/?q={query}"},
        {"id": "amazon", "name": "Amazon", "condition": "neuf",
         "url": "https://www.amazon.fr/s?k={isbn}", "buy_url": "https://www.amazon.fr/dp/{asin}",
         "auto": False, "preview": "", "browser_ua": False},
        {"id": "fnac", "name": "FNAC", "condition": "neuf",
         "url": "https://www.fnac.com/SearchResult/ResultList.aspx?Search={isbn}",
         "auto": True, "preview": "fnac", "browser_ua": False},
        {"id": "bazardumanga", "name": "Bazar du Manga", "condition": "neuf",
         "url": "https://www.google.com/search?q=site%3Abazardumanga.com+{isbn}",
         "auto": False, "preview": "", "browser_ua": False},
        {"id": "abebooks", "name": "AbeBooks", "condition": "occasion",
         "url": "https://www.abebooks.fr/products/isbn/{isbn}", "auto": True, "preview": "abebooks", "browser_ua": False},
        {"id": "vinted", "name": "Vinted", "condition": "occasion",
         "url": "https://www.vinted.fr/catalog?search_text={query}", "auto": True, "preview": "vinted", "browser_ua": False,
         "search_url": "https://www.vinted.fr/catalog?search_text={query}"},
        {"id": "ebay", "name": "eBay", "condition": "occasion",
         "url": "https://www.ebay.fr/sch/i.html?_nkw={isbn}", "auto": True, "preview": "ebay", "browser_ua": False},
        {"id": "leboncoin", "name": "Leboncoin", "condition": "occasion",
         "url": "https://www.leboncoin.fr/recherche?text={query}", "auto": False, "preview": "", "browser_ua": False},
        {"id": "cultura", "name": "Cultura", "condition": "neuf",
         "url": "https://www.cultura.com/search/results?search_query={isbn}", "auto": False, "preview": "", "browser_ua": False,
         "search_url": "https://www.cultura.com/search/results?search_query={query}"},
    ],
}

LOCK = threading.RLock()

# Une collection = un fichier SQLite. La collection par défaut est la base historique (config.DB_PATH) ; les
# autres sont dans DATA_DIR/collections/<id>/. Tout le code lit et écrit la collection du contexte courant.
DEFAULT = "principale"
COLLECTION = ContextVar("collection", default=DEFAULT)
# Lecteur d'une collection partagée, ou collection archivée (app/access.py) : la base refuse elle-même toute écriture.
READ_ONLY = ContextVar("read_only", default=False)
_ID = re.compile(r"[0-9a-f]{16}")


def path(collection=None):
    collection = collection or COLLECTION.get()
    if collection == DEFAULT:
        return Path(config.DB_PATH)
    if not _ID.fullmatch(collection):  # jamais de chemin construit depuis une saisie
        raise ValueError("Collection inconnue.")
    return Path(config.DATA_DIR) / "collections" / collection / "mangatrack.db"


def directory():
    """Dossier de la collection courante (couvertures, instantanés)."""
    if _is_erased(COLLECTION.get()):
        raise Replaced(ERASED)
    return Path(config.DATA_DIR) if COLLECTION.get() == DEFAULT else path().parent


@contextmanager
def use(collection):
    """Travaille sur une autre collection le temps du bloc."""
    path(collection)
    token = COLLECTION.set(collection)
    try:
        yield
    finally:
        COLLECTION.reset(token)


# Travail de fond et remplacement des fichiers (app/vault.py) s'excluent : une tâche lit, attend le réseau, puis écrit ;
# à cheval sur une restauration, elle écrirait dans la base restaurée ce qu'elle a lu de l'ancienne.
_gate = threading.Condition()
_tasks = 0
_replacing = False


@contextmanager
def working():
    """Entoure tout travail de fond, quelle que soit sa collection. Attend la fin d'un remplacement en cours."""
    global _tasks
    with _gate:
        _gate.wait_for(lambda: not _replacing)
        _tasks += 1
    token = SINCE.set(_replacements)
    try:
        yield
    finally:
        SINCE.reset(token)
        with _gate:
            _tasks -= 1


@contextmanager
def replacing():
    """Rend vrai si aucune tâche ne tourne, dans aucune collection ; aucune ne démarre alors avant la fin du bloc."""
    global _replacing
    with _gate:
        free = not (_replacing or _tasks or PerCollection.any_running())
        _replacing = _replacing or free
    try:
        yield free
    finally:
        if free:
            with _gate:
                _replacing = False
                _gate.notify_all()


# Une requête, elle, n'est pas attendue : elle retient le nombre de remplacements à son début (app/access.py). Partie
# d'une base remplacée depuis, elle ne touche plus à la nouvelle ; de même un fil qui survit à sa tâche.
SINCE = ContextVar("since", default=None)
_replacements = 0
_replaced = {}  # collection, ou REGISTRY → numéro de son dernier remplacement
REGISTRY = "comptes"


class Replaced(RuntimeError):
    """Travail commencé sur une base restaurée entre-temps : rien n'est lu ni écrit dans la nouvelle."""


ERASED = "Cette collection vient d'être supprimée."
_erased = set()


def erased(collection):
    """Son dossier vient d'être retiré (app/erase.py), sous LOCK : une requête commencée avant ne le recrée pas."""
    replaced([collection])
    _erased.add(collection)
    PerCollection.forget(collection)


def _is_erased(collection):
    """Un même identifiant peut revenir par une sauvegarde."""
    return collection in _erased and not path(collection).exists()


def begin():
    """Début d'une requête."""
    SINCE.set(_replacements)


def replaced(names):
    """Ces bases vont être remplacées, par le fil appelant, qui continue seul à y accéder. Appelé sous LOCK."""
    global _replacements
    _replacements += 1
    _replaced.update(dict.fromkeys(names, _replacements))
    if SINCE.get() is not None:
        SINCE.set(_replacements)


def refuse_replaced(name):
    since = SINCE.get()
    if _is_erased(name):
        raise Replaced(ERASED)
    if since is not None and _replaced.get(name, 0) > since:
        raise Replaced("Vos données viennent d'être restaurées pendant cette action : rechargez la page, puis recommencez.")


def spawn(target, name=None, collections=True, **kwargs):
    """Fil d'arrière-plan qui garde la collection de l'appelant (un fil nu reviendrait à celle par défaut).
    `collections=False` : ce travail ne lit ni n'écrit aucune collection, il n'empêche pas une restauration."""
    def run():
        with working() if collections else nullcontext():
            target(**kwargs)
    context = copy_context()
    thread = threading.Thread(target=lambda: context.run(run), name=name, daemon=True)
    thread.start()
    return thread


class PerCollection(MutableMapping):
    """État gardé en mémoire (tâche en cours, cache) : un dictionnaire par collection, celui du contexte courant."""

    _known = weakref.WeakValueDictionary()

    def __init__(self, **initial):
        self._initial, self._all = initial, {}
        self._known[id(self)] = self

    @classmethod
    def any_running(cls):
        """Une tâche est annoncée « en cours », dans n'importe quelle collection (tâches de app/jobs.py comprises)."""
        return any(own.get("running") is True for state in list(cls._known.values()) for own in list(state._all.values()))

    @classmethod
    def forget(cls, collection):
        for state in list(cls._known.values()):
            state._all.pop(collection, None)

    def _own(self):
        return self._all.setdefault(COLLECTION.get(), dict(self._initial))

    def __getitem__(self, key):
        return self._own()[key]

    def __setitem__(self, key, value):
        self._own()[key] = value

    def __delitem__(self, key):
        del self._own()[key]

    def __iter__(self):
        return iter(self._own())

    def __len__(self):
        return len(self._own())

    def copy(self):
        return dict(self._own())


def adopt_legacy_db(path):
    """Renomme la base de l'ancien nom du projet (mangacollec-addon.db, avec ses fichiers
    -wal et -shm) si la nouvelle n'existe pas encore : aucune donnée perdue au renommage."""
    path = Path(path)
    legacy = path.with_name(config.LEGACY_DB_NAME)
    if path.exists() or path.name == legacy.name or not legacy.exists():
        return False
    for suffix in ("-wal", "-shm"):
        side = legacy.with_name(legacy.name + suffix)
        if side.exists():
            side.replace(path.with_name(path.name + suffix))
    legacy.replace(path)
    return True


class Unavailable(sqlite3.OperationalError):
    """Base illisible ou disparue : rien n'est écrit, le fichier reste tel quel."""


def connect():
    target = path()
    collection = COLLECTION.get()
    if collection == DEFAULT:
        adopt_legacy_db(target)
    elif not target.exists() or not target.stat().st_size:
        from . import registry
        if registry.collection(collection):  # SQLite créerait une base vide à la place de celle qui manque
            raise Unavailable("Fichier de la collection absent ou vide.")
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target, timeout=30, check_same_thread=False)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
    except sqlite3.DatabaseError:
        connection.close()  # sinon le fichier abîmé reste ouvert, donc impossible à remplacer sous Windows
        raise
    return connection


_connections = {}   # collection -> connexion partagée
_generations = {}   # change à chaque nouvelle connexion : la version des données reste unique


def data_version(connection):
    """Version des données pour les ETag : collection, et nombre de lignes modifiées par sa connexion
    partagée (unique écrivain de l'application) depuis son ouverture."""
    return f"{_generations.get(COLLECTION.get(), 0)}.{connection.total_changes}"


@contextmanager
def session():
    """Connexion partagée de la collection courante, protégée par un verrou commun."""
    with LOCK:
        collection = COLLECTION.get()
        refuse_replaced(collection)
        if collection not in _connections:
            try:
                connection = connect()
                try:
                    migrations.refuse_newer(connection)
                    connection.executescript(SCHEMA)
                    migrations.apply(connection, path())
                except Exception:
                    connection.close()  # pas de connexion à moitié migrée : nouvel essai au prochain accès
                    raise
            except sqlite3.DatabaseError as error:
                raise Unavailable(str(error)) from error
            _connections[collection], _generations[collection] = connection, secrets.randbits(32)
        connection = _connections[collection]
        locked = READ_ONLY.get() and not connection.execute("PRAGMA query_only").fetchone()[0]
        if locked:
            connection.execute("PRAGMA query_only=1")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            if locked:
                connection.execute("PRAGMA query_only=0")


def close(collection):
    """Ferme la connexion d'une collection (avant de remplacer son fichier)."""
    with LOCK:
        connection = _connections.pop(collection, None)
        if connection is not None:
            connection.close()


def reset_for_tests():
    from . import registry
    with LOCK:
        for collection in list(_connections):
            close(collection)
        registry.close()


# Boutiques fermées : retirées aussi des listes déjà enregistrées (les anciens relevés restent en base).
RETIRED_SHOPS = {"decitre"}


def _complete(key, value):
    """Boutiques enregistrées avant l'ajout d'un champ (ex. buy_url) : le champ manquant
    reprend la valeur par défaut de la même boutique ; les choix enregistrés priment.
    Les boutiques de RETIRED_SHOPS disparaissent de la liste."""
    if key == "shops" and isinstance(value, list):
        defaults = {shop["id"]: shop for shop in DEFAULT_SETTINGS["shops"]}
        return [{**{k: v for k, v in defaults.get(shop.get("id"), {}).items() if k not in shop}, **shop}
                for shop in value if shop.get("id") not in RETIRED_SHOPS]
    if key == "price_reference" and isinstance(value, dict):
        # Barème partiel enregistré : les catégories absentes gardent leur valeur par défaut.
        return {**DEFAULT_SETTINGS["price_reference"], **value}
    return value


def get_setting(connection, key):
    row = connection.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return _complete(key, json.loads(row["value"])) if row else DEFAULT_SETTINGS.get(key)


def all_settings(connection):
    """Réglages complétés des valeurs par défaut, plus `budget_configured` (calculé, jamais stocké).

    Budget « configuré » = une valeur `monthly_budget` enregistrée (PUT /api/settings ne
    l'écrit que si le champ est envoyé). Base existante : la valeur par défaut de 60 € n'était
    jamais stockée, donc une base sans ligne passe à « non défini » ; une ligne présente est
    conservée telle quelle, même égale à 60, car on ne peut pas prouver qu'elle n'a pas été
    saisie (préférer garder un budget validé plutôt que l'effacer)."""
    values = dict(DEFAULT_SETTINGS)
    for row in connection.execute("SELECT key, value FROM settings"):
        if row["key"] in DEFAULT_SETTINGS:
            values[row["key"]] = _complete(row["key"], json.loads(row["value"]))
    values["budget_configured"] = values["monthly_budget"] is not None
    return values


def set_setting(connection, key, value):
    connection.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def get_meta(connection, key, default=None):
    row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(connection, key, value):
    connection.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
