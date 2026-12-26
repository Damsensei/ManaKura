"""Tâche de fond unique avec progression (audit 2026-12, T9) : relevé des prix, tarifs BnF."""
import logging
import threading

from . import timeutil

log = logging.getLogger("mangatrack.jobs")


def _spawn(target, name):
    """Lancement du fil (remplacé dans les tests par un appel direct)."""
    threading.Thread(target=target, name=name, daemon=True).start()


class Job:
    """Une seule exécution à la fois. `counters` : compteurs remis à zéro à chaque lancement."""

    def __init__(self, name, busy, **counters):
        self.name, self.busy, self.counters = name, busy, counters
        self._lock = threading.Lock()
        self._state = {"running": False, "started_at": None, "finished_at": None, "error": None, **counters}

    def status(self):
        with self._lock:
            return dict(self._state)

    def update(self, **values):
        with self._lock:
            self._state.update(values)

    def start(self, work, **initial):
        """Lance `work()` dans un fil ; RuntimeError si la tâche tourne déjà. Une erreur est gardée
        dans l'état et ne tue jamais le serveur."""
        with self._lock:
            if self._state["running"]:
                raise RuntimeError(self.busy)
            self._state.update({**self.counters, **initial, "running": True, "started_at": timeutil.now_iso(),
                                "finished_at": None, "error": None})

        def run():
            try:
                work()
            except Exception as error:  # noqa: BLE001
                log.exception("Tâche « %s » interrompue", self.name)
                self.update(error=str(error)[:200])
            finally:
                self.update(running=False, finished_at=timeutil.now_iso())
        _spawn(run, self.name)
        return self.status()
