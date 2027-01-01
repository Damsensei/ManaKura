"""Créateurs : fiche d'une personne, suivi par compte, alertes de nouvelles œuvres.

Clé d'un créateur : « source:identifiant » — `mangacollec:<id>`, `anilist:<id>`, ou `local:<id>` pour un auteur saisi
ici. Deux clés de même nom restent deux personnes tant que l'utilisateur ne les a pas reliées lui-même (homonymes).

Le suivi appartient au compte (`comptes.db`), jamais à une collection. Les œuvres notées dans `creator_works` viennent
seulement des sources publiques : cette table est commune aux comptes, le contenu d'une collection n'y entre pas."""
import json
import logging
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import catalog as catalog_module, config, connectors, db, enrich, library, mangacollec, notify, registry, timeutil

log = logging.getLogger("manakura.creators")
CHECK_HOURS = 24         # une lecture par créateur et par jour, au plus
CHECKS_PER_TICK = 2      # le planificateur passe chaque minute : pas de rafale vers les sources
SEND_RETRY_SECONDS = 3600
ONLINE = {"mangacollec": "MangaCollec", "anilist": "AniList"}
_KEY = re.compile(r"(mangacollec|anilist|local):([A-Za-z0-9_-]{1,80})")
_STAFF_URL = re.compile(r"https://anilist\.co/staff/(\d+)")
LANGUAGES = {"JP": "ja", "KR": "ko", "CN": "zh", "TW": "zh"}
LANGUAGE_LABELS = {"fr": "Français", "ja": "Japonais", "ko": "Coréen", "zh": "Chinois"}
FORMATS = {"MANGA": "Manga", "NOVEL": "Roman", "ONE_SHOT": "One-shot"}
STAFF_QUERY = """
query ($id: Int) {
  Staff(id: $id) {
    id siteUrl name { full native alternative }
    staffMedia(type: MANGA, sort: [START_DATE_DESC], perPage: 25) {
      pageInfo { hasNextPage }
      edges { staffRole node { id siteUrl format countryOfOrigin title { romaji english native } startDate { year month day } } }
    }
  }
}"""
_send_after = {}   # compte -> instant du prochain essai d'envoi après un échec


def _stamp():
    """Instant UTC à la microseconde : « vu avant ou après le début du suivi » se compare en texte."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _due():
    """Une page lue après cet instant est encore à jour."""
    return (datetime.now(timezone.utc) - timedelta(hours=CHECK_HOURS)).isoformat(timespec="microseconds")


def split(key):
    found = _KEY.fullmatch(key or "")
    if not found:
        raise LookupError("Créateur inconnu.")
    return found[1], found[2]


def key_of(author_id):
    return ("local:" if library.is_local(author_id) else "mangacollec:") + author_id


def staff_key(url):
    found = _STAFF_URL.match(url or "")
    return f"anilist:{found[1]}" if found else None


# ---- lecture des sources ----------------------------------------------------------------------
def _meta(key):
    return json.loads(registry.get_meta("createur:" + key) or "{}")


def fetch(key, client=None, opener=None):
    """Lit la page d'un créateur chez sa source ; note ses œuvres. Lève EnrichError ou SourceError."""
    source, identifier = split(key)
    if source == "local":
        return
    if not connectors.is_enabled(source):
        raise enrich.EnrichError(f"{ONLINE[source]} est désactivé dans cette collection (Paramètres › Services connectés).")
    person, works = (_from_mangacollec(identifier, client) if source == "mangacollec" else _from_anilist(identifier, opener))
    now = _stamp()
    with registry.session() as connection:
        for work in works:
            connection.execute(
                """INSERT INTO creator_works(creator_key, work_key, role, title, released_on, language, kind, source, url, first_seen)
                   VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(creator_key, work_key, role) DO UPDATE SET title=excluded.title,
                   released_on=excluded.released_on, language=excluded.language, kind=excluded.kind, url=excluded.url""",
                (key, work["key"], work["role"], work["title"], work["released_on"], work["language"], work["kind"], source, work["url"], now))
        connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)",
                           ("createur:" + key, json.dumps({**person, "checked_at": now}, ensure_ascii=False)))


def _from_mangacollec(identifier, client=None):
    client = client or mangacollec.Client()
    store = client.author(identifier)
    rows = lambda name: {r["id"]: r for r in mangacollec.records(store, name)}  # noqa: E731
    author, series, jobs, types = rows("authors").get(identifier), rows("series"), rows("jobs"), rows("types")
    if not author:
        raise mangacollec.SourceError("Créateur introuvable sur MangaCollec.")
    editions, first = rows("editions"), {}
    for volume in mangacollec.records(store, "volumes"):
        edition, day = editions.get(volume.get("edition_id")), volume.get("release_date")
        if edition and day:
            first[edition["series_id"]] = min(first.get(edition["series_id"], day), day)
    works = [{"key": f"mangacollec:{s['id']}", "title": s.get("title") or "?", "role": (jobs.get(t.get("job_id")) or {}).get("title") or "",
              "released_on": first.get(s["id"]), "language": "fr", "kind": (types.get(s.get("type_id")) or {}).get("title"),
              "url": f"{config.MANGACOLLEC_BASE}/series/{s['id']}"}
             for t in mangacollec.records(store, "tasks") if t.get("author_id") == identifier and (s := series.get(t.get("series_id")))]
    client.accepted()
    return {"name": catalog_module.author_label({"first_name": author.get("first_name"), "name": author.get("name")}), "aliases": [],
            "url": f"{config.MANGACOLLEC_BASE}/authors/{identifier}", "more": False}, works


def _from_anilist(identifier, opener=None):
    request = urllib.request.Request(
        enrich.ANILIST_URL, method="POST", data=json.dumps({"query": STAFF_QUERY, "variables": {"id": int(identifier)}}).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": config.USER_AGENT})
    staff = (enrich._http_json(request, opener).get("data") or {}).get("Staff")
    if not staff:
        raise enrich.EnrichError("Créateur introuvable sur AniList.")
    name, media, works = staff.get("name") or {}, staff.get("staffMedia") or {}, []
    for edge in media.get("edges") or []:
        node = edge.get("node") or {}
        title, start = node.get("title") or {}, node.get("startDate") or {}
        parts = [start.get("year"), start.get("month"), start.get("day")]
        known = parts[:next((i for i, p in enumerate(parts) if not p), 3)]
        works.append({"key": f"anilist:{node['id']}", "title": title.get("romaji") or title.get("english") or title.get("native") or "?",
                      "role": edge.get("staffRole") or "", "released_on": "-".join(f"{p:02d}" for p in known) or None,
                      "language": LANGUAGES.get(node.get("countryOfOrigin")), "kind": FORMATS.get(node.get("format")), "url": node.get("siteUrl")})
    aliases = [a for a in [name.get("native"), *(name.get("alternative") or [])] if a]
    return {"name": name.get("full") or name.get("native") or "?", "aliases": aliases, "url": staff.get("siteUrl"),
            "more": bool((media.get("pageInfo") or {}).get("hasNextPage"))}, works


def _fetch_all(keys, client=None, opener=None, auto=False):
    errors = []
    client = client or mangacollec.Client(auto=auto)  # commun : une page illisible arrête les suivantes
    for key in keys:
        try:
            fetch(key, client, opener)
        except (enrich.EnrichError, mangacollec.SourceError) as error:
            errors.append({"key": key, "source": ONLINE[split(key)[0]], "message": str(error)})
    return errors


# ---- suivi --------------------------------------------------------------------------------------
def _follow_row(row):
    return {"key": row["creator_key"], "name": row["name"], "sources": json.loads(row["sources"]), "seeded_at": row["seeded_at"],
            "created_at": row["created_at"], "checked_at": row["checked_at"], **{k: json.loads(row[k] or "[]") for k in ("roles", "languages", "kinds")}}


def _follows(user_id):
    with registry.session() as connection:
        return [_follow_row(r) for r in connection.execute("SELECT * FROM creator_follows WHERE user_id=? ORDER BY name COLLATE NOCASE", (user_id,))]


def _follow_of(user_id, key):
    """Suivi dont cette clé est la principale ou une source reliée."""
    return next((f for f in _follows(user_id) if f["key"] == key or key in f["sources"]), None)


def follow(user_id, key, linked=(), roles=(), languages=(), kinds=(), client=None, opener=None):
    """Suit un créateur, ou met à jour ses filtres et ses fiches reliées.

    Le premier suivi enregistre ce qui existe déjà, sans alerter. `sources` garde, par fiche, l'instant où cet état de
    départ a été posé : relier une fiche plus tard, ou retrouver une source en panne, n'annonce pas tout son passé."""
    known = _follow_of(user_id, key)
    main = known["key"] if known else key
    name = known["name"] if known else _name(user_id, key)
    if not name:
        raise LookupError("Créateur inconnu.")
    keys = list(dict.fromkeys([main, *linked]))[:6]
    for other in keys:
        split(other)
        if other != main and not _name(user_id, other):
            raise LookupError("Fiche à relier inconnue.")
    old = known["sources"] if known else {}
    errors = _fetch_all([k for k in keys if not old.get(k) and (_meta(k).get("checked_at") or "") < _due()], client, opener)
    failed, now = {e["key"] for e in errors}, _stamp()
    sources = {k: old.get(k) or (None if k in failed else now) for k in keys}
    encode = lambda values: json.dumps(sorted({str(v)[:80] for v in values})[:40], ensure_ascii=False)  # noqa: E731
    with registry.session() as connection:
        connection.execute(
            """INSERT INTO creator_follows(user_id, creator_key, name, sources, roles, languages, kinds, created_at, seeded_at)
               VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id, creator_key) DO UPDATE SET sources=excluded.sources, roles=excluded.roles,
               languages=excluded.languages, kinds=excluded.kinds, seeded_at=excluded.seeded_at""",
            (user_id, main, name, json.dumps(sources), encode(roles), encode(languages), encode(kinds), now,
             None if None in sources.values() else min(sources.values())))
    return {"key": main, "errors": errors}


def unfollow(user_id, key):
    found = _follow_of(user_id, key)
    if not found:
        raise LookupError("Vous ne suivez pas ce créateur.")
    with registry.session() as connection:
        connection.execute("DELETE FROM creator_follows WHERE user_id=? AND creator_key=?", (user_id, found["key"]))


# ---- fiche --------------------------------------------------------------------------------------
def _accessible(user_id):
    """Ni archivées, ni illisibles : une base abîmée ne coupe pas le suivi des autres. Ni seulement consultées : de
    celles-là, on ne voit que la vitrine."""
    return [c for c in registry.visible(user_id) if c["role"] != "lecteur" and not c["archived_at"] and registry.readable(c["id"])]


def _staff(connection):
    """Équipe AniList déjà en cache dans la collection courante : {clé: (nom, nom d'origine)}."""
    found = {}
    for (payload,) in connection.execute("SELECT payload FROM book_info WHERE source='anilist' AND status='ok' AND payload IS NOT NULL"):
        for person in json.loads(payload).get("staff") or []:
            key = staff_key(person.get("url"))
            if key:
                found[key] = (person.get("name") or "?", person.get("native"))
    return found


def _people(user_id):
    """{clé: noms} des créateurs connus dans les collections de cette personne, et nulle part ailleurs."""
    people = {}
    for collection in _accessible(user_id):
        with db.use(collection["id"]), db.session() as connection:
            for row in connection.execute("SELECT * FROM authors"):
                people.setdefault(key_of(row["id"]), []).append(catalog_module.author_label(row))
            for key, names in _staff(connection).items():
                people.setdefault(key, []).extend(n for n in names if n)
    return {key: list(dict.fromkeys(names)) for key, names in people.items()}


def _name(user_id, key):
    names = _people(user_id).get(key)
    found = _follow_of(user_id, key)
    return names[0] if names else (found["name"] if found else (_meta(key).get("name") if split(key)[0] != "local" else None))


def search(user_id, query, limit=20):
    words = catalog_module.normalize(query).split()
    if not words:
        return []
    followed = {k for f in _follows(user_id) for k in (f["key"], *f["sources"])}
    found = [{"key": key, "name": names[0], "source": source_label(key), "followed": key in followed} for key, names in _people(user_id).items()
             if any(all(w in catalog_module.normalize(n) for w in words) for n in names)]
    return sorted(found, key=lambda p: (not p["followed"], catalog_module.normalize(p["name"]), p["key"]))[:limit]


def source_label(key):
    return ONLINE.get(split(key)[0], "Saisi ici")


def sheet(user_id, key):
    """Fiche d'un créateur : œuvres connues, présence dans les collections accessibles, parutions. Aucun appel réseau."""
    split(key)
    known, people = _follow_of(user_id, key), _people(user_id)
    keys = [known["key"], *(k for k in known["sources"] if k != known["key"])] if known else [key]
    metas = {k: _meta(k) for k in keys if split(k)[0] != "local"}
    name = _name(user_id, keys[0])
    if not name:
        raise LookupError("Créateur inconnu.")
    works = {}
    with registry.session() as connection:
        marks = ",".join("?" * len(keys))
        for row in connection.execute(f"SELECT * FROM creator_works WHERE creator_key IN ({marks})", keys):  # noqa: S608 - marques
            work = works.setdefault(row["work_key"], {"key": row["work_key"], "title": row["title"], "roles": [], "released_on": row["released_on"],
                                                      "language": row["language"], "kind": row["kind"], "source": ONLINE.get(row["source"], row["source"]),
                                                      "url": row["url"], "first_seen": row["first_seen"], "collections": []})
            work["roles"] += [row["role"]] if row["role"] and row["role"] not in work["roles"] else []
    releases = _in_collections(user_id, keys, works)
    names = {catalog_module.normalize(n) for k in keys for n in people.get(k, [name])} - {""}
    same_name = [{"key": k, "name": n[0], "source": source_label(k)} for k, n in people.items()
                 if k not in keys and any(catalog_module.normalize(x) in names for x in n)]
    aliases = [a for k in keys for a in [*people.get(k, []), *metas.get(k, {}).get("aliases", [])] if a != name]
    rows = sorted(works.values(), key=lambda w: (w["released_on"] or "", w["title"]), reverse=True)
    choices = lambda field: sorted({w[field] for w in rows if w[field]})  # noqa: E731
    checked = [m.get("checked_at") for m in metas.values()]
    return {"key": keys[0], "name": name, "aliases": list(dict.fromkeys(aliases))[:12],
            "sources": [{"key": k, "source": source_label(k), "url": metas.get(k, {}).get("url"), "checked_at": metas.get(k, {}).get("checked_at"),
                         "online": split(k)[0] in ONLINE, "enabled": split(k)[0] in ONLINE and connectors.is_enabled(split(k)[0]),
                         "more": metas.get(k, {}).get("more", False)} for k in keys],
            "checked_at": min(checked) if checked and all(checked) else None,
            "works": rows, "releases": releases, "same_name": same_name[:12],
            "follow": {k: known[k] for k in ("roles", "languages", "kinds", "seeded_at", "created_at")} if known else None,
            "choices": {"roles": sorted({r for w in rows for r in w["roles"]}), "kinds": choices("kind"),
                        "languages": [{"id": x, "label": LANGUAGE_LABELS.get(x, x)} for x in choices("language")]}}


def _in_collections(user_id, keys, works):
    """Complète `works` avec les séries des collections accessibles ; rend les parutions récentes et à venir."""
    today = timeutil.today()
    since = (timeutil.now() - timedelta(days=60)).date().isoformat()
    releases = {}
    ids = {k.split(":", 1)[1] for k in keys if not k.startswith("anilist:")}
    anilist = {k for k in keys if k.startswith("anilist:")}
    for collection in _accessible(user_id):
        with db.use(collection["id"]), db.session() as connection:
            cat = catalog_module.Catalog(connection)
            credits = {}
            for series_id, people in cat.series_authors.items():
                for author_id, job in people:
                    if author_id in ids:
                        credits.setdefault(series_id, []).append(job)
            # Correspondance AniList de la série : la même œuvre n'est pas listée deux fois.
            media = {f"anilist:{r['anilist_id']}": r["series_id"] for r in connection.execute(
                "SELECT series_id, anilist_id FROM series_info WHERE anilist_id IS NOT NULL")} if anilist else {}
        for work_key, series_id in media.items():
            if work_key in works and series_id in cat.series:
                credits.setdefault(series_id, []).extend(works[work_key]["roles"])
        for series_id, roles in credits.items():
            series = cat.series.get(series_id)
            if not series:
                continue
            work_key = f"mangacollec:{series_id}" if not library.is_local(series_id) else f"local:{series_id}"
            linked = next((k for k, s in media.items() if s == series_id and k in works), None)
            if work_key not in works and linked:
                work_key = linked
            work = works.setdefault(work_key, {"key": work_key, "title": series["title"], "roles": [], "released_on": None, "language": "fr",
                                               "kind": cat.types.get(series.get("type_id")), "source": "Vos collections", "url": None,
                                               "first_seen": None, "collections": []})
            work["roles"] += [r for r in dict.fromkeys(roles) if r and r not in work["roles"]]
            if series_id in cat.collection_series:
                work["collections"].append({"id": collection["id"], "name": collection["name"], "series_id": series_id,
                                            "owned": cat.owned_by_series.get(series_id, 0)})
            elif collection["id"] == db.COLLECTION.get():
                work["series_id"] = series_id
            for edition in cat.editions_by_series.get(series_id, []):
                for volume in cat.volumes_by_edition.get(edition["id"], []):
                    if (volume["release_date"] or "") >= since:
                        releases.setdefault(volume["id"], {
                            "series": series["title"], "edition": edition.get("title"), "number": volume["number"], "title": volume["title"],
                            "date": volume["release_date"], "upcoming": volume["release_date"] > today,
                            "publisher": cat.publishers.get(edition["publisher_id"]),
                            "source": "Saisie locale" if library.is_local(volume["id"]) else ONLINE["mangacollec"]})
    return sorted(releases.values(), key=lambda r: (r["date"], r["series"], r["number"] or 0))[:60]


def refresh(user_id, key, client=None, opener=None):
    known = _follow_of(user_id, key)
    keys = list(known["sources"]) if known else [key]
    if not known and not _name(user_id, key):
        raise LookupError("Créateur inconnu.")
    errors = _fetch_all(keys, client, opener)
    if known:
        _evaluate(known, user_id, {e["key"] for e in errors})
    return {**sheet(user_id, key), "errors": errors}


# ---- alertes ------------------------------------------------------------------------------------
def _matches(follow_, rows):
    """Filtres du suivi. Une information absente de la source ne fait pas taire l'alerte."""
    normalize = catalog_module.normalize
    roles = {normalize(r["role"]) for r in rows if r["role"]}
    wanted = {normalize(r) for r in follow_["roles"]}
    if wanted and roles and not wanted & roles:
        return False
    return all(not follow_[field] or not rows[0][column] or rows[0][column] in follow_[field]
               for field, column in (("languages", "language"), ("kinds", "kind")))


def _evaluate(follow_, user_id, failed=()):
    """Alertes d'un suivi : œuvres apparues après son état de départ. Une source jamais lue pose d'abord cet état."""
    sources, now = dict(follow_["sources"]), _stamp()
    fresh = [k for k in sources if not sources[k] and k not in failed and (_meta(k).get("checked_at") or split(k)[0] == "local")]
    with registry.session() as connection:
        every = {k: at for r in connection.execute("SELECT sources FROM creator_follows WHERE user_id=?", (user_id,))
                 for k, at in json.loads(r["sources"]).items() if at}
        for key, seeded in sources.items():
            if not seeded:
                continue
            grouped = {}
            for row in connection.execute("SELECT * FROM creator_works WHERE creator_key=?", (key,)):
                grouped.setdefault(row["work_key"], []).append(row)
            for work_key, rows in grouped.items():
                if min(r["first_seen"] for r in rows) <= seeded or not _matches(follow_, rows):
                    continue
                # Déjà connue par un autre créateur suivi : crédit ajouté à une œuvre ancienne, pas une nouveauté.
                if any(r["creator_key"] in every and r["first_seen"] <= every[r["creator_key"]] for r in connection.execute(
                        "SELECT creator_key, first_seen FROM creator_works WHERE work_key=?", (work_key,))):
                    continue
                _alert(connection, user_id, work_key, rows[0], follow_["name"], now)
        if fresh:
            sources.update(dict.fromkeys(fresh, now))
        connection.execute("UPDATE creator_follows SET sources=?, seeded_at=?, checked_at=? WHERE user_id=? AND creator_key=?",
                           (json.dumps(sources), None if None in sources.values() else min(sources.values()), now, user_id, follow_["key"]))


def _alert(connection, user_id, work_key, row, name, now):
    """Une nouveauté = une alerte par personne : même œuvre par deux créateurs ou par deux sources. Une alerte lue est
    gardée : c'est elle qui empêche de l'annoncer de nouveau."""
    title = catalog_module.normalize(row["title"]) or row["title"]
    for known in connection.execute("SELECT * FROM creator_alerts WHERE user_id=?", (user_id,)).fetchall():
        if known["work_key"] == work_key or (catalog_module.normalize(known["title"]) or known["title"]) == title:
            names = json.loads(known["creators"])
            if name not in names:
                connection.execute("UPDATE creator_alerts SET creators=? WHERE user_id=? AND work_key=?",
                                   (json.dumps([*names, name], ensure_ascii=False), user_id, known["work_key"]))
            return
    connection.execute("INSERT INTO creator_alerts(user_id, work_key, title, creators, created_at) VALUES(?,?,?,?,?)",
                       (user_id, work_key, row["title"], json.dumps([name], ensure_ascii=False), now))


def overview(user_id):
    with registry.session() as connection:
        alerts = [{**dict(r), "creators": json.loads(r["creators"])} for r in connection.execute(
            """SELECT a.work_key, a.title, a.creators, a.created_at, a.read_at,
                      (SELECT url FROM creator_works w WHERE w.work_key=a.work_key LIMIT 1) AS url,
                      (SELECT source FROM creator_works w WHERE w.work_key=a.work_key LIMIT 1) AS source,
                      (SELECT released_on FROM creator_works w WHERE w.work_key=a.work_key LIMIT 1) AS released_on
               FROM creator_alerts a WHERE a.user_id=? ORDER BY a.created_at DESC LIMIT 100""", (user_id,))]
    for alert in alerts:
        alert["source"] = ONLINE.get(alert["source"], alert["source"])
    follows = _follows(user_id)
    for row in follows:
        row["sources"] = [{"key": k, "source": source_label(k), "ready": bool(at)} for k, at in row["sources"].items()]
    return {"follows": follows, "alerts": alerts, "unread": sum(not a["read_at"] for a in alerts),
            "connectors": [{"id": c, "name": n, "enabled": connectors.is_enabled(c)} for c, n in ONLINE.items()]}


def mark_read(user_id, work_key=None):
    with registry.session() as connection:
        connection.execute("UPDATE creator_alerts SET read_at=? WHERE user_id=? AND read_at IS NULL AND (? IS NULL OR work_key=?)",
                           (_stamp(), user_id, work_key, work_key))


# ---- tâche périodique ---------------------------------------------------------------------------
def tick(client=None, opener=None):
    """Appelée par le planificateur : relit quelques créateurs suivis, puis envoie les alertes.

    Chaque lecture se fait avec les connecteurs d'une collection possédée par la personne qui suit, et l'envoi avec son
    propre Discord : jamais les réglages d'une collection seulement partagée avec elle."""
    with registry.session() as connection:
        users = [r["user_id"] for r in connection.execute(
            "SELECT DISTINCT f.user_id FROM creator_follows f JOIN users u ON u.id=f.user_id WHERE u.disabled_at IS NULL")]
    due = _due()
    left = CHECKS_PER_TICK
    for user_id in users:
        owned = [c["id"] for c in _accessible(user_id) if c["role"] == "proprietaire"]
        for row in _follows(user_id):
            failed = set()
            for key in row["sources"]:
                last = _meta(key).get("checked_at") or ""
                tried = registry.get_meta("createur-essai:" + key) or ""
                if split(key)[0] == "local" or max(last, tried) >= due:
                    continue
                home = next((c for c in owned if _enabled_in(c, split(key)[0])), None)
                if left <= 0 or not home:
                    failed.add(key)
                    continue
                left -= 1
                registry.set_meta("createur-essai:" + key, _stamp())  # une source en panne n'est pas rappelée chaque minute
                with db.use(home):
                    failed |= {e["key"] for e in _fetch_all([key], client, opener, auto=True)}
            if None in row["sources"].values() or any((_meta(k).get("checked_at") or "") > (row["checked_at"] or "") for k in row["sources"]):
                _evaluate(row, user_id, failed)
        _send(user_id, owned, opener)


def _enabled_in(collection, connector):
    with db.use(collection):
        return connectors.is_enabled(connector)


def _send(user_id, owned, opener=None):
    if _send_after.get(user_id, 0) > time.monotonic():
        return
    with registry.session() as connection:
        rows = connection.execute("SELECT * FROM creator_alerts WHERE user_id=? AND sent_at IS NULL AND read_at IS NULL ORDER BY created_at LIMIT 10",
                                  (user_id,)).fetchall()
    for collection in owned if rows else ():
        with db.use(collection):
            with db.session() as connection:
                if not notify.enabled(connection) or not connectors.is_enabled("discord", connection):
                    continue
            try:
                notify.notify_creators([{"title": r["title"], "creators": json.loads(r["creators"])} for r in rows], opener)
            except notify.NotifyError:
                log.warning("Alertes de créateurs non envoyées, nouvel essai plus tard")
                _send_after[user_id] = time.monotonic() + SEND_RETRY_SECONDS
                return
        with registry.session() as connection:
            connection.executemany("UPDATE creator_alerts SET sent_at=? WHERE user_id=? AND work_key=?",
                                   [(_stamp(), user_id, r["work_key"]) for r in rows])
        return
