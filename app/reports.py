"""Rapports de bug et idées (Paramètres › Aide et diagnostic).

Rédigés dans l'application, gardés en base (`bug_reports`, migration v14) pour être traités à la
version suivante : export Markdown (un rapport ou tous), envoi par e-mail (SMTP configuré, sinon
lien mailto côté navigateur), ou ticket GitHub prérempli (lien ouvert par l'utilisateur).

Informations techniques jointes (facultatives, montrées avant l'enregistrement) : version,
schéma, connecteurs actifs et leur dernière erreur, dernières tâches en échec, et ce que le
navigateur envoie (appareil, taille d'écran, page, dernières erreurs JavaScript). Jamais de
secret ni le contenu de la collection.
"""
import json
import re
import urllib.error
import urllib.request
import platform
import sys

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from typing import Literal, Optional

from . import auth, config, connectors, db, diagnostics, exports, migrations, runtime, timeutil

router = APIRouter()
Auth = [Depends(auth.require_user)]
KINDS = {"bug": "Bug", "idee": "Idée"}
STATUSES = {"ouvert": "Ouvert", "traite": "Traité"}


class ReportInput(BaseModel):
    kind: Literal["bug", "idee"] = "bug"
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=8000)
    steps: str = Field(default="", max_length=4000)
    expected: str = Field(default="", max_length=4000)
    include_context: bool = True
    client: Optional[dict] = None


class ReportPatch(BaseModel):
    status: Literal["ouvert", "traite"]


class ReportMail(BaseModel):
    to: list[str] = Field(min_length=1, max_length=5)
    ids: Optional[list[int]] = None


def _clip(value, limit):
    text = str(value if value is not None else "")
    return text[:limit]


def _client(raw):
    """Contexte envoyé par le navigateur : clés connues, valeurs courtes (texte brut)."""
    if not isinstance(raw, dict):
        return {}
    out = {k: _clip(raw.get(k), 300) for k in ("user_agent", "viewport", "mode", "page", "language", "standalone", "online") if raw.get(k) is not None}
    errors = raw.get("errors")
    if isinstance(errors, list):
        out["errors"] = [_clip(e, 400) for e in errors[:10]]
    return out


def server_context(connection):
    """Informations techniques côté serveur : aucun secret ; messages expurgés (secrets connus,
    pseudo MangaCollec, e-mails, adresses IP, titres) par diagnostics.Redactor."""
    redact = diagnostics.Redactor(connection)
    active = [c for c in connectors.listing() if c["enabled"]]
    failed = [dict(r) for r in connection.execute(
        "SELECT started_at, mode, status, detail FROM sync_log WHERE status != 'ok' ORDER BY id DESC LIMIT 5")]
    return {
        "version": config.APP_VERSION,
        "schema": migrations.current_version(connection),
        "python": sys.version.split()[0],
        "system": platform.system(),
        "connectors": [{"id": c["id"], "last_error": redact(_clip(c["last_error"], 300))} if c["last_error"] else {"id": c["id"]}
                       for c in active],
        "failed_tasks": [{k: redact(_clip(v, 300)) for k, v in f.items()} for f in failed],
    }


def _row(row):
    item = dict(row)
    try:
        item["context"] = json.loads(item["context"]) if item["context"] else None
    except json.JSONDecodeError:
        item["context"] = None
    return item


def create(values: ReportInput):
    now = timeutil.now_iso()
    with db.session() as connection:
        context = {"server": server_context(connection), "client": _client(values.client)} if values.include_context else None
        cursor = connection.execute(
            "INSERT INTO bug_reports(kind, title, description, steps, expected, context, status, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (values.kind, values.title.strip(), values.description.strip(), values.steps.strip(), values.expected.strip(),
             json.dumps(context, ensure_ascii=False) if context else None, "ouvert", now))
        return _row(connection.execute("SELECT * FROM bug_reports WHERE id=?", (cursor.lastrowid,)).fetchone())


def listing(ids=None):
    with db.session() as connection:
        rows = connection.execute("SELECT * FROM bug_reports ORDER BY status='traite', id DESC").fetchall()
    items = [_row(r) for r in rows]
    if ids:
        wanted = set(ids)
        items = [i for i in items if i["id"] in wanted]
    return items


def to_markdown(item):
    lines = [f"## [{KINDS.get(item['kind'], item['kind'])}] {item['title']}", "",
             f"- N° {item['id']} · {STATUSES.get(item['status'], item['status'])} · créé le {item['created_at'][:16].replace('T', ' ')}", ""]
    for label, key in (("Description", "description"), ("Étapes pour reproduire", "steps"), ("Résultat attendu", "expected")):
        if item.get(key):
            lines += [f"### {label}", "", item[key], ""]
    context = item.get("context")
    if context:
        lines += ["### Informations techniques", "", "```json", json.dumps(context, ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def export_markdown(items):
    head = [f"# Rapports MangaTrack ({len(items)})", "",
            f"Exportés le {timeutil.now_iso()[:16].replace('T', ' ')} · version {config.APP_VERSION}", ""]
    return "\n".join(head) + "\n" + "\n---\n\n".join(to_markdown(i) for i in items)


def _filename(items):
    stamp = timeutil.today()
    return f"mangatrack-rapport-{items[0]['id']}-{stamp}.md" if len(items) == 1 else f"mangatrack-rapports-{stamp}.md"


# ---- routes -----------------------------------------------------------------------------------
@router.get("/api/reports", dependencies=Auth)
def reports_list():
    return {"items": listing(), "repo": config.UPDATE_REPO, "mail": exports.mail_enabled() and connectors.is_enabled("smtp"),
            "mail_default_to": config.MAIL_DEFAULT_TO, "github": bool(runtime.github_token())}


@router.get("/api/reports/context", dependencies=Auth)
def reports_context():
    """Aperçu des informations techniques côté serveur, affiché avant l'enregistrement."""
    with db.session() as connection:
        return server_context(connection)


@router.post("/api/reports", dependencies=Auth, status_code=201)
def reports_create(values: ReportInput):
    return create(values)


@router.patch("/api/reports/{report_id}", dependencies=Auth)
def reports_patch(report_id: int, values: ReportPatch):
    with db.session() as connection:
        done = connection.execute("UPDATE bug_reports SET status=?, updated_at=? WHERE id=?",
                                  (values.status, timeutil.now_iso(), report_id)).rowcount
    if not done:
        raise HTTPException(status_code=404, detail="Rapport introuvable.")
    return {"id": report_id, "status": values.status}


@router.delete("/api/reports/{report_id}", dependencies=Auth)
def reports_delete(report_id: int):
    with db.session() as connection:
        done = connection.execute("DELETE FROM bug_reports WHERE id=?", (report_id,)).rowcount
    if not done:
        raise HTTPException(status_code=404, detail="Rapport introuvable.")
    return {"deleted": report_id}


def _parse_ids(ids):
    if not ids:
        return None
    try:
        return [int(x) for x in ids.split(",") if x.strip()]
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Identifiants invalides.") from error


@router.get("/api/reports/export.md", dependencies=Auth)
def reports_export(ids: Optional[str] = Query(default=None, max_length=2000)):
    items = listing(_parse_ids(ids))
    if not items:
        raise HTTPException(status_code=404, detail="Aucun rapport à exporter.")
    return Response(export_markdown(items).encode("utf-8"), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(items)}"'})


@router.post("/api/reports/mail", dependencies=Auth)
def reports_mail(values: ReportMail):
    if not exports.mail_enabled():
        raise HTTPException(status_code=400, detail="SMTP non configuré.")
    items = listing(values.ids)
    if not items:
        raise HTTPException(status_code=404, detail="Aucun rapport à envoyer.")
    subject = f"MangaTrack : {items[0]['title']}" if len(items) == 1 else f"MangaTrack : {len(items)} rapports"
    body = "Bonjour,\n\nCi-joint " + ("un rapport" if len(items) == 1 else f"{len(items)} rapports") + \
        " rédigé(s) dans MangaTrack (Paramètres › Aide et diagnostic).\n"
    try:
        exports.send_mail(values.to, subject, body, _filename(items), export_markdown(items).encode("utf-8"), mimetype="text/markdown")
    except Exception as error:  # noqa: BLE001 - message lisible pour l'utilisateur
        raise HTTPException(status_code=502, detail=f"Envoi impossible : {error}") from error
    return {"status": "sent", "count": len(items)}


# ---- ticket GitHub créé directement (audit 2026-12, A1) -----------------------------------------
GITHUB_API = "https://api.github.com"
_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")


def _github_error(code, repo):
    if code in (401, 403):
        return f"Jeton refusé par GitHub : il lui faut le droit « Issues : écriture » sur {repo}."
    if code == 404:
        return f"Dépôt {repo} introuvable pour ce jeton (accès au dépôt à accorder)."
    if code == 410:
        return f"Les tickets sont désactivés sur {repo}."
    if code == 422:
        return "GitHub a refusé le contenu du ticket (titre ou texte invalide)."
    return f"GitHub a répondu {code} : réessayer plus tard."


def create_issue(report_id, opener=None):
    """Crée le ticket sur config.UPDATE_REPO avec le jeton saisi (runtime.SECRETS) ; une seule fois
    par rapport (adresse gardée, migration v16). Le jeton n'est jamais renvoyé ni journalisé."""
    token = runtime.github_token()
    if not token:
        raise PermissionError("Aucun jeton GitHub : en saisir un dans Paramètres › Connecteurs et clés API.")
    repo = config.UPDATE_REPO
    if not _REPO.match(repo):
        raise ValueError("Dépôt GitHub mal configuré (UPDATE_REPO).")
    with db.session() as connection:
        row = connection.execute("SELECT * FROM bug_reports WHERE id=?", (report_id,)).fetchone()
    if not row:
        raise LookupError("Rapport introuvable.")
    item = _row(row)
    if item.get("issue_url"):
        return {"url": item["issue_url"], "number": item["issue_number"], "created": False}
    redact = diagnostics.Redactor()   # secrets, pseudo, e-mails, IP ; le texte rédigé reste tel quel
    title = f"[{KINDS.get(item['kind'], item['kind'])}] {item['title']}"[:250]
    body = redact(to_markdown(item))[:60000] + f"\n\n_Envoyé depuis MangaTrack {config.APP_VERSION}._\n"
    request = urllib.request.Request(
        f"{GITHUB_API}/repos/{repo}/issues", method="POST",
        data=json.dumps({"title": redact(title), "body": body}).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json", "User-Agent": config.USER_AGENT})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=20) as response:
            created = json.loads(response.read(2_000_000))
    except urllib.error.HTTPError as error:
        raise RuntimeError(_github_error(error.code, repo)) from None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise RuntimeError("GitHub injoignable : réessayer plus tard.") from None
    url, number = created.get("html_url"), created.get("number")
    if not url:
        raise RuntimeError("Réponse de GitHub inattendue.")
    with db.session() as connection:
        connection.execute("UPDATE bug_reports SET issue_url=?, issue_number=?, updated_at=? WHERE id=?",
                           (url, number, timeutil.now_iso(), report_id))
    return {"url": url, "number": number, "created": True}


@router.post("/api/reports/{report_id}/github", dependencies=Auth)
def reports_github(report_id: int):
    try:
        return create_issue(report_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


# ---- diagnostic technique (audit 2026-12, A2) ------------------------------------------------
class DiagnosticInput(BaseModel):
    client: Optional[dict] = None


@router.post("/api/diagnostics/preview", dependencies=Auth)
def diagnostics_preview(values: DiagnosticInput):
    """Exactement le contenu du ZIP, à relire avant de le télécharger."""
    return {"files": diagnostics.build(values.client), "filename": diagnostics.filename()}


@router.post("/api/diagnostics.zip", dependencies=Auth)
def diagnostics_zip(values: DiagnosticInput):
    name = diagnostics.filename()
    return Response(diagnostics.zip_bytes(diagnostics.build(values.client)), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
