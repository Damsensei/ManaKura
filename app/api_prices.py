"""Boutiques d'un tome et prix saisi d'une édition (extrait de main.py, audit 2026-12)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, catalog, db, shops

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


class BasketInput(BaseModel):
    volume_ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/api/shops/basket", dependencies=Auth)
def shops_basket(values: BasketInput):
    """Adresses pour commander plusieurs tomes en ligne (aucune requête vers les boutiques)."""
    with db.session() as connection:
        data = catalog.Catalog(connection)
        found = [data.volumes[i] for i in dict.fromkeys(values.volume_ids) if i in data.volumes]
        views = [data.volume_view(v, data.edition_view(v["edition_id"])) for v in found]
        return {"shops": shops.basket(views, data.settings["shops"])}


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
