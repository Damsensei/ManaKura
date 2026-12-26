"""Importer et exporter une collection : CSV MangaTrack, correspondance de colonnes, formats tiers."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
