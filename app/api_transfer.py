"""Importer et exporter une collection : CSV ManaKura, correspondance de colonnes, formats tiers."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, features, timeutil, transfer, transfer_csv, transfer_format
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]


def _guard(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except transfer.Expired as error:
        raise HTTPException(status_code=410, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except transfer.Conflict as error:
        return JSONResponse({"detail": str(error), "preview": error.preview}, status_code=409)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


class PreviewInput(BaseModel):
    mapping: dict[str, str] | None = None
    options: dict[str, bool] | None = None
    choices: dict[str, str] | None = None


class ConfirmInput(BaseModel):
    accept_incomplete: bool = False


class ProfileInput(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    headers: list[str] = Field(max_length=500)
    mapping: dict[str, str]
    options: dict[str, bool] = {}


class FormatInput(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=transfer_format.MAX_TEXT)


@router.get("/api/transfert", dependencies=Auth)
def overview():
    return transfer.overview()


@router.get("/api/transfert/export.csv", dependencies=Auth)
def export(series: str = "", format: Literal["manakura", "isbn"] = "manakura"):
    chosen = [s for s in series.split(",") if s]
    name = f"manakura-{'isbn' if format == 'isbn' else 'collection'}{'-selection' if chosen else ''}-{timeutil.today()}.csv"
    return Response(transfer.export(format, chosen), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.post("/api/transfert/import", dependencies=Auth)
async def open_file(request: Request, name: str = "fichier", format: str = ""):
    """`format` : nom d'un format décrit ; vide = export ManaKura reconnu, sinon colonnes à associer."""
    body = await features._body(request, transfer_csv.MAX_MB)
    return await run_in_threadpool(_guard, transfer.open_file, body, name, format or None)


@router.post("/api/transfert/import/{token}/apercu", dependencies=Auth)
def preview(token: str, values: PreviewInput):
    return _guard(transfer.preview, token, values.mapping, values.options, values.choices)


@router.post("/api/transfert/import/{token}/confirmer", dependencies=Auth)
def confirm(token: str, values: ConfirmInput):
    return _guard(transfer.confirm, token, values.accept_incomplete)


@router.delete("/api/transfert/import/{token}", dependencies=Auth)
def cancel(token: str):
    return _guard(transfer.cancel, token) or {"status": "ok"}


@router.post("/api/transfert/annuler/{import_id}", dependencies=Auth)
def undo(import_id: int):
    return _guard(transfer.undo, import_id)


@router.post("/api/transfert/profils", dependencies=Auth)
def save_profile(values: ProfileInput):
    return _guard(transfer.save_profile, values.name, values.headers, values.mapping, values.options)


@router.delete("/api/transfert/profils", dependencies=Auth)
def delete_profile(name: str):
    return _guard(transfer.delete_profile, name) or {"status": "ok"}


@router.post("/api/transfert/formats", dependencies=Auth)
def save_format(values: FormatInput):
    return _guard(transfer.save_format, values.name, values.text)


@router.delete("/api/transfert/formats", dependencies=Auth)
def delete_format(name: str):
    return _guard(transfer.delete_format, name) or {"status": "ok"}
