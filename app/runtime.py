"""Valeurs effectives : l'environnement (ou un fichier secret) est prioritaire,
sinon la valeur saisie dans l'assistant de première installation ou les Paramètres.

`SECRETS` est la **table déclarative unique des secrets** (audit 2026-12, lot 4) : elle est lue
par `backup` (copies sans secrets), par `/api/status` (état « configuré / imposé
par le déploiement », jamais la valeur) et par la saisie de Paramètres › Services connectés.
Tout nouveau secret s'ajoute ici, et nulle part ailleurs."""
import json

from . import config, db

# clé meta → env : attribut de config prioritaire (déploiement) ; label : affiché à l'utilisateur ;
# editable : saisissable dans Paramètres ; retired : plus lu, gardé pour être retiré des copies.
SECRETS = {
    "discord_webhook": {"env": "DISCORD_WEBHOOK_URL", "label": "Webhook Discord", "editable": True},
    "google_books_api_key": {"env": "GOOGLE_BOOKS_API_KEY", "label": "Clé API Google Books", "editable": True},
    "github_token": {"env": "GITHUB_TOKEN", "label": "Jeton GitHub (tickets)", "editable": True},
    "smtp_password": {"env": "SMTP_PASSWORD", "label": "Mot de passe e-mail (SMTP)", "editable": True},
    "ebay_client_id": {"env": "EBAY_CLIENT_ID", "label": "Identifiant eBay (App ID)", "editable": True},
    "ebay_client_secret": {"env": "EBAY_CLIENT_SECRET", "label": "Secret eBay (Cert ID)", "editable": True},
    "session_secret": {"env": "SESSION_SECRET", "label": "Clé de session", "editable": False},
    "session_version": {"env": None, "label": "Version de session", "editable": False},
    "calendar_token": {"env": None, "label": "Adresse secrète du calendrier", "editable": False},
    "gift_token": {"env": None, "label": "Adresse secrète de la liste cadeaux", "editable": False},
    "showcase_token": {"env": None, "label": "Lien public de la vitrine", "editable": False},
    # Empreinte SHA-256 et date de création (JSON) ; le jeton lui-même n'est gardé nulle part (app/auth.py).
    "api_token": {"env": None, "label": "Jeton d'API personnel", "editable": False},
    # Application Android : adresse, jeton et certificat du serveur associé (JSON, app/link.py).
    "server_link": {"env": None, "label": "Serveur associé", "editable": False},
    "brave_api_key": {"env": None, "label": "Clé Brave Search (retirée)", "editable": False, "retired": True},
}
SECRET_KEYS = tuple(SECRETS)
EDITABLE = tuple(k for k, v in SECRETS.items() if v["editable"])


def deployed(name):
    """Valeur du déploiement (app/config.py), réservée à la collection par défaut : une autre collection n'écrit jamais
    dans le salon Discord ni avec les clés de l'administrateur."""
    return (getattr(config, name, "") or "") if db.COLLECTION.get() == db.DEFAULT else ""


def _meta(key):
    with db.session() as connection:
        return db.get_meta(connection, key) or ""


def locked(key):
    """True si le déploiement impose la valeur (variable d'environnement ou fichier secret)."""
    env = SECRETS[key]["env"]
    return bool(env and deployed(env))


def secret(key):
    """Valeur effective d'un secret : déploiement d'abord, sinon valeur saisie (meta)."""
    env = SECRETS[key]["env"]
    return (deployed(env) if env else "") or _meta(key)


def secrets_status():
    """État des secrets saisissables, sans jamais leur valeur : {clé: {label, set, locked}}."""
    return {key: {"label": SECRETS[key]["label"], "set": bool(secret(key)), "locked": locked(key)} for key in EDITABLE}


def mangacollec_user():
    """Pseudo MangaCollec : contrairement aux secrets, la saisie l'emporte. MANGACOLLEC_USER ne sert que de
    valeur de départ ; à défaut des deux, le profil de la dernière synchronisation (pseudo retiré du déploiement)."""
    typed = _meta("mangacollec_user") or deployed("MANGACOLLEC_USER")
    if typed:
        return typed
    try:
        return (json.loads(_meta("user") or "{}") or {}).get("username") or ""
    except (ValueError, AttributeError):
        return ""


def discord_webhook():
    return secret("discord_webhook")


def google_books_key():
    return secret("google_books_api_key")


def github_token():
    return secret("github_token")


SMTP_FIELDS = ("host", "port", "security", "user", "sender", "default_to")


def smtp():
    """Serveur d'envoi effectif. Le déploiement (SMTP_HOST) l'emporte **en bloc** ; sinon la saisie de
    Services connectés. Un mot de passe du déploiement ne part donc jamais vers un serveur saisi, ni l'inverse."""
    if deployed("SMTP_HOST"):
        security = "ssl" if config.SMTP_PORT == 465 else "starttls" if config.SMTP_STARTTLS else "none"
        return {"host": config.SMTP_HOST, "port": config.SMTP_PORT, "security": security, "user": config.SMTP_USER,
                "sender": config.SMTP_FROM, "default_to": config.MAIL_DEFAULT_TO, "password": config.SMTP_PASSWORD, "locked": True}
    try:
        saved = json.loads(_meta("smtp_settings") or "{}")
    except ValueError:
        saved = {}
    return {"host": saved.get("host") or "", "port": saved.get("port") or 587, "security": saved.get("security") or "starttls",
            "user": saved.get("user") or "", "sender": saved.get("sender") or "",
            "default_to": saved.get("default_to") or deployed("MAIL_DEFAULT_TO"), "password": _meta("smtp_password"), "locked": False}
