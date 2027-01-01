"""Tâches périodiques dans le processus (un seul worker uvicorn) : synchro nocturne et alertes."""
import logging
import threading

from . import auth, backup, bnf, config, creators, db, enrich, link, notify, price_watch, registry, releases, runtime, sync, timeutil

log = logging.getLogger("manakura.scheduler")
_stop = threading.Event()


def tick():
    """Un tour : chaque collection non archivée, l'une après l'autre ; une erreur n'arrête pas les suivantes."""
    for collection in registry.active_collections():
        try:
            with db.use(collection):
                _tick()
        except Exception:  # noqa: BLE001
            log.exception("Tâches périodiques en échec")
    try:
        creators.tick()  # par compte, pas par collection
    except Exception:  # noqa: BLE001
        log.exception("Suivi des créateurs en échec")
    _nightly_backup()


def _nightly_backup():
    """Une fois par nuit pour tout le serveur (app/backup.py écrit aussi l'archive de toutes les collections)."""
    now, today = timeutil.now(), timeutil.today()
    try:
        new = auth.setup_needed()
    except registry.DAMAGED:  # base principale illisible, donc déjà installée : les autres collections restent à sauvegarder
        new = False
    if config.PHONE or now.hour < config.SYNC_HOUR or new or registry.get_meta("scheduled_backup_day") == today:
        return
    registry.set_meta("scheduled_backup_day", today)
    backup.run_scheduled()


def _tick():
    if link.linked():
        link.tick()
    if link.follows():  # téléphone synchronisé : le serveur fait déjà les relevés et les alertes
        return
    if not runtime.mangacollec_user():
        with db.session() as connection:
            if not sync.has_local_collection(connection):
                return  # première installation pas encore terminée (ni pseudo, ni collection locale)
    now = timeutil.now()
    today = now.date().isoformat()
    with db.session() as connection:
        never_synced = db.get_meta(connection, "last_collection_sync") is None
        last_sync_day = db.get_meta(connection, "scheduled_sync_day")
        last_notify_day = db.get_meta(connection, "scheduled_notify_day")
    # Une fois par jour, y compris si la première lecture a échoué : sinon elle serait redemandée chaque minute.
    if last_sync_day != today and (never_synced or now.hour >= config.SYNC_HOUR):
        with db.session() as connection:
            db.set_meta(connection, "scheduled_sync_day", today)
        sync.run("complet", notifier=notify.notify_new_volumes, on_editions=notify.notify_new_editions, auto=True)
        enrich.enrich_collection(limit=40)  # AniList/Wikipédia, par lots polis
    with db.session() as connection:
        last_bnf_day = db.get_meta(connection, "scheduled_bnf_day")
    if last_bnf_day != today and not sync.state["running"]:
        # Prix éditeur officiels (source de base) : une fois par jour, tomes sans prix à jour seulement.
        with db.session() as connection:
            db.set_meta(connection, "scheduled_bnf_day", today)
        try:
            bnf.start()
        except RuntimeError:
            pass  # relevé déjà en cours
    if not sync.state["running"]:
        price_watch.tick()
    if now.hour >= config.NOTIFY_HOUR and last_notify_day != today and not sync.state["running"]:
        with db.session() as connection:
            db.set_meta(connection, "scheduled_notify_day", today)
        try:
            sent = notify.notify_releases()
            if sent:
                log.info("%s alertes de sortie envoyées", sent)
        except notify.NotifyError:
            log.exception("Alertes de sortie non envoyées")
        with db.session() as connection:
            digest_month = db.get_meta(connection, "monthly_digest_month")
        if now.day == 1 and digest_month != today[:7]:
            with db.session() as connection:
                db.set_meta(connection, "monthly_digest_month", today[:7])
            try:
                notify.monthly_digest()
            except notify.NotifyError:
                log.exception("Récapitulatif mensuel non envoyé")


def _loop():
    while not _stop.wait(60):
        try:
            if not config.PHONE:  # sur un téléphone, une tâche Android attend le réseau permis (Wi-Fi)
                releases.tick()
            with db.working():  # jamais pendant une restauration
                tick()
        except Exception:  # noqa: BLE001 - le planificateur ne doit jamais s'arrêter
            log.exception("Erreur du planificateur")


def start():
    if config.SCHEDULER_ENABLED:
        _stop.clear()
        threading.Thread(target=_loop, name="scheduler", daemon=True).start()


def stop():
    _stop.set()
