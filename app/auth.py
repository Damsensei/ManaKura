"""Connexion par mot de passe : hachage scrypt, cookie signé HMAC, limitation des essais.

Sessions révocables : le cookie porte la version de session (`meta.session_version`) en
vigueur à son émission. La déconnexion et le changement de mot de passe incrémentent cette
version : tout cookie antérieur, même rejoué avant son expiration, est refusé (401).

Le compte historique garde ses identifiants et ses cookies : ils vivent dans la collection par défaut (`_home`).
Les autres comptes sont dans `comptes.db` (app/registry.py) ; leur cookie porte en plus leur identifiant."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager

from fastapi import HTTPException, Request

from . import config, db, dbcopy, registry, timeutil

COOKIE = "mca_session"
PHONE_USER = "telephone"  # session de l'application Android, sans mot de passe (app/phone.py)
# Jeton d'API personnel : lecture seule, et seulement ces adresses. Liste fermée : une nouvelle route
# n'est jamais ouverte par oubli (exports, sauvegardes, diagnostic, adresses secrètes et appels réseau exclus).
TOKEN_PATHS = re.compile(r"/api/(data|todos|stats|wishlist|ledger|valuation|budget/overview|reading|isbn/[^/]+|volumes/[^/]+/prices)")
MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
_failures = defaultdict(deque)
# Limite par compte, pour un navigateur qui ne s'y est jamais connecté : elle tient même si l'adresse est falsifiée.
KNOWN = "mca_connu"
KNOWN_SECONDS = 365 * 86400
FREE_TRIES = 10
MAX_WAIT = 60
MAX_ACCOUNTS = 5000
_accounts = {}  # empreinte du nom → [essais erronés, heure du dernier]
_accounts_lock = threading.Lock()


@contextmanager
def _home():
    """Base du compte historique, quelle que soit la collection de la requête."""
    with db.use(db.DEFAULT), db.session() as connection:
        yield connection


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return base64.b64encode(salt).decode() + ":" + base64.b64encode(digest).decode()


def credentials():
    """(utilisateur, hachage, source) : secret monté prioritaire, sinon compte de l'assistant, sinon None."""
    if config.PHONE:
        return PHONE_USER, "", "telephone"  # hachage vide : aucune connexion par mot de passe possible
    if config.ADMIN_HASH:
        return config.ADMIN_USER, config.ADMIN_HASH, "secret"
    with _home() as connection:
        row = connection.execute("SELECT username, hash FROM account WHERE id=1").fetchone()
    return (row["username"], row["hash"], "assistant") if row else None


def setup_needed():
    return credentials() is None


def create_account(username, password):
    """Crée le compte unique ; False si un compte existe déjà (premier arrivé seulement)."""
    with _home() as connection:
        cursor = connection.execute("INSERT OR IGNORE INTO account VALUES(1, ?, ?, ?)",
                                    (username, hash_password(password), timeutil.now_iso()))
        return cursor.rowcount == 1


def change_password(password):
    with _home() as connection:
        connection.execute("UPDATE account SET hash=? WHERE id=1", (hash_password(password),))
    revoke_sessions()


def change_own_password(user_id, current, new):
    """Compte ajouté : nouveau cookie (les autres sessions sont fermées), ou None si `current` est faux."""
    if not _matches(current, registry.user(user_id)["hash"]):
        return None
    registry.update_user(user_id, hash=hash_password(new))
    revoke_sessions(user_id)
    row = registry.user(user_id)
    return issue(row["username"], row)


def with_session(response, cookie):
    response.set_cookie(COOKIE, cookie, max_age=config.SESSION_HOURS * 3600, httponly=True,
                        secure=config.COOKIE_SECURE, samesite="strict")
    return response


def session_version():
    with _home() as connection:
        return int(db.get_meta(connection, "session_version", "0") or 0)


def revoke_sessions(user_id=registry.OWNER):
    """Invalide tous les cookies émis jusqu'ici pour ce compte (déconnexion partout)."""
    if user_id != registry.OWNER:
        with registry.session() as connection:
            connection.execute("UPDATE users SET session_version=session_version+1 WHERE id=?", (user_id,))
        return registry.user(user_id)["session_version"]
    with _home() as connection:
        current = int(db.get_meta(connection, "session_version", "0") or 0)
        db.set_meta(connection, "session_version", str(current + 1))
    return current + 1


def revoke_accesses(user_id=registry.OWNER):
    """Ferme ce qui s'ouvre sans mot de passe dans les collections de ce compte, archivées comprises : jeton d'API,
    adresses du calendrier, de la liste cadeaux et de la vitrine, téléphones associés. → nombres, et collections illisibles non traitées."""
    from . import devices  # devices importe ce module
    count = {"api_token": 0, "calendar": 0, "gift": 0, "showcase": 0, "devices": 0, "unreadable": 0}
    for collection in registry.visible(user_id):
        if collection["role"] != "proprietaire":
            continue
        devices.forget_code(collection["id"])
        try:
            with db.use(collection["id"]), db.session() as connection:
                for name, key in (("api_token", "api_token"), ("calendar", "calendar_token"), ("gift", "gift_token"),
                                  ("showcase", "showcase_token")):
                    count[name] += connection.execute("DELETE FROM meta WHERE key=?", (key,)).rowcount
                count["devices"] += connection.execute("DELETE FROM devices").rowcount
        except registry.DAMAGED as error:
            registry.mark_damaged(collection["id"], error)
            count["unreadable"] += 1
    count["devices"] += devices.forget_account(user_id)
    return count


def ensure_session_secret():
    """Sans secret monté, la clé de session est générée une fois et gardée dans le volume de données.

    Base restaurée depuis une copie sans secrets : la version de session repart de l'heure courante.
    Sans cela, avec une clé montée par le déploiement (donc inchangée), un cookie révoqué avant la
    restauration redeviendrait valide."""
    with _home() as connection:
        if db.get_meta(connection, dbcopy.RESTORED_MARK):
            db.set_meta(connection, "session_version", str(int(time.time())))
            connection.execute("DELETE FROM meta WHERE key=?", (dbcopy.RESTORED_MARK,))
    if config.SESSION_SECRET:
        return
    with _home() as connection:
        value = db.get_meta(connection, "session_secret")
        if not value:
            value = secrets.token_urlsafe(48)
            db.set_meta(connection, "session_secret", value)
    config.SESSION_SECRET = value


def verify_password(username, password, stored=None):
    if stored is None:
        found = credentials()
        if not found:
            return False
        expected_user, stored = found[0], found[1]
    else:
        expected_user = config.ADMIN_USER
    # Comparaison complète des deux champs pour un temps constant.
    return hmac.compare_digest(username.encode(), expected_user.encode()) & _matches(password, stored)


def _matches(password, stored):
    try:
        salt_text, digest_text = stored.split(":")
        salt, expected = base64.b64decode(salt_text), base64.b64decode(digest_text)
    except ValueError:
        return False
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1), expected)


def _sign(data):
    return hmac.new(config.SESSION_SECRET.encode(), data, hashlib.sha256).digest()


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


_NO_ACCOUNT = hash_password(secrets.token_hex(16))


def check(username, password):
    """(nom, ligne du compte ajouté ou None pour le compte historique), ou None. Compte historique d'abord, puis comptes
    ajoutés ; un nom inconnu coûte autant de calcul qu'un mauvais mot de passe."""
    if verify_password(username, password):
        return username, None
    row = registry.user_named(username)
    known = bool(row and row["kind"] == "compte" and row["hash"] and not row["disabled_at"])
    good = _matches(password, row["hash"] if known else _NO_ACCOUNT)
    return (row["username"], row) if known and good else None


def login(username, password):
    """Cookie de session, ou None."""
    found = check(username, password)
    return issue(*found) if found else None


def attempt(username, password, address, known=None):
    """`check` avec les limites d'essais, communes au site et aux appareils. `known` : navigateur déjà reconnu."""
    source = known or address
    if throttled(source):
        raise HTTPException(status_code=429, detail="Trop d'essais : réessayer dans 15 minutes.")
    wait = 0 if known else reserve_try(username)
    if wait:
        raise HTTPException(status_code=429, detail=f"Trop d'essais pour ce nom : réessayez dans {wait} s.", headers={"Retry-After": str(wait)})
    found = check(username, password)
    if not found:
        record_failure(source)
        raise HTTPException(status_code=401, detail="Identifiants incorrects.")
    clear_failures(source)
    if not known:
        clear_tries(username)
    return found


def issue(username, account=None):
    """`account` : ligne d'un compte ajouté ; absent, compte historique (forme du cookie inchangée)."""
    values = {"u": username, "exp": int(time.time()) + config.SESSION_HOURS * 3600}
    values.update({"id": account["id"], "v": account["session_version"]} if account else {"v": session_version()})
    payload = json.dumps(values).encode()
    return _b64(payload) + "." + _b64(_sign(payload))


def identify(token):
    """Personne connectée : {id, username, role, kind}, ou None."""
    if not token or "." not in token or not config.SESSION_SECRET:
        return None
    try:
        payload_text, signature_text = token.split(".", 1)
        payload = _unb64(payload_text)
        if not hmac.compare_digest(_sign(payload), _unb64(signature_text)):
            return None
        data = json.loads(payload)
    except (ValueError, json.JSONDecodeError):
        return None
    if data.get("exp", 0) < time.time():
        return None
    if data.get("id"):
        row = registry.user(data["id"])
        if not row or row["kind"] != "compte" or row["disabled_at"] or data.get("v") != row["session_version"]:
            return None
        return public_user(row)
    found = credentials()
    if not found or data.get("u") != found[0]:
        return None
    if data.get("v", 0) != session_version():  # session révoquée (déconnexion, mot de passe changé)
        return None
    if config.PHONE:  # profil ouvert sur ce téléphone : un choix d'affichage, pas une authentification
        row = registry.user(registry.get_meta("profile") or registry.OWNER)
        return public_user(row if row and not row["disabled_at"] else registry.user(registry.OWNER))
    return public_user(registry.user(registry.OWNER))


def public_user(row):
    """Le nom du compte historique est celui de ses identifiants, sauf sur un téléphone (profil renommable)."""
    name = row["username"]
    if row["id"] == registry.OWNER:
        found = None if config.PHONE else credentials()
        name = found[0] if found else "Moi" if name == registry.OWNER else name
    return {"id": row["id"], "username": name, "role": row["role"], "kind": row["kind"]}


def read(token):
    """Nom porté par un cookie valide, sinon None."""
    found = identify(token)
    return (PHONE_USER if config.PHONE else found["username"]) if found else None


def _token_record():
    with db.session() as connection:
        try:
            return json.loads(db.get_meta(connection, "api_token") or "{}")
        except json.JSONDecodeError:
            return {}


def create_token():
    """Jeton aléatoire (256 bits), renvoyé une seule fois : la base ne garde que son empreinte. Vu sa
    longueur, une empreinte simple suffit et les essais n'ont pas besoin d'être limités."""
    token = "mt_" + secrets.token_urlsafe(32)
    with db.session() as connection:
        db.set_meta(connection, "api_token", json.dumps({"hash": hashlib.sha256(token.encode()).hexdigest(),
                                                         "created_at": timeutil.now_iso()}))
    return token


def revoke_token():
    with db.session() as connection:
        connection.execute("DELETE FROM meta WHERE key='api_token'")


def token_created():
    return _token_record().get("created_at")


def token_collection(token):
    """Collection ouverte par ce jeton d'API (un jeton = une collection), ou None."""
    digest = hashlib.sha256(token.encode()).hexdigest()

    def accept(connection):
        try:
            expected = json.loads(db.get_meta(connection, "api_token") or "{}").get("hash")
        except json.JSONDecodeError:
            return False
        return bool(expected) and hmac.compare_digest(digest, expected)
    return registry.find(accept)


def current_user(request: Request):
    """{id, username, role, kind} de la session, ou None (sans session, ou jeton d'API)."""
    if not hasattr(request.state, "user"):
        request.state.user = identify(request.cookies.get(COOKIE))
    return request.state.user


def collection_role(user_id, collection_id):
    """« proprietaire », « contributeur », « lecteur », ou None : aucun droit."""
    return registry.role_of(user_id, collection_id)


def require_user(request: Request):
    """Dépendance FastAPI : refuse (401) toute requête sans session valide ni jeton d'API valide. Les droits sur la
    collection sont vérifiés avant, pour toutes les routes, par app/access.py."""
    user = (current_user(request) or {}).get("username")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if not user and scheme.lower() == "bearer":
        if not token_collection(token.strip()):
            raise HTTPException(status_code=401, detail="Jeton d'API inconnu ou révoqué.")
        if request.method != "GET" or not TOKEN_PATHS.fullmatch(request.scope["path"]):
            raise HTTPException(status_code=403, detail="Ce jeton d'API ne donne pas accès à cette adresse (lecture seule).")
        return "jeton-api"
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def throttled(client):
    attempts = _failures[client]
    while attempts and attempts[0] < time.time() - WINDOW_SECONDS:
        attempts.popleft()
    return len(attempts) >= MAX_FAILURES


def record_failure(client):
    _failures[client].append(time.time())


def clear_failures(client):
    _failures.pop(client, None)


def _account_key(username):
    return _b64(_sign(b"compte:" + username.strip().casefold().encode()))


def remember(response, username):
    """Navigateur connu de ce compte : ses essais sont comptés à part, l'acharnement d'un inconnu ne le gêne pas.
    Ce cookie n'ouvre rien, et sa signature ne peut pas servir de session."""
    payload = json.dumps({"n": secrets.token_urlsafe(12), "c": _account_key(username), "exp": int(time.time()) + KNOWN_SECONDS}).encode()
    response.set_cookie(KNOWN, _b64(payload) + "." + _b64(_sign(b"connu:" + payload)), max_age=KNOWN_SECONDS, httponly=True,
                        secure=config.COOKIE_SECURE, samesite="strict", path="/api/login")
    return response


def known_browser(token, username):
    """Clé de comptage de ce navigateur s'il s'est déjà connecté à ce compte, sinon None."""
    try:
        payload_text, signature_text = (token or "").split(".", 1)
        payload = _unb64(payload_text)
        if not hmac.compare_digest(_sign(b"connu:" + payload), _unb64(signature_text)):
            return None
        data = json.loads(payload)
    except ValueError:
        return None
    return f"navigateur:{data['n']}" if data["c"] == _account_key(username) and data["exp"] > time.time() else None


def reserve_try(username):
    """Secondes à attendre avant qu'un essai soit examiné pour ce compte ; 0 : essai accepté et déjà compté comme
    erroné, pour que des demandes simultanées ne passent pas ensemble. Dix essais libres, puis 1, 2, 4… 60 secondes
    entre deux. Un essai refusé n'allonge rien. Un nom inconnu se comporte de même."""
    key, now = _account_key(username), time.time()
    with _accounts_lock:
        count, last = _accounts.get(key, (0, 0))
        if now - last > WINDOW_SECONDS:
            count = 0
        wait = min(2 ** min(count - FREE_TRIES, 10), MAX_WAIT) if count >= FREE_TRIES else 0
        left = last + wait - now
        if left > 0:
            return max(1, round(left))
        _accounts[key] = [count + 1, now]
        if len(_accounts) > MAX_ACCOUNTS:  # noms inventés en masse : les moins essayés partent, pas le compte visé
            for old, _ in sorted(_accounts.items(), key=lambda x: (now - x[1][1] <= WINDOW_SECONDS, x[1]))[:MAX_ACCOUNTS // 5]:
                del _accounts[old]
    return 0


def clear_tries(username):
    with _accounts_lock:
        _accounts.pop(_account_key(username), None)
