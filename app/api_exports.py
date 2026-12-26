"""Exports Excel, envoi par e-mail et notifications (extrait de main.py, audit 2026-12)."""
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from . import auth, catalog, db, exports, notify, timeutil

router = APIRouter()
Auth = [Depends(auth.require_user)]


# ---- exports -------------------------------------------------------------------------
class Column(BaseModel):
    key: str = Field(max_length=60)
    label: str = Field(max_length=100)
    type: Optional[Literal["text", "number", "money", "date"]] = "text"


class SheetInput(BaseModel):
    title: str = Field(min_length=1, max_length=60)
    columns: list[Column] = Field(min_length=1, max_length=40)
    rows: list[list] = Field(max_length=20000)


class MailInput(BaseModel):
    to: list[str] = Field(min_length=1, max_length=10)
    subject: str = Field(default="Liste mangas", max_length=200)
    message: str = Field(default="", max_length=5000)
    sheet: Optional[SheetInput] = None

    @field_validator("to")
    @classmethod
    def emails(cls, values):
        for value in values:
            if not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", value):
                raise ValueError(f"Adresse invalide : {value}")
        return values


def _filename(title):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", catalog.normalize(title)).strip("-") or "export"
    return f"{slug}-{timeutil.today()}.xlsx"


def _xlsx(content, filename):
    return Response(content, media_type=exports.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/api/export", dependencies=Auth)
def export_sheet(sheet: SheetInput):
    columns = [c.model_dump() for c in sheet.columns]
    return _xlsx(exports.workbook_bytes([(sheet.title, columns, sheet.rows)]), _filename(sheet.title))


def _money(key, label):
    return {"key": key, "label": label, "type": "money"}


def full_workbook():
    with db.session() as connection:
        data = catalog.payload(connection)
        todos = [dict(r) for r in connection.execute("SELECT * FROM todos ORDER BY status, priority")]
    vol_cols = [{"key": "series", "label": "Série"}, {"key": "edition", "label": "Édition"},
                {"key": "number", "label": "Tome"}, {"key": "publisher", "label": "Éditeur"},
                {"key": "release_date", "label": "Sortie"}, {"key": "isbn", "label": "ISBN"},
                _money("price_new", "Prix neuf"), _money("price_used", "Prix occasion")]
    volumes = data["volumes"]
    by_state = lambda state: sorted((v for v in volumes if v["state"] == state),  # noqa: E731
                                    key=lambda v: (catalog.normalize(v["series"]), v["number"] or 0))
    following = {e["id"] for e in data["editions"] if e["following"] == "suivie"}
    sheets = [
        ("Éditions", [{"key": "series", "label": "Série"}, {"key": "edition", "label": "Édition"},
                      {"key": "publisher", "label": "Éditeur"}, {"key": "type", "label": "Type"},
                      {"key": "status_label", "label": "Statut"}, {"key": "following", "label": "Suivi"},
                      {"key": "owned", "label": "Possédés"}, {"key": "released", "label": "Parus"},
                      {"key": "missing", "label": "Manquants"}, {"key": "completion", "label": "Complétion %"},
                      _money("value_new", "Valeur neuf"), _money("missing_cost", "Coût pour compléter")],
         data["editions"]),
        ("Tomes possédés", vol_cols + [{"key": "acquired_at", "label": "Ajouté le"}], by_state("possede")),
        ("Manquants", vol_cols, [v for v in by_state("manquant")]),
        ("À paraître", vol_cols, sorted((v for v in volumes if v["state"] == "a_paraitre" and v["edition_id"] in following),
                                        key=lambda v: v["release_date"] or "")),
        ("Suggestions", [{"key": "series", "label": "Série"}, {"key": "publisher", "label": "Éditeur"},
                         {"key": "category", "label": "Catégorie"}, {"key": "total", "label": "Tomes"},
                         {"key": "status_label", "label": "Statut"}, _money("cost", "Coût estimé"),
                         {"key": "why", "label": "Pourquoi"}],
         [{**s, "why": " ; ".join(s["reasons"])} for s in data["suggestions"]]),
        ("À faire", [{"key": "label", "label": "Libellé"}, {"key": "status", "label": "Statut"},
                     {"key": "priority", "label": "Priorité"}, _money("price", "Prix"),
                     {"key": "shop", "label": "Boutique"}, {"key": "purchased_at", "label": "Acheté le"},
                     {"key": "note", "label": "Note"}], todos),
    ]
    return exports.workbook_bytes(sheets)


@router.get("/api/export/workbook.xlsx", dependencies=Auth)
def export_workbook():
    return _xlsx(full_workbook(), _filename("collection-mangas"))


@router.post("/api/mail", dependencies=Auth)
def mail(values: MailInput):
    if not exports.mail_enabled():
        raise HTTPException(status_code=400, detail="SMTP non configuré.")
    if values.sheet:
        columns = [c.model_dump() for c in values.sheet.columns]
        content = exports.workbook_bytes([(values.sheet.title, columns, values.sheet.rows)])
        filename = _filename(values.sheet.title)
    else:
        content, filename = full_workbook(), _filename("collection-mangas")
    body = values.message or "Bonjour,\n\nVoici la liste extraite de ma collection de mangas.\n"
    try:
        exports.send_mail(values.to, values.subject, body, filename, content)
    except Exception as error:  # noqa: BLE001 - message lisible pour l'utilisateur
        raise HTTPException(status_code=502, detail=f"Envoi impossible : {error}") from error
    return {"status": "sent"}


# ---- notifications ---------------------------------------------------------------------
@router.post("/api/notify/{action}", dependencies=Auth)
def notify_action(action: Literal["test", "releases", "digest", "budget"]):
    if not notify.enabled():
        raise HTTPException(status_code=400, detail="Webhook Discord non configuré (Réglages → Compte et intégrations).")
    try:
        if action == "test":
            notify.send_test()
            return {"sent": 1}
        if action == "releases":
            return {"sent": notify.notify_releases()}
        if action == "budget":
            notify.monthly_digest()
            return {"sent": 1}
        return {"sent": notify.upcoming_digest()}
    except notify.NotifyError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
