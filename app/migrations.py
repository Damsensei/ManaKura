"""Migrations de schéma versionnées, transactionnelles, avec sauvegarde préalable.

Le schéma de base (`db.SCHEMA`) reste en `CREATE TABLE IF NOT EXISTS` : il crée les tables
historiques. Chaque évolution ultérieure est une fonction `_vN` numérotée, appliquée une
seule fois dans l'ordre ; la version courante est dans `meta.schema_version`.

Règles : idempotente (vérifier avant ALTER), jamais de suppression de données utilisateur,
jamais renuméroter une migration publiée.
"""
import filecmp
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
from contextlib import closing, contextmanager, suppress
from pathlib import Path

from . import dbcopy, timeutil

log = logging.getLogger("mangatrack.migrations")


def _columns(connection, table):
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}  # noqa: S608 - nom interne


def _add(connection, table, column, ddl):
    if column not in _columns(connection, table):
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")  # noqa: S608 - noms internes


def _script(connection, sql):
    """Comme executescript, sans le COMMIT implicite qui romprait la transaction de migration."""
    lines = [line for line in sql.splitlines() if not line.strip().startswith("--")]
    for statement in "\n".join(lines).split(";"):
        if statement.strip():
            connection.execute(statement)


def _v1(connection):
    """Colonnes de la liste d'achats ajoutées en v1.x (anciennement db.migrate)."""
    _add(connection, "todos", "purchased_at", "TEXT")
    _add(connection, "todos", "gift", "INTEGER NOT NULL DEFAULT 1")


def _v2(connection):
    """Socle v3 : corrections manuelles verrouillées, correspondances externes, coffrets,
    exemplaires multiples, cycle de commande."""
    _script(connection, """
    -- Correction manuelle d'un champ d'une entité de source externe : prime sur la source,
    -- jamais écrasée par une synchronisation, annulable.
    CREATE TABLE IF NOT EXISTS overrides (
        entity TEXT NOT NULL, entity_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT,
        updated_at TEXT NOT NULL, PRIMARY KEY (entity, entity_id, field)
    );
    -- Identifiant interne <-> identifiant chez une source (provenance, rapprochement).
    CREATE TABLE IF NOT EXISTS external_ids (
        entity TEXT NOT NULL, entity_id TEXT NOT NULL, source TEXT NOT NULL, external_id TEXT NOT NULL,
        seen_at TEXT, PRIMARY KEY (entity, entity_id, source)
    );
    CREATE INDEX IF NOT EXISTS external_ids_lookup ON external_ids(source, external_id);
    -- Coffrets : contenu (numéros de tomes), prix, ISBN ; source MangaCollec ou locale.
    CREATE TABLE IF NOT EXISTS boxes (
        id TEXT PRIMARY KEY, edition_id TEXT, title TEXT, numbers TEXT, isbn TEXT,
        release_date TEXT, price REAL, image_url TEXT, source TEXT NOT NULL DEFAULT 'local'
    );
    -- Possession locale d'un coffret (1 possédé, 0 non possédé), prioritaire sur la source.
    CREATE TABLE IF NOT EXISTS local_box_possessions (box_id TEXT PRIMARY KEY, owned INTEGER NOT NULL, updated_at TEXT);
    -- Exemplaires physiques supplémentaires (doublons volontaires, exemplaire de lecture…).
    -- Le premier exemplaire reste décrit par volume_notes (compatibilité).
    CREATE TABLE IF NOT EXISTS copies (
        id INTEGER PRIMARY KEY AUTOINCREMENT, volume_id TEXT NOT NULL, condition TEXT, location TEXT,
        paid_price REAL, purchase_date TEXT, shop TEXT, special TEXT, note TEXT,
        status TEXT NOT NULL DEFAULT 'possede', sold_price REAL, sold_at TEXT, created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS copies_volume ON copies(volume_id);
    """)
    # Cycle d'achat : commande -> réception (idempotente) -> remboursement éventuel.
    for column, ddl in (("ordered_at", "TEXT"), ("received_at", "TEXT"), ("shipping", "REAL"),
                        ("refund", "REAL"), ("condition", "TEXT"), ("order_ref", "TEXT"),
                        ("target_price", "REAL")):
        _add(connection, "todos", column, ddl)
    # Les séries de source externe déjà connues : correspondance MangaCollec explicite.
    now = timeutil.now_iso()
    for table, entity in (("series", "series"), ("editions", "edition"), ("volumes", "volume")):
        connection.execute(
            f"""INSERT OR IGNORE INTO external_ids(entity, entity_id, source, external_id, seen_at)
                SELECT '{entity}', id, 'mangacollec', id, ? FROM {table} WHERE id NOT LIKE 'local-%'""",  # noqa: S608
            (now,))
    connection.execute(
        """INSERT OR IGNORE INTO external_ids(entity, entity_id, source, external_id, seen_at)
           SELECT 'series', series_id, 'anilist', CAST(anilist_id AS TEXT), ? FROM series_info WHERE anilist_id IS NOT NULL""",
        (now,))


def _v3(connection):
    """Connecteurs : état individuel (activation, santé) et budget multi-périodes."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS connectors (
        id TEXT PRIMARY KEY, enabled INTEGER, config TEXT,  -- NULL = automatique (actif si configuré)

        last_ok TEXT, last_error TEXT, last_error_at TEXT, updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS budgets (
        id INTEGER PRIMARY KEY AUTOINCREMENT, period TEXT NOT NULL, amount REAL NOT NULL,
        scope TEXT NOT NULL DEFAULT 'global', scope_id TEXT, label TEXT, carry_over INTEGER NOT NULL DEFAULT 0,
        strict INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
    );
    """)
    # Installation existante : on conserve le comportement actuel (MangaCollec et
    # enrichissement actifs). Installation neuve : tout reste désactivé par défaut.
    existing = connection.execute(
        "SELECT 1 FROM meta WHERE key IN ('mangacollec_user','last_collection_sync','initial_sync_done') LIMIT 1").fetchone()
    if existing:
        now = timeutil.now_iso()
        mc_disabled = connection.execute("SELECT value FROM meta WHERE key='mangacollec_disabled'").fetchone()
        enabled_mc = 0 if mc_disabled and mc_disabled[0] == "1" else 1
        for connector_id, enabled in (("mangacollec", enabled_mc), ("anilist", 1), ("wikipedia", 1),
                                      ("openlibrary", 1), ("googlebooks", 1), ("shops", 1), ("discord", 1), ("smtp", 1)):
            connection.execute("INSERT OR IGNORE INTO connectors(id, enabled, updated_at) VALUES(?,?,?)",
                               (connector_id, enabled, now))


def _v4(connection):
    """Précision de la date de sortie : 'paru' = déjà sorti, date réelle inconnue.

    Jusqu'ici, une série saisie à la main datait ses tomes parus du jour de la saisie : ils
    passaient pour des « sorties du mois » (plan, prévisionnel, alertes jour J). Les tomes
    locaux datés exactement du jour de leur création sont requalifiés."""
    _add(connection, "volumes", "date_precision", "TEXT")
    connection.execute(
        """UPDATE volumes SET date_precision='paru'
           WHERE id LIKE 'local-%' AND date_precision IS NULL AND release_date IS NOT NULL
             AND release_date = substr(first_seen, 1, 10)""")


def _v5(connection):
    """Lecture : tome par tome (date de lecture) et liste de lecture ordonnée.
    Reprise de l'existant : « lu jusqu'au tome N » devient N tomes lus, date inconnue."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS reads (volume_id TEXT PRIMARY KEY, read_at TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reading_queue (edition_id TEXT PRIMARY KEY, position INTEGER NOT NULL, added_at TEXT NOT NULL)
    """)
    connection.execute(
        """INSERT OR IGNORE INTO reads(volume_id, read_at, created_at)
           SELECT v.id, NULL, r.updated_at FROM reading r JOIN volumes v ON v.edition_id = r.edition_id
           WHERE v.number IS NOT NULL AND v.number <= r.read_upto""")


def _v6(connection):
    """Registre des dépenses (`ledger`), source unique de « payé ».

    Reprise sans double comptage : achats reçus de la liste (prix, port, remboursement),
    puis prix payés des premiers exemplaires **seulement** pour les tomes sans achat reçu
    (la réception recopiait le même prix dans volume_notes), puis exemplaires
    supplémentaires (achat, revente). Aucune donnée d'origine n'est modifiée."""
    from . import ledger
    _add(connection, "todos", "refunded_at", "TEXT")
    for column in ("paid_price REAL", "purchase_date TEXT", "shop TEXT"):
        name, ddl = column.split(" ")
        _add(connection, "local_box_possessions", name, ddl)
    _script(connection, ledger.SCHEMA)
    ledger.rebuild(connection)


def _v7(connection):
    """Précommande : statut `precommande` (commande d'un tome non paru), engagée sans être
    payée, débitée à la réception. Reprise : une commande passée avant la date de sortie
    connue du tome devient une précommande. `expected_at` = sortie attendue (information)."""
    _add(connection, "todos", "expected_at", "TEXT")
    connection.execute(
        """UPDATE todos SET status='precommande', expected_at=(SELECT release_date FROM volumes WHERE volumes.id=todos.ref_id)
           WHERE status='commande' AND kind='volume' AND EXISTS (
               SELECT 1 FROM volumes v WHERE v.id=todos.ref_id AND v.release_date IS NOT NULL
               AND COALESCE(v.date_precision, '') <> 'paru'
               AND v.release_date > COALESCE(todos.ordered_at, substr(todos.created_at, 1, 10)))""")


def _v8(connection):
    """Listes (favoris, collections personnalisées, filtres sauvegardés) et préférences
    d'interface ; priorité et favori d'une série."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS lists (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, payload TEXT,
        position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS list_items (
        list_id INTEGER NOT NULL, ref_kind TEXT NOT NULL, ref_id TEXT NOT NULL, added_at TEXT,
        PRIMARY KEY (list_id, ref_kind, ref_id)
    );
    CREATE INDEX IF NOT EXISTS list_items_ref ON list_items(ref_kind, ref_id)
    """)
    _add(connection, "series_personal", "priority", "INTEGER")
    _add(connection, "series_personal", "favorite", "INTEGER NOT NULL DEFAULT 0")


def _v9(connection):
    """Registre : chaque ligne a une date de débit. Un prix saisi sans date d'achat comptait
    dans Stats (total) mais dans aucun mois du Budget ni de l'Accueil. Reprise des lignes sans
    date (date de saisie de la source, sinon de la ligne, sinon du jour) ; montants inchangés."""
    from . import ledger
    filled = ledger.fill_missing_dates(connection)
    if filled:
        log.info("Registre : %s ligne(s) sans date de débit datée(s)", filled)


def _v10(connection):
    """Fiches Google Books mises en cache par ISBN (résumé, prix catalogue en euros) pour la
    valeur estimée (app/valuation.py). Les prix des boutiques restent dans `prices`."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS book_info (
        isbn TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT 'googlebooks', status TEXT NOT NULL,
        price REAL, currency TEXT, payload TEXT, fetched_at TEXT NOT NULL
    )
    """)


def _v11(connection):
    """Envies et démographie (4.1). `series_personal.wish` : série non possédée marquée « envie »
    (want list des Achats, sans suivi ni possession). `series.demographic` : démographie saisie
    pour une série locale (les séries de source externe passent par `overrides`) ; NULL = détection
    automatique (app/demographics.py). Ajouts de colonnes seulement : aucune donnée modifiée."""
    _add(connection, "series_personal", "wish", "INTEGER NOT NULL DEFAULT 0")
    _add(connection, "series", "demographic", "TEXT")


def _v12(connection):
    """Provenance des relevés de prix (4.1) : `prices.source` = `releve` (relevé automatique de
    l'application) ou `capture` (prix envoyé par le navigateur de l'utilisateur et confirmé,
    app/capture.py) ; NULL pour les relevés antérieurs (provenance inconnue).
    Reprise : le journal temporaire `meta.price_captures` (avant la v12) marque `capture` les
    relevés encore identiques (même tome, boutique, état, prix et date), puis il est supprimé
    (un relevé remplacé depuis par un autre n'est pas une capture). Aucun prix modifié."""
    _add(connection, "prices", "source", "TEXT")
    row = connection.execute("SELECT value FROM meta WHERE key='price_captures'").fetchone()
    if row is None:
        return
    try:
        entries = json.loads(row[0] or "[]")
    except ValueError:
        entries = []
    marked = 0
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        marked += connection.execute(
            """UPDATE prices SET source='capture' WHERE volume_id=? AND shop=? AND condition=? AND price=?
               AND fetched_at=? AND status='ok'""",
            (entry.get("volume_id"), entry.get("shop"), entry.get("condition"), entry.get("price"),
             entry.get("at"))).rowcount
    connection.execute("DELETE FROM meta WHERE key='price_captures'")
    if marked:
        log.info("Prix : %s relevé(s) repris comme captures", marked)


def _v13(connection):
    """Arbitrage des écarts entre MangaTrack et les sources synchronisées (app/sources_diff.py).
    choice : push (à reporter sur la source) | ignore ; expected : valeur MangaTrack au moment du choix (JSON)."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS source_decisions (
        source TEXT NOT NULL, kind TEXT NOT NULL, ref_id TEXT NOT NULL, choice TEXT NOT NULL,
        expected TEXT NOT NULL, decided_at TEXT NOT NULL, PRIMARY KEY (source, kind, ref_id)
    )
    """)


def _v14(connection):
    """Rapports de bug et idées (app/reports.py) : rédigés dans Paramètres › Aide et diagnostic,
    gardés pour être exportés (Markdown), envoyés par e-mail ou ouverts en ticket GitHub.
    kind : bug | idee ; status : ouvert | traite ; context : informations techniques jointes (JSON)."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS bug_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', steps TEXT NOT NULL DEFAULT '', expected TEXT NOT NULL DEFAULT '',
        context TEXT, status TEXT NOT NULL DEFAULT 'ouvert', created_at TEXT NOT NULL, updated_at TEXT
    )
    """)


def _v15(connection):
    """Prix éditeur officiels (app/bnf.py) : prix public lu dans la notice de dépôt légal de la BnF
    (zone 010 $d), par ISBN. Base fiable des prix par défaut (catalogue et valeur estimée), à la place
    des barèmes modifiables. status : ok | introuvable | erreur | refuse."""
    _script(connection, """
    CREATE TABLE IF NOT EXISTS official_prices (
        isbn TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT 'bnf', status TEXT NOT NULL,
        price REAL, currency TEXT, title TEXT, url TEXT, fetched_at TEXT NOT NULL
    )
    """)


def _v16(connection):
    """Ticket GitHub créé directement depuis un rapport (app/reports.py, audit 2026-12 lot 4) :
    adresse et numéro du ticket, pour ne jamais en créer deux pour le même rapport. Colonnes
    facultatives ajoutées ; aucune donnée existante modifiée (retour arrière : colonnes ignorées
    par une version antérieure, ou sauvegarde pre-migration-v15)."""
    present = _columns(connection, "bug_reports")
    if "issue_url" not in present:
        connection.execute("ALTER TABLE bug_reports ADD COLUMN issue_url TEXT")
    if "issue_number" not in present:
        connection.execute("ALTER TABLE bug_reports ADD COLUMN issue_number INTEGER")



def _v17(connection):
    """Comparer les prix (audit 2026-12 lot 8) : meilleure offre par boutique et par état.
    Colonnes facultatives de `prices` : port, total, vendeur, nombre d'offres (« à partir de »), vendeur
    tiers, explication du dernier essai. Liste de boutiques enregistrée : FNAC et Vinted lues, AbeBooks
    ajoutée ; « auto » (jusque-là sans effet) devient vrai pour les boutiques neuves déjà
    relevées, sauf Amazon et Cultura, qui interdisent la lecture automatique.
    Retour arrière : sauvegarde pre-migration-v16 (une version antérieure refuse cette base)."""
    present = _columns(connection, "prices")
    for name, kind in (("shipping", "REAL"), ("total", "REAL"), ("seller", "TEXT"), ("offers", "INTEGER"),
                       ("marketplace", "INTEGER"), ("detail", "TEXT")):
        if name not in present:
            connection.execute(f"ALTER TABLE prices ADD COLUMN {name} {kind}")
    row = connection.execute("SELECT value FROM settings WHERE key='shops'").fetchone()
    if not row or connection.execute("SELECT 1 FROM meta WHERE key='shops_v17'").fetchone():
        return
    from .db import DEFAULT_SETTINGS  # import local : db dépend de ce module
    saved = json.loads(row["value"])
    if not isinstance(saved, list):
        return
    for shop in saved:
        host = shop.get("url", "")
        if shop.get("id") in ("fnac", "vinted"):
            shop.update(auto=True, preview=shop["id"])
        elif shop.get("condition") == "neuf" and shop.get("id") not in ("amazon", "cultura") and "google." not in host and "mangacollec.com" not in host:
            shop["auto"] = True
    if not any(shop.get("id") == "abebooks" for shop in saved):
        saved.append(next(dict(s) for s in DEFAULT_SETTINGS["shops"] if s["id"] == "abebooks"))
    connection.execute("UPDATE settings SET value=? WHERE key='shops'", (json.dumps(saved, ensure_ascii=False),))
    connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('shops_v17', '1')")


def _v18(connection):
    """Rééditions (audit 2026-12 lot 9, app/new_editions.py) : éditions apparues dans le catalogue pour
    une série déjà lue. Table ajoutée, aucune donnée existante modifiée. Retour arrière : sauvegarde
    pre-migration-v17 (une version antérieure refuse cette base)."""
    connection.execute("""CREATE TABLE IF NOT EXISTS new_editions (
        edition_id TEXT PRIMARY KEY, series_id TEXT NOT NULL, found_at TEXT NOT NULL,
        dismissed INTEGER NOT NULL DEFAULT 0)""")


def _v19(connection):
    """Surveillance des prix d'occasion : `series_personal.used_target` (seuil d'alerte par tome d'une série en
    envie) et boutique eBay ajoutée à une liste enregistrée. Rien n'est supprimé. Retour arrière : sauvegarde
    pre-migration-v18 (une version antérieure refuse cette base)."""
    _add(connection, "series_personal", "used_target", "REAL")
    row = connection.execute("SELECT value FROM settings WHERE key='shops'").fetchone()
    if not row or connection.execute("SELECT 1 FROM meta WHERE key='shops_v19'").fetchone():
        return
    from .db import DEFAULT_SETTINGS  # import local : db dépend de ce module
    saved = json.loads(row["value"])
    if isinstance(saved, list) and not any(shop.get("id") == "ebay" for shop in saved):
        saved.append(next(dict(s) for s in DEFAULT_SETTINGS["shops"] if s["id"] == "ebay"))
        connection.execute("UPDATE settings SET value=? WHERE key='shops'", (json.dumps(saved, ensure_ascii=False),))
    connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('shops_v19', '1')")


def _v20(connection):
    """Cache des prix : date et résultat du dernier essai quand il a échoué et que l'ancien prix est gardé
    (`prices.tried_at`, `tried_status`), pour ne pas relire la boutique à chaque fois. Colonnes facultatives,
    aucune donnée modifiée. Retour arrière : sauvegarde pre-migration-v19."""
    _add(connection, "prices", "tried_at", "TEXT")
    _add(connection, "prices", "tried_status", "TEXT")


# Tables numérotées automatiquement : le même numéro désigne autre chose sur un autre appareil.
UID_TABLES = ("todos", "loans", "copies", "budgets", "lists", "ledger", "outbox")


def _v21(connection):
    """Synchronisation avec l'application Android : `uid` stable sur les lignes numérotées (posé par un
    déclencheur, le code existant n'a rien à fournir), téléphones associés (`devices`, côté serveur), dernier
    état commun et écarts à arbitrer (`sync_base`, `sync_conflicts`, côté téléphone). Ajouts seulement.
    Retour arrière : sauvegarde pre-migration-v20."""
    for table in UID_TABLES:
        _add(connection, table, "uid", "TEXT")
        connection.execute(f"UPDATE {table} SET uid=lower(hex(randomblob(16))) WHERE uid IS NULL")  # noqa: S608
        connection.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {table}_uid ON {table}(uid)")
        connection.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_uid_new AFTER INSERT ON {table} WHEN NEW.uid IS NULL
            BEGIN UPDATE {table} SET uid=lower(hex(randomblob(16))) WHERE rowid=NEW.rowid; END""")  # noqa: S608
    _script(connection, """
    CREATE TABLE IF NOT EXISTS devices (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL, created_at TEXT NOT NULL,
        last_seen TEXT, version TEXT, snapshot_day TEXT
    );
    CREATE TABLE IF NOT EXISTS sync_base (
        tbl TEXT NOT NULL, key TEXT NOT NULL, hash TEXT NOT NULL, content TEXT, PRIMARY KEY (tbl, key)
    ) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS sync_conflicts (
        tbl TEXT NOT NULL, key TEXT NOT NULL, fields TEXT NOT NULL, mine TEXT, theirs TEXT, merged TEXT,
        found_at TEXT NOT NULL, PRIMARY KEY (tbl, key)
    );
    """)


def adopt_sales(connection):
    """Exemplaire « vendu » sans vente enregistrée (avant la v22, sauvegarde ou fichier importé) : la vente est
    créée avec le montant et la date déjà connus ; un prix inconnu reste vide. L'identifiant se déduit de celui
    de l'exemplaire : un téléphone et son serveur créent la même vente, pas deux."""
    return connection.execute("""INSERT INTO sales(uid, copy_uid, volume_id, price, fees, sold_at, created_at, previous_status)
        SELECT 'reprise-' || c.uid || COALESCE('-' || (SELECT NULLIF(COUNT(*), 0) FROM sales s WHERE s.copy_uid=c.uid), ''),
               c.uid, c.volume_id, c.sold_price, 0, c.sold_at, COALESCE(c.sold_at, c.created_at), 'possede'
        FROM copies c WHERE c.status='vendu'
          AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.copy_uid=c.uid AND s.cancelled_at IS NULL)""").rowcount


def _v22(connection):
    """Vente des doubles (app/sales.py) : prix souhaité et canal d'un exemplaire en vente, exemplaire prêté
    (`loans.copy_uid`, vide = premier exemplaire), table `sales` avec une seule vente valable par exemplaire.
    Les ventes déjà notées sur les exemplaires y sont reprises ; ni inventaire ni registre ne changent.
    Retour arrière : sauvegarde pre-migration-v21 (une version antérieure refuse cette base)."""
    _add(connection, "copies", "asking_price", "REAL")
    _add(connection, "copies", "channel", "TEXT")
    _add(connection, "loans", "copy_uid", "TEXT")
    _script(connection, """
    CREATE TABLE IF NOT EXISTS sales (
        uid TEXT PRIMARY KEY, copy_uid TEXT NOT NULL, volume_id TEXT NOT NULL, price REAL, fees REAL NOT NULL DEFAULT 0,
        channel TEXT, sold_at TEXT, request_id TEXT, created_at TEXT NOT NULL, cancelled_at TEXT, previous_status TEXT
    );
    CREATE UNIQUE INDEX IF NOT EXISTS sales_active ON sales(copy_uid) WHERE cancelled_at IS NULL;
    CREATE UNIQUE INDEX IF NOT EXISTS sales_request ON sales(request_id, copy_uid) WHERE request_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS sales_volume ON sales(volume_id);
    """)
    adopt_sales(connection)


MIGRATIONS = [(1, _v1), (2, _v2), (3, _v3), (4, _v4), (5, _v5), (6, _v6), (7, _v7), (8, _v8), (9, _v9), (10, _v10),
              (11, _v11), (12, _v12), (13, _v13), (14, _v14), (15, _v15), (16, _v16), (17, _v17), (18, _v18), (19, _v19), (20, _v20),
              (21, _v21), (22, _v22)]
LATEST = MIGRATIONS[-1][0]


def current_version(connection):
    row = connection.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else 0


class DatabaseTooRecent(RuntimeError):
    """Base écrite par une version plus récente de l'application."""


def refuse_newer(connection):
    """À appeler avant toute écriture : un code ancien sur un schéma plus récent pourrait perdre
    des données sans le dire. La base n'est pas modifiée."""
    try:
        version = current_version(connection)
    except sqlite3.OperationalError:
        return  # base neuve : pas encore de table meta
    if version > LATEST:
        message = (f"Base en version {version}, application limitée à la version {LATEST} : démarrage refusé, base non "
                   "modifiée. Redéployez la version récente de MangaTrack, ou restaurez la sauvegarde "
                   f"pre-migration-v{LATEST}-*.db (procédure : docs/DATA-MODEL.md).")
        log.critical(message)
        raise DatabaseTooRecent(message)


def inventory(connection):
    """Nombre de lignes par table : comparaison avant/après migration ou restauration."""
    tables = [r[0] for r in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}  # noqa: S608


def _has_user_data(connection):
    for table in ("possessions", "local_possessions", "local_follows", "todos", "volume_notes", "series"):
        try:
            if connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():  # noqa: S608
                return True
        except sqlite3.OperationalError:
            continue
    return False


def _backup_directory(db_path):
    """BACKUP_DIR (volume distinct de la base : la sauvegarde survit à la perte du volume de
    données) s'il est configuré et accessible en écriture ; sinon DATA_DIR/backups. Sauvegarde de nuit chiffrée : à côté
    de la base aussi. Cette copie doit rester lisible par l'ancienne version, et rien ne l'est plus dans BACKUP_DIR."""
    local = Path(db_path).parent / "backups"
    configured = os.getenv("BACKUP_DIR")
    if not configured or _encrypted_nights():
        return local
    directory = Path(configured)
    if directory.is_dir() and os.access(directory, os.W_OK):
        return directory
    log.warning("BACKUP_DIR %s absent ou non inscriptible : sauvegarde avant migration dans %s", directory, local)
    return local


def _encrypted_nights():
    """Phrase secrète définie (vault.night_lock), ou impossible à savoir. Lu sans passer par le registre : une migration
    ne doit pas en déclencher une autre."""
    from . import config
    path = Path(config.DATA_DIR) / "comptes.db"
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=5)) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                return False
            return bool(connection.execute("SELECT 1 FROM meta WHERE key='nightly_lock' AND value!=''").fetchone())
    except sqlite3.Error:
        return True


# Dossier de travail d'une copie d'avant migration : la base y passe avec ses secrets, avant d'en être débarrassée.
_STAGING = re.compile(r"copie-[a-z0-9_]{8}")  # nom donné par tempfile
_STAGING_LOCK = "verrou.db"
_STAGING_FILES = {_STAGING_LOCK, "copy.db", *(f"{name}-{suffix}" for name in (_STAGING_LOCK, "copy.db") for suffix in ("journal", "wal", "shm"))}
_STAGING_AGE = 3600  # sans verrou (version antérieure, ou arrêt juste après la création) : une heure sans changement


def _lock(path, create=False):
    """Verrou SQLite, valable entre processus sur tous les systèmes et levé par leur arrêt, même brutal."""
    connection = sqlite3.connect(f"{Path(path).absolute().as_uri()}?mode={'rwc' if create else 'rw'}", uri=True, timeout=0, isolation_level=None)
    try:
        connection.execute("BEGIN EXCLUSIVE")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


@contextmanager
def _staging(directory):
    with tempfile.TemporaryDirectory(dir=directory, prefix="copie-") as folder:
        with closing(_lock(Path(folder) / _STAGING_LOCK, create=True)):
            yield Path(folder)


def _abandoned(folder):
    """Dossier de travail laissé par un arrêt brutal : nom et contenu exacts, et plus aucun processus dessus."""
    status = folder.lstat()
    if not _STAGING.fullmatch(folder.name) or not stat.S_ISDIR(status.st_mode) or getattr(status, "st_reparse_tag", 0):
        return False  # autre chose, ou un lien vers un autre dossier
    names = {f.name for f in folder.iterdir()}
    if not names <= _STAGING_FILES:
        return False
    if _STAGING_LOCK not in names:
        return time.time() - max(f.lstat().st_mtime for f in (folder, *folder.iterdir())) > _STAGING_AGE
    try:
        _lock(folder / _STAGING_LOCK).close()
    except sqlite3.Error:
        return False
    return True


def sweep(directory):
    """Efface ces dossiers au démarrage suivant. Un échec n'empêche jamais d'ouvrir la base."""
    for folder in Path(directory).glob("copie-*"):
        try:
            if _abandoned(folder):
                shutil.rmtree(folder)
                log.info("Copie interrompue effacée : %s", folder)
        except OSError:
            log.warning("Copie interrompue impossible à effacer : %s", folder, exc_info=True)


def unfinished(db_path):
    """Base restée à un schéma antérieur (migration en échec), ou illisible : ses copies d'avant migration sont précieuses."""
    if not Path(db_path).is_file():
        return False
    try:
        with closing(sqlite3.connect(f"{Path(db_path).absolute().as_uri()}?mode=ro", uri=True)) as connection:
            return current_version(connection) < LATEST
    except sqlite3.Error:
        return True


def backup_before(connection, db_path, version):
    """Copie cohérente de la base avant migration (rollback = restaurer ce fichier), sans secrets
    (décision D3) : préparée à côté de la base, puis seulement déposée dans le dossier de sauvegarde."""
    if not db_path or str(db_path) == ":memory:":
        return None
    from . import db  # import tardif : db dépend de ce module
    # Dossier commun à toutes les collections : leur identifiant est dans le nom, et chacune purge les siennes.
    # Base inchangée depuis la dernière copie (migration en échec à chaque démarrage) : cette copie-là sert encore.
    collection, stamp = db.COLLECTION.get(), timeutil.now().strftime("%Y%m%d-%H%M%S")
    connection.commit()
    directory = _backup_directory(db_path)
    local = Path(db_path).parent / "backups"
    for candidate in dict.fromkeys((directory, local)):
        target = dbcopy.pre_migration_target(candidate, version, stamp, collection)
        partial = target.with_suffix(".part")  # tronquée par un arrêt brutal, elle ne doit pas passer pour une bonne copie
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            with _staging(Path(db_path).parent) as staging:
                prepared = staging / "copy.db"
                dbcopy.copy(connection, prepared)
                dbcopy.strip_secrets(prepared)
                last = next((path for *_, schema, path in reversed(dbcopy.pre_migration_copies(candidate, collection)) if schema == version), None)
                if last and filecmp.cmp(prepared, last, shallow=False):
                    return last
                shutil.copyfile(prepared, partial)
                partial.replace(target)
        except (OSError, sqlite3.Error):
            with suppress(OSError):
                partial.unlink(missing_ok=True)
            if candidate == local:
                raise
            log.warning("Sauvegarde avant migration impossible dans %s : repli sur %s", candidate, local, exc_info=True)
            continue
        try:
            dbcopy.purge_pre_migration(candidate, collection, unfinished=True)
        except OSError:  # la sauvegarde est faite : une purge en échec ne bloque pas la migration
            log.warning("Purge des sauvegardes d'avant migration impossible dans %s", candidate, exc_info=True)
        return target
    return None


def apply(connection, db_path=None):
    """Applique les migrations manquantes, chacune dans une transaction. Retourne le rapport."""
    if db_path and str(db_path) != ":memory:":
        sweep(Path(db_path).parent)
    version = current_version(connection)
    if version >= LATEST:
        return {"from": version, "to": version, "applied": [], "backup": None}
    backup = None
    if version > 0 or _has_user_data(connection):
        backup = backup_before(connection, db_path, version)
        if backup:
            log.info("Sauvegarde avant migration : %s", backup)
    applied = []
    connection.commit()
    for number, function in MIGRATIONS:
        if number <= version:
            continue
        try:
            connection.execute("SAVEPOINT migration")
            function(connection)
            connection.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(number),))
            connection.execute("RELEASE SAVEPOINT migration")
            connection.commit()
            applied.append(number)
        except Exception:
            connection.execute("ROLLBACK TO SAVEPOINT migration")
            connection.execute("RELEASE SAVEPOINT migration")
            connection.commit()
            log.exception("Migration v%s en échec : base laissée en v%s", number, applied[-1] if applied else version)
            raise
    return {"from": version, "to": applied[-1] if applied else version, "applied": applied,
            "backup": str(backup) if backup else None}
