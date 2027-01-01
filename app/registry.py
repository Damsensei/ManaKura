"""Comptes, collections, droits et suivis de créateurs : `DATA_DIR/comptes.db`, à côté des collections.

Une collection = un fichier SQLite (app/db.py). La base historique `manakura.db` reste à sa place : c'est
la collection par défaut, rattachée au propriétaire existant. Ici, seulement ce qui appartient à une
personne ou relie personnes et collections ; aucune donnée de collection."""
import hmac
import json
import logging
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import config, db, migrations, timeutil

log = logging.getLogger("manakura.registry")

OWNER = "proprietaire"  # compte historique : ses identifiants restent gérés par app/auth.py
FILE = "comptes.db"
ERASED = "supprimee:"  # meta : supprimee:<collection> → {at, devices} (app/erase.py)

# PRAGMA user_version = nombre d'entrées appliquées. Ajouter une entrée, ne jamais en modifier une publiée.
MIGRATIONS = ["""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
-- kind : historique (identifiants de app/auth.py), compte (serveur), local (profil d'un téléphone, sans mot de passe).
CREATE TABLE users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE, hash TEXT, kind TEXT NOT NULL DEFAULT 'compte',
    role TEXT NOT NULL DEFAULT 'membre', color TEXT, created_at TEXT NOT NULL, disabled_at TEXT,
    session_version INTEGER NOT NULL DEFAULT 0, active_collection TEXT, preferences TEXT
);
CREATE TABLE collections (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, owner_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL, archived_at TEXT, position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE members (
    collection_id TEXT NOT NULL REFERENCES collections(id), user_id TEXT NOT NULL REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('contributeur','lecteur')), added_at TEXT NOT NULL,
    PRIMARY KEY (collection_id, user_id)
);
CREATE INDEX members_user ON members(user_id);
-- Suivi de créateurs (app/creators.py). creator_key : « source:identifiant » ; sources, roles, languages, kinds : JSON.
CREATE TABLE creator_follows (
    user_id TEXT NOT NULL REFERENCES users(id), creator_key TEXT NOT NULL, name TEXT NOT NULL, sources TEXT NOT NULL,
    roles TEXT, languages TEXT, kinds TEXT, created_at TEXT NOT NULL, seeded_at TEXT, checked_at TEXT,
    PRIMARY KEY (user_id, creator_key)
);
CREATE TABLE creator_works (
    creator_key TEXT NOT NULL, work_key TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, released_on TEXT,
    language TEXT, kind TEXT, source TEXT NOT NULL, url TEXT, first_seen TEXT NOT NULL,
    PRIMARY KEY (creator_key, work_key, role)
);
-- Une nouveauté = une alerte par personne, même si plusieurs créateurs suivis y ont travaillé.
CREATE TABLE creator_alerts (
    user_id TEXT NOT NULL REFERENCES users(id), work_key TEXT NOT NULL, title TEXT NOT NULL, creators TEXT NOT NULL,
    created_at TEXT NOT NULL, read_at TEXT, sent_at TEXT, PRIMARY KEY (user_id, work_key)
);
"""]

_connection = None
_opened = None


def path():
    return Path(config.DATA_DIR) / FILE


def _open():
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target, timeout=30, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(f"{FILE} vient d'une version plus récente de ManaKura : démarrage refusé, fichier non modifié.")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            connection.executescript(f"BEGIN; {script} PRAGMA user_version={number}; COMMIT;")
        now = timeutil.now_iso()
        connection.execute("INSERT OR IGNORE INTO users(id, username, kind, role, created_at) VALUES(?,?,'historique','admin',?)",
                           (OWNER, OWNER, now))
        connection.execute("INSERT OR IGNORE INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)",
                           (db.DEFAULT, "Ma collection", OWNER, now))
        # Restaurée depuis une ancienne sauvegarde, une collection supprimée revient sans les partages d'alors.
        for collection_id, trace in _erased(connection).items():
            connection.execute("DELETE FROM members WHERE collection_id=? AND added_at<=?", (collection_id, trace["at"]))
        connection.commit()
    except BaseException:
        connection.close()
        raise
    return connection


def _erased(connection):
    return {r["key"][len(ERASED):]: json.loads(r["value"]) for r in connection.execute("SELECT key, value FROM meta WHERE key LIKE ?", (ERASED + "%",))}


def erased():
    """Collections supprimées un jour ici, restaurées depuis ou non : {identifiant: {at, devices}}."""
    with session() as connection:
        return _erased(connection)


def erased_phone(digest):
    """Ce téléphone était-il associé à une collection supprimée, et toujours absente ?"""
    return any(digest in trace["devices"] and not collection(i) for i, trace in erased().items())


@contextmanager
def session():
    """Même verrou que les collections : pas d'interblocage si les deux sont ouverts ensemble."""
    global _connection, _opened
    with db.LOCK:
        db.refuse_replaced(db.REGISTRY)
        if _connection is None or _opened != path():
            close()
            _connection, _opened = _open(), path()
        try:
            yield _connection
            _connection.commit()
        except Exception:
            _connection.rollback()
            raise


def close():
    global _connection
    if _connection is not None:
        _connection.close()
    _connection = None
    damaged.clear()  # fichiers peut-être remplacés : à revérifier


def active_collections():
    """Collections visitées par les tâches de fond : ni archivées, ni illisibles, ni celles d'un compte désactivé
    (elles reprennent à la réactivation)."""
    return [c for c in _open_ids() if readable(c)]


def _open_ids(archived=False):
    with session() as connection:
        return [r[0] for r in connection.execute(
            """SELECT c.id FROM collections c JOIN users u ON u.id=c.owner_id
               WHERE u.disabled_at IS NULL AND (? OR c.archived_at IS NULL) ORDER BY c.position, c.created_at""", (archived,))]


# ---- collection illisible ------------------------------------------------------------------------
# Une base abîmée ne doit pas couper les autres : on la saute. Seules ces erreurs-là sont écartées.
DAMAGED = (sqlite3.DatabaseError, migrations.DatabaseTooRecent)
damaged = set()  # collections illisibles au dernier passage


def mark_damaged(collection_id, error):
    if not collection(collection_id):  # supprimée pendant la lecture : rien n'est abîmé
        return
    if collection_id not in damaged:  # une ligne par panne, pas une par requête
        log.error("Collection %s illisible (%s) : ignorée, fichier non modifié", collection_id, type(error).__name__)
    damaged.add(collection_id)


def readable(collection_id):
    try:
        with db.use(collection_id), db.session() as connection:
            connection.execute("SELECT 1 FROM meta LIMIT 1").fetchone()
    except DAMAGED as error:
        mark_damaged(collection_id, error)
        return False
    damaged.discard(collection_id)
    return True


# ---- comptes et droits ---------------------------------------------------------------------------
ROLES = {"lecteur": 1, "contributeur": 2, "proprietaire": 3}
# Rôle d'un compte (users.role) → son droit dans les collections que l'administrateur lui associe.
LINKED = {"membre": "contributeur", "viewer": "lecteur"}
MAX_COLLECTIONS = 50  # par personne : chaque collection est un fichier


def get_meta(key):
    with session() as connection:
        row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(key, value):
    with session() as connection:
        connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)", (key, value))


def instance():
    """Numéro au hasard de ce serveur : il reconnaît sa propre adresse quand on lui demande de se synchroniser avec elle."""
    found = get_meta("instance")
    if not found:
        found = secrets.token_hex(8)
        set_meta("instance", found)
    return found


def members_create():
    """Un Utilisateur peut-il déposer ses propres collections ici ? Non, sauf si l'administrateur l'a permis."""
    return get_meta("members_create") == "1"


def owned_by_admin(collection_id):
    """Collection d'un administrateur, ou d'un téléphone : seuls réglages qui peuvent viser le réseau autrement."""
    if config.PHONE:
        return True
    found = collection(collection_id)
    owner = user(found["owner_id"]) if found else None
    return bool(owner) and owner["role"] == "admin"


def user(user_id):
    with session() as connection:
        row = connection.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def user_named(username):
    with session() as connection:
        row = connection.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    return dict(row) if row else None


def update_user(user_id, **values):
    """Colonnes fixées par le code appelant, jamais par une saisie."""
    with session() as connection:
        connection.execute(f"UPDATE users SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", [*values.values(), user_id])  # noqa: S608


def collection(collection_id):
    with session() as connection:
        row = connection.execute("SELECT * FROM collections WHERE id=?", (collection_id,)).fetchone()
    return dict(row) if row else None


def visible(user_id):
    """Collections ouvertes à cette personne, avec son rôle : les siennes d'abord."""
    with session() as connection:
        viewed = {r[0][len(VIEWED):] for r in connection.execute("SELECT key FROM meta WHERE key LIKE ?", (VIEWED + "%",))} if config.PHONE else ()
        return [{**dict(r), "role": "lecteur"} if r["id"] in viewed else dict(r) for r in connection.execute(
            """SELECT c.*, CASE WHEN c.owner_id=? THEN 'proprietaire' ELSE m.role END AS role,
                      EXISTS(SELECT 1 FROM members other WHERE other.collection_id=c.id) AS shared
               FROM collections c LEFT JOIN members m ON m.collection_id=c.id AND m.user_id=?
               WHERE c.owner_id=? OR m.user_id IS NOT NULL ORDER BY c.owner_id<>?, c.position, c.created_at, c.rowid""", (user_id,) * 4)]


def role_of(user_id, collection_id):
    return next((c["role"] for c in visible(user_id) if c["id"] == collection_id), None)


def current_collection(user_row):
    """Collection utilisée quand la requête n'en nomme pas : la dernière choisie si elle est encore ouverte à cette
    personne, sinon sa première non archivée."""
    found = visible(user_row["id"])
    chosen = [c for c in found if c["id"] == user_row["active_collection"]]
    return next(iter(chosen or [c for c in found if not c["archived_at"]] or found), None)


def create_collection(owner_id, name):
    collection_id = secrets.token_hex(8)
    with db.use(collection_id), db.session():
        pass  # le fichier existe avant d'être proposé
    with session() as connection:
        connection.execute("INSERT INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)",
                           (collection_id, name, owner_id, timeutil.now_iso()))
    return collection_id


def create_user(username, hash_=None, kind="compte", role="membre", color=None):
    """Compte ou profil. Un administrateur reçoit une première collection, vide ; les autres, celles qu'on leur associe."""
    user_id = secrets.token_hex(8)
    with session() as connection:
        connection.execute("INSERT INTO users(id, username, hash, kind, role, color, created_at) VALUES(?,?,?,?,?,?,?)",
                           (user_id, username, hash_, kind, role, color, timeutil.now_iso()))
    if role == "admin":
        create_collection(user_id, "Ma collection")
    return user_id


def link(user_id, owner_id, role, wanted):
    """Associe ce compte aux collections `wanted` de `owner_id`, et à elles seules ; les liens vers celles d'autres
    propriétaires ne bougent pas. → collections que ce compte n'ouvre plus."""
    with session() as connection:
        mine = {r[0] for r in connection.execute("SELECT id FROM collections WHERE owner_id=?", (owner_id,))}
        if not set(wanted) <= mine:
            raise LookupError("Collection introuvable.")
        removed = [c for c in sorted(mine - set(wanted))
                   if connection.execute("DELETE FROM members WHERE collection_id=? AND user_id=?", (c, user_id)).rowcount]
        for collection_id in wanted:
            connection.execute("""INSERT INTO members(collection_id, user_id, role, added_at) VALUES(?,?,?,?)
                                  ON CONFLICT(collection_id, user_id) DO UPDATE SET role=excluded.role""",
                               (collection_id, user_id, LINKED[role], timeutil.now_iso()))
    return removed


# ---- téléphones rattachés à un compte (app/devices.py) ---------------------------------------------------
ACCOUNT_TOKEN = "ma_"  # début du jeton d'un tel téléphone
_DEVICE, _INVITE = "appareil:", "invitation:"  # meta : empreinte du jeton → compte ; compte → {hash, expires}
VIEWED = "consultation:"  # meta, sur un téléphone : collection seulement consultée (app/link.py)


def device_account(digest):
    return get_meta(_DEVICE + digest)


def bind_device(digest, user_id):
    set_meta(_DEVICE + digest, user_id)


def account_devices(user_id):
    with session() as connection:
        return [r[0][len(_DEVICE):] for r in connection.execute("SELECT key FROM meta WHERE key LIKE ? AND value=?", (_DEVICE + "%", user_id))]


def unbind_devices(digests):
    with session() as connection:
        connection.executemany("DELETE FROM meta WHERE key=?", [(_DEVICE + d,) for d in digests])


def invite(user_id, digest=None, expires=None):
    """Une invitation par compte : la nouvelle remplace l'ancienne ; sans `digest`, elle est retirée."""
    with session() as connection:
        connection.execute("DELETE FROM meta WHERE key=?", (_INVITE + user_id,))
        if digest:
            connection.execute("INSERT INTO meta(key, value) VALUES(?,?)", (_INVITE + user_id, json.dumps({"hash": digest, "expires": expires})))


def take_invitation(digest):
    """Compte que cette invitation désigne, et elle ne servira plus ; None si aucune ne correspond. D'un seul tenant."""
    with session() as connection:
        for row in connection.execute("SELECT key, value FROM meta WHERE key LIKE ?", (_INVITE + "%",)).fetchall():
            known = json.loads(row["value"])
            late = time.time() > known["expires"]
            good = hmac.compare_digest(digest, known["hash"])
            if late or good:
                connection.execute("DELETE FROM meta WHERE key=?", (row["key"],))
            if good and not late:
                return row["key"][len(_INVITE):]
    return None


def view_only(collection_id, on):
    """Téléphone : cette collection est seulement consultée (compte Viewer sur le serveur), ou elle ne l'est plus."""
    with session() as connection:
        connection.execute("DELETE FROM meta WHERE key=?", (VIEWED + collection_id,))
        if on:
            connection.execute("INSERT INTO meta(key, value) VALUES(?, '1')", (VIEWED + collection_id,))


def set_role(user_id, role, by):
    """Nouveau rôle donné par l'administrateur `by`. Un Viewer perd partout le droit d'écrire ; un Utilisateur ne le gagne
    que dans les collections de `by` : personne n'ouvre à un tiers la collection d'un autre. L'invitation en attente,
    faite pour l'ancien rôle, tombe."""
    with session() as connection:
        if not connection.execute("UPDATE users SET role=? WHERE id=? AND role<>?", (role, user_id, role)).rowcount:
            return
        connection.execute("DELETE FROM meta WHERE key=?", (_INVITE + user_id,))
        if role == "viewer":
            connection.execute("UPDATE members SET role='lecteur' WHERE user_id=?", (user_id,))
        elif role in LINKED:
            connection.execute("""UPDATE members SET role=? WHERE user_id=?
                                  AND collection_id IN (SELECT id FROM collections WHERE owner_id=?)""", (LINKED[role], user_id, by))


def find(accept, archived=False):
    """Première collection où `accept(connexion)` est vrai, sinon None : jeton d'API, téléphone associé, adresse secrète.
    Un compte désactivé ferme aussi ces accès ; une collection illisible est sautée."""
    for collection_id in _open_ids(archived):
        try:
            with db.use(collection_id), db.session() as connection:
                if accept(connection):
                    return collection_id
        except DAMAGED as error:
            mark_damaged(collection_id, error)
        else:
            damaged.discard(collection_id)
    return None
