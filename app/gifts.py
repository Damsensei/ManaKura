"""Fichiers de la liste cadeaux (Achats › Envies › Partager) : PDF à lire ou imprimer, CSV pour un tableur.

Mêmes articles que la page privée `/gift/{token}` (app/features.py, `_gift_items`)."""
import re

from . import catalog, exports, pdf, timeutil

DEFAULT_TITLE = "Idées cadeaux mangas"
MIME = {"pdf": "application/pdf", "csv": "text/csv"}


def filename(title, kind):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", catalog.normalize(title)).strip("-") or "idees-cadeaux"
    return f"{slug[:60]}-{timeutil.today()}.{kind}"


def _date(value):
    """« 2026-12-26 » → « 26/12/2026 » (date partielle laissée telle quelle)."""
    return "/".join(reversed(value.split("-"))) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or "") else value or ""


def _euros(value):
    return f"{value:.2f}".replace(".", ",")


def _shop_url(link):
    return link.get("buy_url") or link["url"]


def _csv(title, items):
    shops = list(dict.fromkeys(link["name"] for item in items for link in item["links"]))
    rows = []
    for item in items:
        urls = {link["name"]: _shop_url(link) for link in item["links"]}
        rows.append([item["label"], _euros(item["price"]) if item["price"] else "", "oui" if item["priority"] == 1 else "",
                     item["isbn"] or "", _date(item["release"]), item["note"] or "", *(urls.get(name, "") for name in shops)])
    return exports.csv_bytes(["Titre", "Prix indicatif (€)", "Très attendu", "ISBN", "Sortie", "Note", *shops], rows)


def _pdf(title, items):
    document = pdf.Document(title)
    muted = (0.4, 0.4, 0.45)
    document.text(title, size=20, bold=True)
    document.text(f"{len(items)} idée{'s' if len(items) > 1 else ''} · liste du {_date(timeutil.today())} · "
                  "prix indicatifs. Prévenez les autres pour éviter les doublons.", size=9, color=muted)
    document.space(10)
    for item in items:
        document.ensure(75)
        document.rule()
        document.space(4)
        document.text(item["label"], size=12, bold=True)
        details = ["très attendu" if item["priority"] == 1 else "", f"environ {_euros(item['price'])} €" if item["price"] else "",
                   f"ISBN {item['isbn']}" if item["isbn"] else "", f"sortie {_date(item['release'])}" if item["release"] else ""]
        if any(details):
            document.text(" · ".join(d for d in details if d), size=9, color=muted)
        if item["note"]:
            document.text(item["note"], size=10)
        if item["links"]:
            document.links([(link["name"], _shop_url(link)) for link in item["links"]])
        document.space(12)
    priced = [item["price"] for item in items if item["price"]]
    if priced:
        document.ensure(30)
        document.rule()
        document.text(f"Total indicatif : {_euros(sum(priced))} €" + (f" ({len(items) - len(priced)} sans prix)" if len(priced) < len(items) else ""), size=11, bold=True)
    return document.render()


def build(kind, title, items):
    return {"pdf": _pdf, "csv": _csv}[kind](title, items)
