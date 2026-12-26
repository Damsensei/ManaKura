"""Prix, boutiques et lecture d'une édition (extrait de main.py, audit 2026-12)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, catalog, connectors, db, pricing, reading, shops

router = APIRouter()
Auth = [Depends(auth.require_user)]


# ---- prix et boutiques ----------------------------------------------------------
def _volume_view(connection, volume_id):
    data = catalog.Catalog(connection)
    volume = data.volumes.get(volume_id)
    if not volume:
        raise HTTPException(status_code=404, detail="Tome inconnu.")
    return data.volume_view(volume, data.edition_view(volume["edition_id"])), data.settings["shops"]


def _prices(connection, volume_id):
    return [dict(r) for r in connection.execute("SELECT * FROM prices WHERE volume_id=? ORDER BY price", (volume_id,))]


@router.get("/api/volumes/{volume_id}/shops", dependencies=Auth)
def volume_shops(volume_id: str):
    with db.session() as connection:
        volume, shop_list = _volume_view(connection, volume_id)
        return {"volume": volume, "links": shops.links(volume, shop_list), "prices": _prices(connection, volume_id)}


class PriceCheckInput(BaseModel):
    volume_ids: list[str] = Field(min_length=1, max_length=15)


@router.post("/api/prices/check", dependencies=Auth, deprecated=True)
def check_prices(values: PriceCheckInput):
    """Relevé à la demande (≤ 15 tomes par appel) par le chemin poli d'app/pricing.py :
    robots.txt, délai par domaine, redirections revérifiées, garde SSRF.
    Déprécié (plus appelé par l'interface) : GET /api/volumes/{id}/prices?refresh=1, POST /api/prices/refresh."""
    if not connectors.is_enabled("shops"):
        raise HTTPException(status_code=409, detail="Connecteur « Boutiques » désactivé (Paramètres → Connecteurs).")
    results = {}
    for volume_id in dict.fromkeys(values.volume_ids):
        with db.session() as connection:
            volume, shop_list = _volume_view(connection, volume_id)
        pricing.shop_prices(volume, shop_list, refresh=True)
        with db.session() as connection:
            results[volume_id] = _prices(connection, volume_id)
    return results


class ReadingInput(BaseModel):
    read_upto: Optional[int] = Field(default=None, ge=0, le=10000)


@router.put("/api/editions/{edition_id}/reading", dependencies=Auth, deprecated=True)
def edition_reading(edition_id: str, values: ReadingInput):
    """« Lu jusqu'au tome N » (0 = rien lu) ; null = lecture non suivie pour cette édition.
    Déprécié (plus appelé par l'interface) : POST /api/volumes/{id}/read et /read-until."""
    # Tome par tome (dates de lecture) : app/reading.py tient aussi « reading » à jour.
    return reading.set_upto(edition_id, values.read_upto)


class EditionPriceInput(BaseModel):
    unit_price: Optional[float] = Field(default=None, ge=0, le=1000)


@router.put("/api/editions/{edition_id}/price", dependencies=Auth)
def edition_price(edition_id: str, values: EditionPriceInput):
    with db.session() as connection:
        if values.unit_price is None:
            connection.execute("DELETE FROM edition_prices WHERE edition_id=?", (edition_id,))
        else:
            connection.execute("INSERT OR REPLACE INTO edition_prices VALUES(?,?)", (edition_id, values.unit_price))
    return {"status": "ok"}
