from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import config


def now():
    return datetime.now(ZoneInfo(config.TZ))


def now_iso():
    return now().isoformat(timespec="seconds")


def real_day(value):
    """Validation d'une saisie : date AAAA-MM-JJ qui existe (le 45 ne passe pas), ou rien."""
    if value:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError("cette date n'existe pas") from None
    return value


def past_day(value):
    """Jour d'un geste enregistré sur l'appareil puis envoyé plus tard : gardé s'il est passé et existe, sinon None (aujourd'hui)."""
    try:
        return value if value and date.fromisoformat(value).isoformat() < today() else None
    except ValueError:
        return None


def today():
    return now().date().isoformat()
