"""Vente des exemplaires en double : mise en vente, vente, annulation (app/sales.py)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from . import auth, sales, timeutil
from .schemas import BaseModel, Field, field_validator

router = APIRouter(prefix="/api/ventes")
Auth = [Depends(auth.require_user)]
DAY = r"^\d{4}-\d{2}-\d{2}$"
MANY = 500


def _guard(function, *args):
    try:
        return sales.with_session(function, *args)
    except sales.Conflict as error:
        return JSONResponse({"detail": str(error), "conflicts": error.conflicts}, status_code=409)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


class CopiesInput(BaseModel):
    copies: list[str] = Field(min_length=1, max_length=MANY)


class AnnounceInput(CopiesInput):
    asking_price: Optional[float] = Field(default=None, ge=0, le=100000)
    channel: Optional[str] = Field(default=None, max_length=120)


class SaleItem(BaseModel):
    copy_uid: str = Field(min_length=1, max_length=80, alias="copy")  # `copy` est une méthode des modèles Pydantic
    price: Optional[float] = Field(default=None, ge=0, le=100000)
    sold_at: Optional[str] = Field(default=None, pattern=DAY)
    fees: float = Field(default=0, ge=0, le=100000)
    channel: Optional[str] = Field(default=None, max_length=120)

    _day = field_validator("sold_at")(timeutil.real_day)


class SaleInput(BaseModel):
    request_id: str = Field(min_length=8, max_length=80)
    items: list[SaleItem] = Field(min_length=1, max_length=MANY)


@router.get("", dependencies=Auth)
def sale_list():
    return _guard(sales.overview)


@router.put("/annonces", dependencies=Auth)
def announce(values: AnnounceInput):
    return _guard(sales.announce, values.copies, values.asking_price, values.channel)


@router.delete("/annonces", dependencies=Auth)
def withdraw(values: CopiesInput):
    return _guard(sales.withdraw, values.copies)


@router.post("", dependencies=Auth)
def sell(values: SaleInput):
    return _guard(sales.sell, values.request_id, [item.model_dump(by_alias=True) for item in values.items])


class SaleDetails(BaseModel):
    """Prix absent ou nul : inconnu."""
    price: Optional[float] = Field(default=None, ge=0, le=100000)
    fees: float = Field(default=0, ge=0, le=100000)
    sold_at: Optional[str] = Field(default=None, pattern=DAY)
    channel: Optional[str] = Field(default=None, max_length=120)

    _day = field_validator("sold_at")(timeutil.real_day)


class SaleEdit(SaleDetails):
    seen: SaleDetails  # valeurs affichées avant la correction : une vente changée ailleurs n'est pas écrasée


@router.patch("/{uid}", dependencies=Auth)
def modify(uid: str, values: SaleEdit):
    asked = values.model_dump()
    return _guard(sales.modify, uid, asked, asked.pop("seen"))


@router.post("/{uid}/annuler", dependencies=Auth)
def cancel(uid: str):
    return _guard(sales.cancel, uid)
