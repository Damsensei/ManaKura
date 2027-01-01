"""Synchronisation MangaCollec -> SQLite.

Modes :
- rapide  : page collection seulement (possessions, suivis) ;
- complet : + pages série et auteur dont le cache est périmé ;
- force   : + toutes les pages série et auteur, quel que soit l'âge du cache.
"""
import json
import logging
import sqlite3
import threading
from datetime import datetime, timedelta

from . import backup, config, connectors, db, mangacollec, new_editions, rejoin, runtime, sources_diff, timeutil

log = logging.getLogger("manakura.sync")

state = db.PerCollection(running=False, mode=None, step="", done=0, total=0,
                         started_at=None, finished_at=None, error=None, new_volumes=0)
_start = threading.Lock()  # une synchronisation à la fois par collection


def _b(value):
    return None if value is None else int(bool(value))


SHRUNK = "mangacollec_shrunk"   # lecture suspecte, en attente d'une confirmation
LEVEL = "mangacollec_level"     # pseudo demandé et plus haut niveau accepté de chaque liste
_LISTS = (("possessions", "volume_id", "tomes"), ("follows", "edition_id", "éditions suivies"), ("box_possessions", "box_id", "coffrets"))


class Shrunk(mangacollec.SourceError):
    """La source ne montre presque plus rien de ce qu'elle montrait : rien n'est effacé sans l'accord de l'utilisateur."""


def _upsert(connection, table, row, once=()):
    """Insère ou met à jour ; une valeur vide n'efface jamais une valeur connue. `once` : colonnes fixées à la création."""
    changes = ", ".join(f"{c}=COALESCE(NULLIF(excluded.{c}, ''), {table}.{c})" for c in row if c != "id" and c not in once)
    connection.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))}) "  # noqa: S608 - noms internes
                       f"ON CONFLICT(id) DO UPDATE SET {changes}", tuple(row.values()))


def store_catalog(connection, store, fetched_series=None, fetched_author=None):
    """Enregistre une page. SourceChanged si une valeur n'a pas le type attendu (la transaction est alors annulée)."""
    try:
        return _store_catalog(connection, store, fetched_series, fetched_author)
    except (sqlite3.InterfaceError, sqlite3.ProgrammingError, TypeError) as error:
        raise mangacollec.SourceChanged("valeur de type inattendu dans le catalogue") from error


def _store_catalog(connection, store, fetched_series=None, fetched_author=None):
    """Insère ou met à jour toutes les entités du store ; retourne les ids des tomes nouveaux."""
    now = timeutil.now_iso()
    new_editions.remember(connection, new_editions.detect(connection, list(mangacollec.records(store, "editions"))))
    for name in ("types", "kinds", "jobs"):
        for item in mangacollec.records(store, name):
            _upsert(connection, name, {"id": item["id"], "title": item.get("title")})
    for item in mangacollec.records(store, "publishers"):
        _upsert(connection, "publishers", {"id": item["id"], "title": item.get("title"), "closed": _b(item.get("closed"))})
    for item in mangacollec.records(store, "authors"):
        _upsert(connection, "authors", {"id": item["id"], "name": item.get("name"), "first_name": item.get("first_name"),
                                        "fetched_at": now if item["id"] == fetched_author else None})
    for item in mangacollec.records(store, "series"):
        kinds = item.get("kinds_ids")
        _upsert(connection, "series", {
            "id": item["id"], "title": item.get("title"), "type_id": item.get("type_id"), "adult": _b(item.get("adult_content")),
            "kinds_ids": json.dumps(kinds) if kinds else None, "editions_count": item.get("editions_count"),
            "fetched_at": now if item["id"] == fetched_series else None})
    for item in mangacollec.records(store, "tasks"):
        _upsert(connection, "tasks", {k: item.get(k) for k in ("id", "series_id", "author_id", "job_id")})
    for item in mangacollec.records(store, "editions"):
        _upsert(connection, "editions", {
            **{k: item.get(k) for k in ("id", "series_id", "title", "publisher_id", "parent_edition_id", "volumes_count", "last_volume_number")},
            "commercial_stop": _b(item.get("commercial_stop")), "not_finished": _b(item.get("not_finished")),
            "follow_count": item.get("follow_editions_count")})
    known = {row[0] for row in connection.execute("SELECT id FROM volumes")}
    new = []
    for item in mangacollec.records(store, "volumes"):
        if item["id"] not in known:
            new.append(item["id"])
        _upsert(connection, "volumes", {
            **{k: item.get(k) for k in ("id", "edition_id", "number", "title", "release_date", "isbn", "asin", "image_url", "nb_pages")},
            "not_sold": _b(item.get("not_sold")), "popularity": item.get("possessions_count"), "first_seen": now}, once=("first_seen",))
    return new


def _level(connection, table):
    """Plus grand nombre lu depuis le dernier accord : comparée à la seule lecture précédente, une page qui rétrécit un peu
    chaque jour viderait la collection sans une question. Liste changée autrement (échange, restauration) : on repart d'elle."""
    now = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608 - noms internes
    level, stored = (json.loads(db.get_meta(connection, LEVEL) or "null") or {}).get("lists", {}).get(table) or (now, now)
    return level if stored == now else now


def _keep_level(connection, collection, before, reset):
    """Après enregistrement. `reset` : baisse acceptée ou autre profil, le niveau repart de ce qui vient d'être lu."""
    lists = {}
    for table, _, _ in _LISTS:
        now = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608 - noms internes
        lists[table] = (now if reset and collection[table] is not None else max(now, before[table]), now)
    db.set_meta(connection, LEVEL, json.dumps({"user": runtime.mangacollec_user(), "lists": lists}))


def _losses(connection, collection):
    """{table: (avant, après, perdus)} pour les listes de la source qui se vident, ou fondent d'un coup ou peu à peu."""
    found = {}
    for table, key, _ in _LISTS:
        if collection[table] is None:
            continue
        before = {r[0] for r in connection.execute(f"SELECT {key} FROM {table}")}  # noqa: S608 - noms internes
        after = {r[key] for r in collection[table]}
        level = _level(connection, table)
        for total, lost in ((len(before), len(before - after)), (level, level - len(after))):
            if total and not after or lost > max(5, total // 4) or lost >= 3 and lost * 2 > total:
                found[table] = (total, len(after), lost)
                break
    return found


def _notable(connection, collection):
    """Perte trop petite pour une question, assez pour mériter une copie de la base."""
    for table, key, _ in _LISTS:
        if collection[table] is not None:
            before = {r[0] for r in connection.execute(f"SELECT {key} FROM {table}")}  # noqa: S608 - noms internes
            if len(before - {r[key] for r in collection[table]}) >= 3:
                return True
    return False


def _other_profile(connection, collection):
    """L'utilisateur a changé de pseudo depuis la dernière lecture. Le pseudo demandé fait foi : le site peut renvoyer un
    autre nom (ancien pseudo, casse), qui ferait passer chaque lecture pour un changement."""
    asked, level = runtime.mangacollec_user().casefold(), json.loads(db.get_meta(connection, LEVEL) or "null")
    if level:
        return level["user"].casefold() != asked
    old = (json.loads(db.get_meta(connection, "user") or "null") or {}).get("username")  # lu par une version antérieure
    now = (collection["user"] or {}).get("username")
    return bool(old) and old.casefold() not in (asked, (now or "").casefold())


def _check_losses(connection, collection, accept):
    """Une réponse lisible peut être fausse (page partielle, profil vidé par une panne) : la perte se confirme."""
    losses = _losses(connection, collection)
    if not losses:
        return False
    if collection["possessions"] and _other_profile(connection, collection):
        return False  # autre profil : le remplacement vient d'être confirmé à l'écran
    seen = json.loads(db.get_meta(connection, SHRUNK) or "null") or {}
    if accept and all(table in seen.get("losses", {}) and lost <= seen["losses"][table][2] for table, (_, _, lost) in losses.items()):
        return True
    names = {table: name for table, _, name in _LISTS}
    text = ", ".join(f"{names[t]} : {after} au lieu de {before}" for t, (before, after, _) in losses.items())
    error = Shrunk(f"MangaCollec montre soudain beaucoup moins de choses ({text}). Rien n'a été effacé ici. Vérifiez votre profil là-bas, puis "
                   "confirmez dans Paramètres › Connecteurs si c'est normal.")
    error.pending = {"losses": losses, "at": timeutil.now_iso()}
    raise error


def store_collection(connection, collection):
    """Remplace les listes lues. Une liste absente de la page (None) laisse celle d'avant."""
    for table, key, _ in _LISTS:
        rows = collection[table]
        if rows is None:
            continue
        connection.execute(f"DELETE FROM {table}")  # noqa: S608 - noms internes
        connection.executemany(f"INSERT OR REPLACE INTO {table} VALUES(?,?)",  # noqa: S608
                               [(r[key], _b(r.get("following", True)) if table == "follows" else r.get("created_at")) for r in rows])


def collection_series(connection):
    return [row[0] for row in connection.execute(
        """SELECT DISTINCT e.series_id FROM editions e
           WHERE e.id NOT LIKE 'local-%'
             AND e.id NOT IN (SELECT edition_id FROM local_follows WHERE following=-1)
             AND (e.id IN (SELECT edition_id FROM follows)
              OR e.id IN (SELECT edition_id FROM local_follows WHERE following=1)
              OR e.id IN (SELECT v.edition_id FROM volumes v JOIN possessions p ON p.volume_id=v.id)
              OR e.id IN (SELECT v.edition_id FROM volumes v JOIN local_possessions l ON l.volume_id=v.id WHERE l.owned=1))""")]


def has_local_collection(connection):
    return bool(connection.execute(
        "SELECT 1 FROM local_follows WHERE following=1 UNION SELECT 1 FROM local_possessions WHERE owned=1 LIMIT 1").fetchone())


def due_series(connection, force=False):
    """Séries à relire : jamais lues, ou cache périmé (plus souvent si une édition suivie est en cours)."""
    now = timeutil.now()
    due = []
    for series_id in collection_series(connection):
        row = connection.execute("SELECT fetched_at FROM series WHERE id=?", (series_id,)).fetchone()
        fetched = row["fetched_at"] if row else None
        if force or not fetched:
            due.append(series_id)
            continue
        ongoing = connection.execute(
            """SELECT 1 FROM editions e JOIN follows f ON f.edition_id=e.id
               WHERE e.series_id=? AND f.following=1 AND e.last_volume_number IS NULL
                 AND COALESCE(e.commercial_stop,0)=0 LIMIT 1""", (series_id,)).fetchone()
        age = timedelta(hours=config.SERIES_REFRESH_HOURS) if ongoing else timedelta(days=config.FINISHED_REFRESH_DAYS)
        if now - datetime.fromisoformat(fetched) > age:
            due.append(series_id)
    return due


def due_authors(connection, force=False):
    limit = (timeutil.now() - timedelta(days=config.AUTHOR_REFRESH_DAYS)).isoformat()
    series_ids = collection_series(connection)
    if not series_ids:
        return []
    marks = ",".join("?" * len(series_ids))
    rows = connection.execute(
        f"""SELECT DISTINCT a.id, a.fetched_at FROM tasks t JOIN authors a ON a.id=t.author_id
            WHERE t.series_id IN ({marks})""", series_ids).fetchall()
    return [row["id"] for row in rows if force or not row["fetched_at"] or row["fetched_at"] < limit]


def run(mode="complet", client=None, notifier=None, on_editions=None, auto=False, accept=False):
    """Exécute une synchronisation ; refuse un second lancement concurrent.

    `notifier(ids)` : nouveaux tomes suivis ; `on_editions()` : appelé après chaque synchronisation
    réussie, pour annoncer les rééditions en attente (new_editions). `auto` : lancée par le planificateur.
    `accept` : l'utilisateur confirme la forte baisse montrée par la lecture précédente (Shrunk)."""
    with _start:
        if state["running"]:
            return False
        state["running"] = True
    client = client or mangacollec.Client(auto=auto)
    started = timeutil.now_iso()
    state.update(running=True, mode=mode, step="Collection", done=0, total=1, started_at=started,
                 finished_at=None, error=None, new_volumes=0)
    new_volumes = []
    errors = []
    joined, once = [], {}  # tomes ajoutés à la main, réunis avec ceux de la source ; une copie de la base au plus
    reported = aside = 0
    try:
        with db.session() as connection:
            initial = db.get_meta(connection, "initial_sync_done") != "1"
        username = runtime.mangacollec_user()
        with db.session() as connection:
            if db.get_meta(connection, "mangacollec_disabled") == "1" or not connectors.is_enabled("mangacollec", connection):
                username = ""  # connecteur désactivé : la collection est 100 % locale
        if username:
            store = client.collection(username)
            collection = mangacollec.parse_collection(store, username)
            with db.session() as connection:
                losing = _check_losses(connection, collection, accept)
                other = _other_profile(connection, collection)
                saving = losing or _notable(connection, collection)
                level = {table: _level(connection, table) for table, _, _ in _LISTS}
            if saving:
                backup.snapshot("pre-source")  # même confirmée ou petite, la perte reste rattrapable
            with db.session() as connection:
                db.set_meta(connection, SHRUNK, "null")
                known_series = sources_diff.series_here(connection)
                new_volumes += store_catalog(connection, store)
                store_collection(connection, collection)
                _keep_level(connection, collection, level, reset=losing or other)
                db.set_meta(connection, "user", json.dumps(collection["user"], ensure_ascii=False))
                db.set_meta(connection, "last_collection_sync", timeutil.now_iso())
            client.accepted()
            joined += rejoin.run(once)
            try:
                aside = sources_diff.set_aside(known_series)
            except Exception:  # noqa: BLE001 - au pire la série apparaît deux fois, la lecture reste bonne
                log.exception("Recherche des séries déjà rangées ailleurs en échec")
            try:
                with db.session() as connection:
                    # Écarts « à reporter » désormais présents sur MangaCollec : fermés d'eux-mêmes.
                    reported = sources_diff.reconcile(connection)
            except Exception:  # noqa: BLE001 - la vérification ne doit jamais faire échouer la synchro
                log.exception("Vérification des écarts entre sources en échec")
        else:
            # Mode 100 % local : pas de profil MangaCollec, seules les pages série publiques
            # des éditions suivies localement sont relues (tomes, dates, ISBN).
            with db.session() as connection:
                if not has_local_collection(connection) and connectors.is_enabled("mangacollec", connection):
                    raise mangacollec.SourceError("Ni pseudo MangaCollec ni collection locale : rien à synchroniser.")
                db.set_meta(connection, "last_collection_sync", timeutil.now_iso())
        state["done"] = 1

        # Source non connectée : ses pages ne sont pas demandées (le refus passerait pour une erreur de lecture).
        if mode in ("complet", "force") and connectors.is_enabled("mangacollec"):
            with db.session() as connection:
                series_ids = due_series(connection, force=mode == "force")
            state.update(step="Séries", done=0, total=len(series_ids))
            for series_id in series_ids:
                try:
                    page = client.series(series_id)
                    with db.session() as connection:
                        new_volumes += store_catalog(connection, page, fetched_series=series_id)
                    client.accepted()
                    joined += rejoin.run(once)
                except mangacollec.SourceChanged:
                    raise  # les autres pages seraient illisibles aussi : une seule suffit
                except mangacollec.SourceError as error:
                    errors.append(str(error))
                state["done"] += 1

            with db.session() as connection:
                author_ids = due_authors(connection, force=mode == "force")
            state.update(step="Auteurs", done=0, total=len(author_ids))
            for author_id in author_ids:
                try:
                    page = client.author(author_id)
                    with db.session() as connection:
                        store_catalog(connection, page, fetched_author=author_id)
                except mangacollec.SourceChanged:
                    raise  # les autres pages seraient illisibles aussi : une seule suffit
                except mangacollec.SourceError as error:
                    errors.append(str(error))
                state["done"] += 1
            with db.session() as connection:
                db.set_meta(connection, "last_full_sync", timeutil.now_iso())

        with db.session() as connection:
            if initial:
                db.set_meta(connection, "initial_sync_done", "1")
                followed_new = []
            else:
                followed_new = _followed(connection, set(new_volumes) - set(joined))
        state["new_volumes"] = len(followed_new)
        if followed_new and notifier:
            notifier(followed_new)
        if on_editions and not initial:
            on_editions()
        status = "ok" if not errors else "partiel"
        detail = f"{client.requests} pages lues, {len(followed_new)} nouveaux tomes suivis"
        if joined:
            with db.session() as connection:
                marks = ",".join("?" * min(len(joined), 10))
                names = [rejoin.name(connection, v) for v in connection.execute(f"SELECT * FROM volumes WHERE id IN ({marks})", joined[:10])]  # noqa: S608
            detail += f", {len(joined)} tome(s) ajouté(s) à la main réuni(s) avec ceux de la source : {', '.join(names)}" + ("…" if len(joined) > 10 else "")
        with db.session() as connection:
            doubtful = rejoin.places(connection)
        if doubtful:
            detail += f", doublon possible à vérifier sur la fiche : {', '.join(doubtful[:5])}"
        if aside:
            detail += f", {aside} série(s) déjà dans une autre de vos collections, pas ajoutée(s) ici"
        if reported:
            detail += f", {reported} report(s) vérifié(s) sur MangaCollec"
        if errors:
            detail += f", {len(errors)} erreurs : " + " ; ".join(errors[:5])
    except mangacollec.SourceError as error:
        status, detail = "erreur", str(error)
        state["error"] = detail
        _refused(client, error)
    except Exception as error:  # noqa: BLE001 - le journal de synchro doit tout capturer
        log.exception("Synchronisation en échec")
        status, detail = "erreur", str(error)
        state["error"] = detail
    finally:
        finished = timeutil.now_iso()
        if client.requests:
            connectors.report("mangacollec", status == "ok", detail)
        with db.session() as connection:
            connection.execute("INSERT INTO sync_log(started_at, finished_at, mode, status, detail) VALUES(?,?,?,?,?)",
                               (started, finished, mode, status, detail))
            connection.execute("DELETE FROM sync_log WHERE id NOT IN (SELECT id FROM sync_log ORDER BY id DESC LIMIT 50)")
        state.update(running=False, step="", finished_at=finished)
    return True


def _refused(client, error):
    """Lecture refusée : ce qu'il faut en garder, et l'annoncer une seule fois si le site a changé."""
    if isinstance(error, Shrunk):
        with db.session() as connection:
            db.set_meta(connection, SHRUNK, json.dumps(error.pending))
        return
    log.warning("Source MangaCollec non lue : %s", getattr(error, "detail", None) or type(error).__name__)
    if not isinstance(error, mangacollec.SourceChanged):
        return
    if client.requests and not client.stopped:  # vue seulement au moment d'enregistrer
        client.refuse(error)
    since = (mangacollec.changed() or {}).get("since")
    with db.session() as connection:
        told = db.get_meta(connection, "mangacollec_changed_told") == since
        db.set_meta(connection, "mangacollec_changed_told", since)
    if not told:
        from . import notify  # import tardif : seul cet avis en a besoin
        notify.notify_source_changed(str(error))


def shrunk(connection):
    return json.loads(db.get_meta(connection, SHRUNK) or "null")


def _followed(connection, volume_ids):
    if not volume_ids:
        return []
    # Seuls les tomes à paraître comptent : l'ajout d'une série déjà parue ne doit pas
    # déclencher une alerte par ancien tome.
    marks = ",".join("?" * len(volume_ids))
    return [row[0] for row in connection.execute(
        f"""SELECT v.id FROM volumes v JOIN follows f ON f.edition_id=v.edition_id
            WHERE f.following=1 AND (v.release_date IS NULL OR v.release_date >= ?)
              AND v.id IN ({marks})""", [timeutil.today()] + list(volume_ids))]


def run_async(mode, notifier=None, on_editions=None, accept=False):
    if state["running"]:
        return False
    db.spawn(run, "synchro-source", mode=mode, notifier=notifier, on_editions=on_editions, accept=accept)
    return True
