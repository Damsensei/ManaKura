"""ManaKura : API et interface web."""
import hashlib
import ipaddress
import json
import logging
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from . import (access, api_calendar, api_collections, api_creators, api_ensemble, api_exports, api_prices, api_releases, api_sales, api_settings,
               api_sources, api_todos, api_transfer, api_v4, api_vault, api_vitrine, auth, backup, catalog, characters, config, connectors, db, devices, diagnostics, erase, exports, features, link, mangacollec, migrations, mobile, notify, registry, reports, runtime, scheduler, schemas, shops, standalone,
               sync, timeutil, vault)
from .schemas import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
diagnostics.install()  # derniers messages en mémoire, pour le diagnostic téléchargeable (expurgé)
STATIC = Path(__file__).parent / "static"
PUBLIC_ASSETS = {"style.css", "login.js", "join.js", "setup.js", "theme.js", "manifest.webmanifest",
                 "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png",
                 "brand-full.webp", "brand-full-dark.webp", "brand-house.webp", "hero-day.webp", "hero-night.webp"}
# Front 4.0 (modules ES natifs, sans build) : liste blanche par motif, jamais de chemin libre.
# Feuilles de style publiques (utilisables avant connexion) ; scripts réservés à une session.
V4_STATIC = STATIC / "v4"
V4_PUBLIC = re.compile(r"css/(pages/)?[a-z0-9-]{1,40}\.css")
V4_FONTS = {f"fonts/{name}-{part}.woff2" for name in ("inter", "nunito") for part in ("latin", "latin-ext")}
V4_PRIVATE = re.compile(r"(main|charts|(core|pages)/[a-z0-9-]{1,40})\.js|classes/[a-z0-9-]{1,40}\.json")


def _asset_version():
    """Empreinte des fichiers statiques : ajoutée aux adresses (?v=…) pour qu'un navigateur
    ne réutilise jamais une ancienne feuille de style ou un ancien script après déploiement."""
    digest = hashlib.sha256()
    for path in sorted(STATIC.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + path.read_bytes())
    if V4_STATIC.is_dir():  # modules importés par main.js : une modification change aussi la version
        for path in sorted(V4_STATIC.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(V4_STATIC).as_posix().encode() + path.read_bytes())
    return digest.hexdigest()[:10]


ASSET_VERSION = _asset_version()
APP_VERSION = config.APP_VERSION  # affichée (connexion, Réglages) : permet de vérifier ce qui tourne réellement
_ASSET_URL = re.compile(r"(/assets/[\w./-]+)(?=[\"'])")


def page(name):
    """Page HTML avec adresses d'assets versionnées ; jamais mise en cache sans revalidation."""
    html = _ASSET_URL.sub(lambda m: f"{m.group(1)}?v={ASSET_VERSION}", (STATIC / name).read_text(encoding="utf-8"))
    html = html.replace("__APP_VERSION__", f"{APP_VERSION} · {ASSET_VERSION}")
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@asynccontextmanager
async def lifespan(_app):
    vault.recover()  # restauration coupée en plein remplacement : l'état d'avant, avant toute ouverture d'une base
    erase.recover()  # suppression d'une collection coupée : défaite ou finie
    # Sans aucun secret, l'application démarre en mode « première installation ».
    if not config.ADMIN_HASH and config.ADMIN_PASSWORD:
        config.ADMIN_HASH = auth.hash_password(config.ADMIN_PASSWORD)
    with db.session():
        pass
    auth.ensure_session_secret()
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="ManaKura", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan,
              dependencies=[Depends(access.enforce)])  # personne, collection et droit : avant toute route
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.include_router(features.router)  # fonctions collectionneur v2 (app/features.py)
app.include_router(standalone.router)  # v3 : corrections, connecteurs, exemplaires, commandes, budget
app.include_router(api_v4.router)  # 4.0 : registre, achat direct, fiche série, listes, préférences
app.include_router(api_sources.router)  # 4.1 : notes, casting, liens, écarts
app.include_router(reports.router)  # rapports de bug et idées (Paramètres › Aide et diagnostic)
for _module in (api_prices, api_calendar, api_todos, api_settings, api_exports, devices, link, api_collections, api_sales,
                api_transfer, api_creators, api_vault, api_releases, api_ensemble, api_vitrine, characters):
    app.include_router(_module.router)


@app.exception_handler(RequestValidationError)
async def readable_validation(_request: Request, error: RequestValidationError):
    """Erreurs de saisie lisibles (jamais le message brut de Pydantic à l'écran) ; le détail
    structuré reste disponible dans `errors` pour les scripts."""
    found = schemas.errors(error.errors())
    return JSONResponse({"detail": api_v4.readable_errors(found), "errors": api_v4.jsonable_errors(found)},
                        status_code=422)


@app.exception_handler(db.Replaced)
async def data_replaced(_request: Request, error: db.Replaced):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(backup.CopyFailed)
async def copy_failed(_request: Request, error: backup.CopyFailed):
    return JSONResponse({"detail": str(error)}, status_code=507)


@app.exception_handler(sqlite3.OperationalError)
async def refused_write(request: Request, error: sqlite3.OperationalError):
    refused = access.refused_write(request, error)
    if not refused:
        raise error
    return JSONResponse({"detail": refused[1]}, status_code=refused[0])


@app.middleware("http")
async def security(request: Request, call_next):
    # Sur une connexion réutilisée, uvicorn lance la requête dans le contexte de la précédente, peut-être d'avant une
    # restauration : sans cela, elle serait prise pour elle (db.Replaced). `access.enforce` date ensuite celle-ci.
    db.SINCE.set(None)
    if config.PHONE and not auth.read(request.cookies.get(auth.COOKIE)):
        return JSONResponse({"detail": "Réservé à l'application ManaKura de ce téléphone."}, status_code=403)
    # Les cookies sont SameSite=Strict ; l'en-tête exigé bloque en plus les formulaires cross-site.
    if (request.scope["path"].startswith("/api/") and request.method not in ("GET", "HEAD")
            and request.headers.get("x-requested-with") != "fetch"):
        return JSONResponse({"detail": "En-tête X-Requested-With manquant."}, status_code=403)
    # Relevés de prix lancés par l'utilisateur : ManaKura agit comme son navigateur (User-Agent et
    # langue seulement, jamais les cookies) — voir app/shops.py.
    token = shops.VISITOR.set(shops.visitor_headers(request.headers.get("user-agent"), request.headers.get("accept-language"))
                              if request.scope["path"].startswith("/api/") else None)
    try:
        response = await call_next(request)
    finally:
        shops.VISITOR.reset(token)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' https: data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.scope["path"].startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"  # sauf réponse revalidable explicite (ETag de /api/data)
    return response


def client_ip(request: Request):
    return request.client.host if request.client else "?"


Auth = Depends(auth.require_user)


# ---- pages ------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/rejoindre")
def join_page():
    """Invitation d'un compte à utiliser l'application : le code est dans le fragment, que le serveur ne reçoit pas."""
    return page("join.html")


@app.get("/login")
def login_page():
    if auth.setup_needed():
        return RedirectResponse("/setup", status_code=303)
    return page("login.html")


# ---- première installation ----------------------------------------------------------
def local_client(request: Request):
    """L'assistant n'est ouvert qu'au réseau local, et seulement tant qu'aucun compte n'existe."""
    try:
        address = ipaddress.ip_address(client_ip(request))
    except ValueError:
        return False
    return address.is_private or address.is_loopback


@app.get("/setup")
def setup_page():
    if not auth.setup_needed():
        return RedirectResponse("/login", status_code=303)
    return page("setup.html")


@app.get("/api/setup")
def setup_state():
    if not auth.setup_needed():
        return {"needed": False}  # route publique : rien sur le compte une fois l'installation faite
    return {"needed": True, "discord_locked": bool(config.DISCORD_WEBHOOK_URL)}


class SetupInput(BaseModel):
    username: str = Field(min_length=1, max_length=60, pattern=r"^[\w.@-]+$")
    password: str = Field(min_length=10, max_length=200)
    discord_webhook: str = Field(default="", max_length=300, pattern=r"^(https://(discord|discordapp)\.com/api/webhooks/\S+)?$")


@app.post("/api/setup", status_code=201)
def setup(values: SetupInput, request: Request):
    if not auth.setup_needed():
        raise HTTPException(status_code=409, detail="Installation déjà effectuée.")
    if not local_client(request):
        raise HTTPException(status_code=403, detail="Première installation possible uniquement depuis le réseau local.")
    if not auth.create_account(values.username, values.password):
        raise HTTPException(status_code=409, detail="Installation déjà effectuée.")
    with db.session() as connection:
        if values.discord_webhook:
            db.set_meta(connection, "discord_webhook", values.discord_webhook)
    # Aucune source n'est demandée ici (Paramètres › Services connectés) : seul le déploiement a pu en fournir une.
    if connectors.is_enabled("mangacollec"):
        sync.run_async("complet", notifier=notify.notify_new_volumes, on_editions=notify.notify_new_editions)
    return auth.remember(auth.with_session(JSONResponse({"status": "ok"}, status_code=201), auth.issue(values.username)), values.username)


class LoginInput(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


@app.post("/api/login")
def login(values: LoginInput, request: Request):
    known = auth.known_browser(request.cookies.get(auth.KNOWN), values.username)
    source = known or client_ip(request)
    if auth.throttled(source):
        raise HTTPException(status_code=429, detail="Trop d'essais : réessayer dans 15 minutes.")
    wait = 0 if known else auth.reserve_try(values.username)
    if wait:
        raise HTTPException(status_code=429, detail=f"Trop d'essais pour ce nom : réessayez dans {wait} s.", headers={"Retry-After": str(wait)})
    cookie = auth.login(values.username, values.password)
    if not cookie:
        auth.record_failure(source)
        raise HTTPException(status_code=401, detail="Identifiants incorrects.")
    auth.clear_failures(source)
    if not known:
        auth.clear_tries(values.username)
    return auth.remember(auth.with_session(JSONResponse({"status": "ok"}), cookie), values.username)


@app.post("/api/logout")
def logout(request: Request):
    """Déconnexion révocante : la version de session est incrémentée, donc tout cookie émis
    auparavant (cet appareil et les autres) est refusé (401). Sans session valide, le cookie
    est seulement effacé (personne ne peut déconnecter le compte sans y être connecté)."""
    user = auth.current_user(request)
    if user:
        auth.revoke_sessions(user["id"] if user["kind"] == "compte" else registry.OWNER)
    response = JSONResponse({"status": "ok"})
    response.delete_cookie(auth.COOKIE)
    return response


@app.get("/")
def index(request: Request):
    if auth.setup_needed():
        return RedirectResponse("/setup", status_code=303)
    if not auth.read(request.cookies.get(auth.COOKIE)):
        return RedirectResponse("/login", status_code=303)
    return page("index.html")


def shell_urls():
    """Page, ressources et modules v4 : tout ce qu'il faut garder pour ouvrir l'interface hors ligne."""
    urls = ["/", "/assets/brand-full.webp", "/assets/brand-full-dark.webp", "/assets/brand-house.webp", "/assets/hero-day.webp", "/assets/hero-night.webp"] + [m.group(1) for m in _ASSET_URL.finditer((STATIC / "index.html").read_text(encoding="utf-8"))]
    for path in sorted(V4_STATIC.rglob("*")) if V4_STATIC.is_dir() else []:
        relative = path.relative_to(V4_STATIC).as_posix()
        if path.is_file() and (V4_PUBLIC.fullmatch(relative) or relative in V4_FONTS or V4_PRIVATE.fullmatch(relative)):
            urls.append(f"/assets/v4/{relative}")
    return list(dict.fromkeys(urls))


# ---- application Android ------------------------------------------------------------
@app.get("/api/mobile")
def mobile_info():
    """Public (l'application le lit avant l'association) : reconnaît un serveur ManaKura capable de
    synchroniser et annonce l'APK fourni. Aucune donnée personnelle."""
    return {"app": "ManaKura", "version": APP_VERSION, "sync": True, "schema": migrations.LATEST, "apk": mobile.apk_info()}


@app.get(mobile.APK_URL)
def mobile_apk():
    """Public : le même fichier est publié sur GitHub et ne contient ni adresse ni secret."""
    path = mobile.apk_path()
    if not path:
        raise HTTPException(status_code=404, detail="Ce serveur n'a pas encore l'application Android : téléchargez-la sur GitHub.")
    return FileResponse(path, media_type="application/vnd.android.package-archive", filename=mobile.APK_NAME,
                        headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def service_worker():
    """Service worker à la racine (portée « / ») ; ne contient aucune donnée.

    On y injecte la version des fichiers (nom du cache) et la liste à pré-cacher : la page,
    ses ressources, et tous les modules et feuilles v4 servis par /assets/v4 (mêmes motifs) ;
    sans cela, une page jamais ouverte en ligne échouait hors ligne (validation 4.0)."""
    body = ((STATIC / "sw.js").read_text(encoding="utf-8").replace("__ASSET_VERSION__", ASSET_VERSION)
            .replace("/*__PRECACHE__*/[]", json.dumps(shell_urls())))
    return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/assets/{filename}")
def asset(filename: str):
    if filename not in PUBLIC_ASSETS:
        raise HTTPException(status_code=404)
    # « no-cache » = revalidation à chaque chargement (ETag / Last-Modified) : une nouvelle
    # version (couleurs, scripts) s'affiche dès le déploiement, sans vider le cache.
    return FileResponse(STATIC / filename, headers={"Cache-Control": "no-cache"})


@app.get("/assets/v4/{path:path}")
def asset_v4(path: str, request: Request):
    """Front 4.0. Le motif exclut « .. », les barres obliques inverses et tout fichier hors liste."""
    is_font = path in V4_FONTS
    public = V4_PUBLIC.fullmatch(path) or is_font
    if not public and not V4_PRIVATE.fullmatch(path):
        raise HTTPException(status_code=404)
    if not public:
        auth.require_user(request)
    target = V4_STATIC / path
    if not target.is_file():
        raise HTTPException(status_code=404)
    # Type MIME imposé : un module ES servi en text/plain est refusé par le navigateur.
    media_type = "font/woff2" if is_font else "text/css" if public else "application/json" if path.endswith(".json") else "text/javascript"
    return FileResponse(target, media_type=media_type, headers={"Cache-Control": "no-cache"})


# ---- données ------------------------------------------------------------------
@app.get("/api/data", dependencies=[Auth])
def data(request: Request):
    """Store principal. ETag faible = version des données (compteur d'écritures de la
    connexion + jour, car les états « paru / à paraître » dépendent de la date) : une
    revalidation sans changement répond 304 sans recalculer ni renvoyer le corps."""
    with db.session() as connection:
        tag = f'W/"{db.data_version(connection)}-{timeutil.today()}"'
        headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
        if tag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        body = catalog.payload(connection)
    return JSONResponse(body, headers=headers)


@app.get("/api/status", dependencies=[Auth])
def status(request: Request):
    user, collection = auth.current_user(request), request.state.collection
    owner, viewer = collection["role"] == "proprietaire", collection["role"] == "lecteur"
    with db.session() as connection:
        log = [dict(r) for r in connection.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT 10")]
    found = (user["username"], None, "compte") if user["kind"] == "compte" else auth.credentials()
    known = {"me": user, "collection": {"id": collection["id"], "name": collection["name"], "role": collection["role"],
                                        "archived": bool(collection["archived_at"])}}
    if viewer:  # rien des services, journaux et réglages de la collection
        return {**known, "account": {"username": found[0] if found else None, "source": found[2] if found else None}}
    return {**known,
            "sync": dict(sync.state), "log": log, "user": runtime.mangacollec_user(),
            "source_changed": bool(connectors.is_enabled("mangacollec") and mangacollec.changed()),
            "discord": notify.enabled(), "mail": exports.mail_enabled(), "mail_default_to": runtime.smtp()["default_to"] if owner else "",
            "account": {"username": found[0] if found else None, "source": found[2] if found else None,
                        # Pseudo MangaCollec : fixé par le serveur sur un téléphone synchronisé, jamais par le déploiement.
                        "user_locked": link.linked(), "discord_locked": runtime.locked("discord_webhook"),
                        # Jeton d'API personnel : date de création seulement (null = aucun jeton).
                        "api_token_created": auth.token_created() if owner else None},
            # Clés et jetons saisissables : état seulement (configuré, imposé par le déploiement), jamais la valeur.
            "secrets": runtime.secrets_status() if owner else {}}


class SyncInput(BaseModel):
    mode: Literal["rapide", "complet", "force"] = "complet"
    accept: bool = False  # forte baisse montrée par la lecture précédente, confirmée à l'écran


@app.post("/api/sync", dependencies=[Auth])
def start_sync(values: SyncInput):
    if not sync.run_async(values.mode, notifier=notify.notify_new_volumes, on_editions=notify.notify_new_editions, accept=values.accept):
        raise HTTPException(status_code=409, detail="Une synchronisation est déjà en cours.")
    return {"status": "started"}
