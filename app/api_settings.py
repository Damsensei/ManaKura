"""Réglages, mot de passe et secrets saisissables (extrait de main.py, audit 2026-12)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from . import auth, config, db, pricing, runtime

router = APIRouter()
Auth = [Depends(auth.require_user)]


# ---- réglages ------------------------------------------------------------------------
class ShopInput(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    condition: Literal["neuf", "occasion"]
    url: str = Field(pattern=r"^https://", max_length=500)
    auto: bool = False
    preview: Literal["", "jsonld", "fnac", "abebooks", "vinted"] = ""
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
def put_settings(values: SettingsInput):
    with db.session() as connection:
        for key, value in values.model_dump(exclude_none=True).items():
            db.set_setting(connection, key, value)
        return db.all_settings(connection)


# ---- compte et secrets ------------------------------------------------------------------
class PasswordInput(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)


@router.post("/api/account/password", dependencies=Auth)
def account_password(values: PasswordInput):
    found = auth.credentials()
    if found[2] != "assistant":
        raise HTTPException(status_code=400, detail="Mot de passe géré par un secret de déploiement (MANGATRACK_ADMIN_PASSWORD).")
    if not auth.verify_password(found[0], values.current):
        raise HTTPException(status_code=403, detail="Mot de passe actuel incorrect.")
    auth.change_password(values.new)  # révoque toutes les sessions existantes
    # Cet appareil reste connecté avec un cookie de la nouvelle version ; les autres sont déconnectés.
    response = JSONResponse({"status": "ok"})
    response.set_cookie(auth.COOKIE, auth.issue(found[0]), max_age=config.SESSION_HOURS * 3600,
                        httponly=True, secure=config.COOKIE_SECURE, samesite="strict")
    return response


class IntegrationsInput(BaseModel):
    """Pseudo MangaCollec et secrets saisissables (runtime.SECRETS). Chaîne vide = retirer.
    Un secret imposé par le déploiement n'est jamais remplacé ; un champ inconnu est ignoré."""
    mangacollec_user: Optional[str] = Field(default=None, min_length=1, max_length=60, pattern=r"^[\w.-]+$")
    discord_webhook: Optional[str] = Field(default=None, max_length=300,
                                           pattern=r"^(https://(discord|discordapp)\.com/api/webhooks/\S+)?$")
    google_books_api_key: Optional[str] = Field(default=None, max_length=120, pattern=r"^[\w-]*$")
    github_token: Optional[str] = Field(default=None, max_length=255, pattern=r"^((github_pat|ghp)_[A-Za-z0-9_]+)?$")


@router.put("/api/account/integrations", dependencies=Auth)
def account_integrations(values: IntegrationsInput):
    with db.session() as connection:
        if values.mangacollec_user is not None and not config.MANGACOLLEC_USER:
            db.set_meta(connection, "mangacollec_user", values.mangacollec_user)
        for key in runtime.EDITABLE:
            value = getattr(values, key, None)
            if value is not None and not runtime.locked(key):
                db.set_meta(connection, key, value.strip())
    return {"status": "ok", "secrets": runtime.secrets_status()}


# ---- jeton d'API personnel (lecture seule) ----------------------------------------------------
@router.post("/api/account/api-token", dependencies=Auth, status_code=201)
def create_api_token():
    """Crée le jeton (remplace le précédent). Seule réponse qui le contient : seule son empreinte est gardée."""
    return {"token": auth.create_token(), "created_at": auth.token_created()}


@router.delete("/api/account/api-token", dependencies=Auth)
def revoke_api_token():
    auth.revoke_token()
    return {"status": "ok"}
