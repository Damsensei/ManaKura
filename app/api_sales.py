"""Vente des exemplaires en double : mise en vente, vente, annulation."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
