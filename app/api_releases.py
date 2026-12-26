"""Versions publiées sur GitHub : vérification, téléchargement et cache de l'APK."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
