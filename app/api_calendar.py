"""Abonnement agenda : flux .ics public à adresse secrète (extrait de main.py, audit 2026-12)."""
import hmac
import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import auth, catalog, db, ics_feed

router = APIRouter()
Auth = [Depends(auth.require_user)]


# ---- calendrier des sorties (abonnement .ics) ------------------------------------------
# Les applications d'agenda ne savent pas se connecter : l'accès se fait par une adresse
# secrète (jeton aléatoire), révocable en la régénérant.
@router.get("/calendar/{token}.ics")
def calendar_feed(token: str):
    with db.session() as connection:
        expected = db.get_meta(connection, "calendar_token")
    if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=404)
    with db.session() as connection:
        data = catalog.Catalog(connection)
        _, volumes = data.collection()
        events = [v for v in volumes if v["state"] == "a_paraitre" and data.follows.get(v["edition_id"])]
    return Response(ics_feed.ics(events), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="sorties-mangas.ics"'})


@router.get("/api/calendar", dependencies=Auth)
def calendar_info():
    with db.session() as connection:
        return {"token": db.get_meta(connection, "calendar_token")}


class CalendarInput(BaseModel):
    action: Optional[Literal["disable"]] = None


@router.post("/api/calendar", dependencies=Auth)
def calendar_token(values: CalendarInput):
    """Crée ou régénère l'adresse ({"action": "disable"} la supprime)."""
    with db.session() as connection:
        if values.action == "disable":
            connection.execute("DELETE FROM meta WHERE key='calendar_token'")
            return {"token": None}
        token = secrets.token_urlsafe(24)
        db.set_meta(connection, "calendar_token", token)
    return {"token": token}
