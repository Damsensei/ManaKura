"""Vitrine d'une collection (app/vitrine.py) : pour un Viewer connecté, et par lien public sans compte.

Le lien public appartient à l'administrateur de la collection : créé, remplacé ou coupé par lui. Il se ferme aussi quand la
collection est archivée, son propriétaire désactivé, ou ses accès révoqués (app/access.py `find_secret`)."""
import html
import json
import re
import secrets
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import access, auth, config, covers, db, link, registry, shelves, timeutil, vitrine
from .schemas import BaseModel

router = APIRouter()
Auth = [Depends(auth.require_user)]
TOKEN = "showcase_token"
STATES = {"possede": "possédé", "manquant": "manquant", "a_paraitre": "à paraître", "date_inconnue": "date inconnue",
          "autre_edition": "possédé dans une autre édition", "non_suivi": "non suivi"}


@router.get("/api/vitrine", dependencies=Auth)
def showcase(request: Request):
    with db.session() as connection:
        tag = f'W/"v{db.data_version(connection)}-{timeutil.today()}"'
        headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
        if tag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        if config.PHONE and registry.role_of(auth.current_user(request)["id"], db.COLLECTION.get()) == "lecteur":  # Viewer : dernière vitrine reçue
            body = {"today": timeutil.today(), "series": [], "summaries": {}, **json.loads(db.get_meta(connection, link.COPY) or '{"waiting": true}')}
        else:
            body = {**vitrine.build(connection), "summaries": vitrine.summaries(connection)}
    return JSONResponse(body, headers=headers)


# ---- lien public ---------------------------------------------------------------------------------------
@router.get("/api/vitrine/lien", dependencies=Auth)
def link_info():
    with db.session() as connection:
        return {"token": db.get_meta(connection, TOKEN)}


class LinkInput(BaseModel):
    action: Literal["create", "disable"]


@router.post("/api/vitrine/lien", dependencies=Auth)
def link_manage(values: LinkInput):
    """`create` remplace l'adresse précédente, qui cesse aussitôt de fonctionner."""
    token = secrets.token_urlsafe(24) if values.action == "create" else None
    with db.session() as connection:
        if token:
            db.set_meta(connection, TOKEN, token)
        else:
            connection.execute("DELETE FROM meta WHERE key=?", (TOKEN,))
    return {"token": token}


def _opened(token):
    collection = access.find_secret(TOKEN, token)
    if not collection:
        raise HTTPException(status_code=404)
    return collection


@router.get("/vitrine/{token}/couverture/{name}")
def public_cover(token: str, name: str):
    """Couverture personnelle de cette collection seulement."""
    with shelves.reading(_opened(token)):
        target = covers.path_of(name)
    if target is None:
        raise HTTPException(status_code=404)
    return FileResponse(target, media_type=covers.MEDIA_TYPES[name.rsplit(".", 1)[1]], headers={"Cache-Control": "private, max-age=86400", "X-Robots-Tag": "noindex"})


def _plural(count, one, many=None):
    return f"{count} {one if count < 2 else many or one + 's'}"


def _card(item, summary, image):
    esc = html.escape
    picture = image(item["cover"])
    cover = f'<img src="{esc(picture)}" alt="" loading="lazy" referrerpolicy="no-referrer">' if picture else '<span class="cover"></span>'
    several = len(item["editions"]) > 1
    missing = " ; ".join((f'{esc(m["edition"])} : ' if several else "") + esc(m["numbers"]) for m in item["missing_numbers"])
    editions = "".join(
        f"""<h3>{esc(e["title"])} <span class="muted">{esc(e["publisher"])} · {esc(e["status_label"])}</span></h3>
        <ul class="vitrine-tomes">{"".join(f'<li data-state="{v["state"]}">Tome {v["number"] if v["number"] is not None else "?"} : {STATES[v["state"]]}{" le " + esc(v["release_date"]) if v["state"] == "a_paraitre" and v["release_date"] else ""}{" · ISBN " + esc(v["isbn"]) if v["state"] == "manquant" and v["isbn"] else ""}</li>' for v in e["volumes"])}</ul>"""
        for e in item["editions"])
    about = f'<p>{esc(summary["text"])}</p><p class="muted small">Source : {esc(summary["source"] or "")}</p>' if summary else ""
    people = " · ".join(filter(None, [", ".join(item["authors"]), ", ".join(item["publishers"])]))
    return f"""<article class="card gift-item">{cover}<div><h2>{esc(item["title"])}</h2><p class="muted">{esc(people)}</p>
        <p>{_plural(item["owned"], "tome possédé", "tomes possédés")}{f' · <strong>manquants : {missing}</strong>' if missing else " · rien ne manque" if not item["missing"] else ""}</p>
        <details><summary>Descriptif et tomes</summary>{about}{editions}</details></div></article>"""


@router.get("/vitrine/{token}", response_class=HTMLResponse)
def public_page(token: str, q: str = Query(default="", max_length=100), manquants: bool = False):
    """Page publique, sans compte ni connexion, en lecture."""
    from .features import main_asset_version
    collection = _opened(token)
    with shelves.reading(collection), db.session() as connection:
        data, texts = vitrine.build(connection), vitrine.summaries(connection)
    words = q.casefold().split()
    shown = [s for s in data["series"] if (not manquants or s["missing"])
             and all(w in " ".join([s["title"], *s["authors"], *s["publishers"]]).casefold() for w in words)]

    def image(address):
        if (address or "").startswith(covers.PREFIX):
            return f"/vitrine/{quote(token, safe='')}/couverture/{quote(address[len(covers.PREFIX):], safe='')}"
        return address if re.match(r"https?://", address or "") else None
    esc = html.escape
    name = registry.collection(collection)["name"]
    cards = "".join(_card(s, texts.get(s["id"]), image) for s in shown) or '<p class="empty">Aucune série ne correspond.</p>'
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>{esc(name)}</title><link rel="icon" href="/assets/favicon.ico">
{"".join(f'<link rel="stylesheet" href="/assets/{sheet}?v={main_asset_version()}">' for sheet in ("v4/css/fonts.css", "v4/css/tokens.css", "style.css"))}</head>
<body class="gift-body"><main><header class="page-head"><div><h1>{esc(name)}</h1>
<p class="muted">{_plural(len(data["series"]), "série")} · {_plural(sum(s["owned"] for s in data["series"]), "tome possédé", "tomes possédés")} · {_plural(sum(s["missing"] for s in data["series"]), "manquant")}. Collection en lecture seule.</p></div></header>
<form class="vitrine-form" method="get"><label>Chercher <input class="input" type="search" name="q" maxlength="100" value="{esc(q)}"></label>
<label class="vitrine-check"><input type="checkbox" name="manquants" value="true"{" checked" if manquants else ""}> Seulement les séries avec des tomes manquants</label>
<button class="btn primary" type="submit">Afficher</button></form>
<div class="gift-list">{cards}</div></main></body></html>"""
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"})
