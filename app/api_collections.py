"""Comptes, profils, collections et droits (app/registry.py)."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
