"""Réglages, mot de passe et secrets saisissables (extrait de main.py, audit 2026-12)."""
import json
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from . import auth, connectors, db, devices, exports, link, net, notify, pricing, registry, runtime, sync
from .schemas import BaseModel, Field, field_validator

router = APIRouter()
Auth = [Depends(auth.require_user)]


# ---- réglages ------------------------------------------------------------------------
class ShopInput(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    condition: Literal["neuf", "occasion"]
    url: str = Field(pattern=r"^https://", max_length=500)
    auto: bool = False
    preview: Literal["", "jsonld", "fnac", "abebooks", "vinted", "ebay"] = ""
    browser_ua: bool = False
    buy_url: Optional[str] = Field(default=None, pattern=r"^(https://.*)?$", max_length=500)  # fiche produit ({isbn}, {isbn10})
    search_url: Optional[str] = Field(default=None, pattern=r"^(https://.*)?$", max_length=500)  # mode magasin ({query})

    @field_validator("url", "buy_url", "search_url")
    @classmethod
    def _public_host(cls, value):
        """Garde SSRF à la saisie (la résolution DNS est revérifiée à chaque lecture, app/pricing.py)."""
        problem = pricing.shop_url_problem(value) if value else None
        if problem:
            raise ValueError(problem)
        return value


class ToolInput(BaseModel):
    """Autre outil de suivi où reporter les changements ({query} = titre, {mangacollec} = page de la série)."""
    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(pattern=r"^(https://.+|\{mangacollec\})$", max_length=500)
    active: bool = True


class SettingsInput(BaseModel):
    used_ratio: Optional[float] = Field(default=None, ge=0, le=2)
    monthly_budget: Optional[float] = Field(default=None, ge=0, le=100000)
    shipping_per_order: Optional[float] = Field(default=None, ge=0, le=1000)
    budget_strict: Optional[bool] = None
    budget_carry_over: Optional[bool] = None
    notify_days_before: Optional[list[int]] = Field(default=None, max_length=10)
    content_language: Optional[Literal["fr", "en"]] = None
    notify_new_volumes: Optional[bool] = None
    notify_new_editions: Optional[bool] = None
    notify_target_price: Optional[bool] = None
    notify_enabled: Optional[bool] = None
    price_watch_enabled: Optional[bool] = None
    price_watch_hours: Optional[int] = Field(default=None, ge=6, le=720)
    price_watch_count: Optional[int] = Field(default=None, ge=1, le=30)
    price_cache_days: Optional[int] = Field(default=None, ge=1, le=60)
    upcoming_days: Optional[int] = Field(default=None, ge=1, le=730)
    shops: Optional[list[ShopInput]] = Field(default=None, max_length=30)
    tools: Optional[list[ToolInput]] = Field(default=None, max_length=20)
    @field_validator("notify_days_before")
    @classmethod
    def days(cls, values):
        if values is not None and any(v < 0 or v > 60 for v in values):
            raise ValueError("Jours entre 0 et 60.")
        return values


@router.get("/api/settings", dependencies=Auth)
def get_settings():
    with db.session() as connection:
        return db.all_settings(connection)


@router.put("/api/settings", dependencies=Auth)
def put_settings(values: SettingsInput, request: Request):
    if values.shops is not None and auth.current_user(request)["role"] != "admin" and registry.owned_by_admin(db.COLLECTION.get()):
        with db.session() as connection:
            known = db.get_setting(connection, "shops") or []
        if [s.model_dump() for s in values.shops] != [ShopInput(**s).model_dump() for s in known]:  # adresses visitées par le serveur
            raise HTTPException(status_code=403, detail="Seul l'administrateur modifie les boutiques.")
    odd = [s.name for s in values.shops or [] if any(u and net.odd_port(u) for u in (s.url, s.buy_url, s.search_url))]
    if odd and not registry.owned_by_admin(db.COLLECTION.get()):
        raise HTTPException(status_code=422, detail=f"{odd[0]} : port inhabituel dans l'adresse. Seul un administrateur peut régler une telle boutique.")
    with db.session() as connection:
        for key, value in values.model_dump(exclude_none=True).items():
            db.set_setting(connection, key, value)
        return db.all_settings(connection)


# ---- compte et secrets ------------------------------------------------------------------
class PasswordInput(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)
    revoke_accesses: bool = False  # jeton d'API, calendrier, liste cadeaux, téléphones associés


def _changed(user_id, values):
    devices.forget_codes(user_id)  # un code ou une invitation demandés avec l'ancien mot de passe ne valent plus
    return {"status": "ok", **({"revoked": auth.revoke_accesses(user_id)} if values.revoke_accesses else {})}


def _wrong_password(attempts):
    auth.record_failure(attempts)
    raise HTTPException(status_code=403, detail="Mot de passe actuel incorrect.")


@router.post("/api/account/password", dependencies=Auth)
def account_password(values: PasswordInput, request: Request):
    user = auth.current_user(request)
    # Même limite que la connexion, mais comptée par compte : une session volée ne la contourne pas en changeant d'adresse.
    attempts = f"mot de passe:{user['id']}"
    if auth.throttled(attempts):
        raise HTTPException(status_code=429, detail="Trop d'essais : réessayer dans 15 minutes.")
    if user["kind"] == "compte":
        cookie = auth.change_own_password(user["id"], values.current, values.new)
        if not cookie:
            _wrong_password(attempts)
        auth.clear_failures(attempts)
        return auth.with_session(JSONResponse(_changed(user["id"], values)), cookie)
    found = auth.credentials()
    if found[2] != "assistant":
        raise HTTPException(status_code=400, detail="Mot de passe géré par un secret de déploiement (MANAKURA_ADMIN_PASSWORD).")
    if not auth.verify_password(found[0], values.current):
        _wrong_password(attempts)
    auth.clear_failures(attempts)
    auth.change_password(values.new)  # révoque toutes les sessions existantes
    # Cet appareil reste connecté avec un cookie de la nouvelle version ; les autres sont déconnectés.
    return auth.with_session(JSONResponse(_changed(user["id"], values)), auth.issue(found[0]))


class IntegrationsInput(BaseModel):
    """Pseudo MangaCollec et secrets saisissables (runtime.SECRETS). Chaîne vide = retirer.
    Un secret imposé par le déploiement n'est jamais remplacé ; un champ inconnu est ignoré."""
    mangacollec_user: Optional[str] = Field(default=None, min_length=1, max_length=60, pattern=r"^[\w.-]+$")
    discord_webhook: Optional[str] = Field(default=None, max_length=300,
                                           pattern=r"^(https://(discord|discordapp)\.com/api/webhooks/\S+)?$")
    google_books_api_key: Optional[str] = Field(default=None, max_length=120, pattern=r"^[\w-]*$")
    ebay_client_id: Optional[str] = Field(default=None, max_length=200, pattern=r"^[\w.-]*$")
    ebay_client_secret: Optional[str] = Field(default=None, max_length=200, pattern=r"^[\w.-]*$")
    github_token: Optional[str] = Field(default=None, max_length=255, pattern=r"^((github_pat|ghp)_[A-Za-z0-9_]+)?$")


@router.put("/api/account/integrations", dependencies=Auth)
def account_integrations(values: IntegrationsInput):
    changed = values.mangacollec_user is not None and values.mangacollec_user != runtime.mangacollec_user()
    if changed and link.follows():
        raise HTTPException(status_code=409, detail="Ce téléphone suit un serveur : le pseudo MangaCollec se change sur le serveur.")
    if changed and sync.state["running"]:
        # Sinon la lecture en cours enregistrerait l'ancien profil après le changement.
        raise HTTPException(status_code=409, detail="Une synchronisation est en cours : changez le pseudo quand elle est terminée.")
    with db.session() as connection:
        if values.mangacollec_user is not None and not link.follows():
            db.set_meta(connection, "mangacollec_user", values.mangacollec_user)
        if changed:
            # Première lecture de ce profil : ses tomes ne sont pas annoncés comme des nouveautés.
            db.set_meta(connection, "initial_sync_done", "0")
        for key in runtime.EDITABLE:
            value = getattr(values, key, None)
            if value is not None and not runtime.locked(key):
                db.set_meta(connection, key, value.strip())
        if values.ebay_client_id is not None or values.ebay_client_secret is not None:
            # Nouvelle clé : les refus notés avec l'ancienne ne bloquent plus la lecture (aucun prix n'est effacé).
            connection.execute("DELETE FROM prices WHERE shop='ebay' AND price IS NULL")
            connection.execute("UPDATE prices SET tried_at=NULL, tried_status=NULL WHERE shop='ebay'")
    # L'ancienne collection reste en place tant que le nouveau profil n'a pas été lu avec succès.
    started = changed and connectors.is_enabled("mangacollec") and sync.run_async(
        "complet", notifier=notify.notify_new_volumes, on_editions=notify.notify_new_editions)
    return {"status": "ok", "secrets": runtime.secrets_status(), "sync_started": bool(started)}


# ---- serveur d'envoi (SMTP) ---------------------------------------------------------------------
_ADDRESS = r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$"


class SmtpInput(BaseModel):
    """`password` absent ou vide = garder celui déjà enregistré (jamais renvoyé par l'API)."""
    host: str = Field(max_length=253, pattern=r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    user: str = Field(default="", max_length=254, pattern=r"^\S*$")
    password: Optional[str] = Field(default=None, max_length=500)
    sender: str = Field(max_length=254, pattern=_ADDRESS)
    default_to: str = Field(default="", max_length=254)

    @field_validator("default_to")
    @classmethod
    def _recipient(cls, value):
        if value and not re.match(_ADDRESS, value):
            raise ValueError("adresse e-mail invalide")
        return value


def _smtp_view():
    server = runtime.smtp()
    return {**{k: server[k] for k in runtime.SMTP_FIELDS}, "password_set": bool(server["password"]),
            "locked": server["locked"], "configured": exports.mail_enabled()}


def _smtp_editable():
    if runtime.deployed("SMTP_HOST"):
        raise HTTPException(status_code=409, detail="Serveur d'envoi défini par le déploiement (SMTP_HOST) : il se modifie là-bas.")


@router.get("/api/account/smtp", dependencies=Auth)
def smtp_settings():
    return _smtp_view()


@router.put("/api/account/smtp", dependencies=Auth)
def smtp_save(values: SmtpInput):
    _smtp_editable()
    if exports.public_server_only() and exports.private_server(values.host, values.port):
        raise HTTPException(status_code=422, detail=exports.PRIVATE_SERVER[0].upper() + exports.PRIVATE_SERVER[1:])
    current = runtime.smtp()
    password = values.password or None
    if values.user and not password:
        if not current["password"]:
            raise HTTPException(status_code=422, detail="Mot de passe : obligatoire avec un identifiant.")
        # Le mot de passe enregistré ne part jamais vers un autre serveur ni en clair sans être ressaisi.
        if values.host.lower() != current["host"].lower() or (values.security == "none" != current["security"]):
            raise HTTPException(status_code=422, detail="Ressaisissez le mot de passe : le serveur ou la sécurité a changé.")
    with db.session() as connection:
        db.set_meta(connection, "smtp_settings", json.dumps({k: getattr(values, k) for k in runtime.SMTP_FIELDS}, ensure_ascii=False))
        if not values.user:
            db.set_meta(connection, "smtp_password", "")
        elif password:
            db.set_meta(connection, "smtp_password", password)
    return _smtp_view()


@router.delete("/api/account/smtp", dependencies=Auth)
def smtp_remove():
    _smtp_editable()
    with db.session() as connection:
        connection.execute("DELETE FROM meta WHERE key IN ('smtp_settings','smtp_password')")
    return _smtp_view()


class SmtpTestInput(BaseModel):
    to: str = Field(max_length=254, pattern=_ADDRESS)


@router.post("/api/account/smtp/test", dependencies=Auth)
def smtp_test(values: SmtpTestInput):
    if not exports.mail_enabled():
        raise HTTPException(status_code=400, detail="Enregistrez d'abord le serveur d'envoi.")
    try:
        exports.send_mail([values.to], "ManaKura : e-mail de test", "L'envoi d'e-mails depuis ManaKura fonctionne.\n")
    except Exception as error:  # noqa: BLE001 - message lisible pour l'utilisateur
        raise HTTPException(status_code=502, detail=f"Envoi impossible : {exports.mail_error(error)}") from error
    return {"status": "sent"}


# ---- jeton d'API personnel (lecture seule) ----------------------------------------------------
@router.post("/api/account/api-token", dependencies=Auth, status_code=201)
def create_api_token():
    """Crée le jeton (remplace le précédent). Seule réponse qui le contient : seule son empreinte est gardée."""
    return {"token": auth.create_token(), "created_at": auth.token_created()}


@router.delete("/api/account/api-token", dependencies=Auth)
def revoke_api_token():
    auth.revoke_token()
    return {"status": "ok"}
