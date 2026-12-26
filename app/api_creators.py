"""Fiches de créateurs et suivi de leurs nouveautés."""
from fastapi import APIRouter, Depends

from . import auth

router = APIRouter()
Auth = [Depends(auth.require_user)]
