"""Sauvegarder et restaurer : instantanés vérifiés, planification, copie chiffrée."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
