"""Lot 7 de l'audit 2026-12 : module réseau commun, tâches de fond, lecture déduite de `reads`,
identité des relevés sur téléphone, ancienne interface retirée."""
import http.server
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from app import catalog, config, db, jobs, net, reading, shops
from tests.test_features import Base


class _Server:
    """Serveur local : /ici redirige vers lui-même, /ailleurs vers un autre hôte (nom différent)."""

    def __enter__(self):
        self.seen = seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                port = self.server.server_address[1]
                target = {"/ici": "/fin", "/ailleurs": f"http://localhost:{port}/fin"}.get(self.path)
                self.send_response(302 if target else 200)
                if target:
                    self.send_header("Location", target)
                self.end_headers()
                if not target:
                    self.wfile.write(b'{"ok": true}' if self.path == "/fin" else b"pas du json")

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.root = f"http://127.0.0.1:{self.server.server_address[1]}"
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()


class ReadJson(unittest.TestCase):
    def test_same_host_redirect_is_followed_other_host_is_refused(self):
        with _Server() as web:
            request = urllib.request.Request(web.root + "/ici", headers={"Authorization": "Bearer fictif"})
            self.assertEqual(net.read_json(request), {"ok": True})
            web.seen.clear()
            request = urllib.request.Request(web.root + "/ailleurs", headers={"Authorization": "Bearer fictif"})
            with self.assertRaises(net.NetError):
                net.read_json(request)
            self.assertEqual([path for path, _ in web.seen], ["/ailleurs"])  # jeton jamais transmis à l'autre hôte

    def test_token_is_never_forwarded_even_to_a_public_https_host(self):
        handler = net.ApiRedirect()
        with mock.patch.object(net, "public_url", return_value=True):
            plain = urllib.request.Request("https://api.example/x")
            self.assertIsNotNone(handler.redirect_request(plain, None, 302, "", {}, "https://autre.example/y"))
            with self.assertRaises(urllib.error.HTTPError):
                handler.redirect_request(plain, None, 302, "", {}, "http://autre.example/y")
            token = urllib.request.Request("https://api.example/x", headers={"Authorization": "Bearer fictif"})
            with self.assertRaises(urllib.error.HTTPError):
                handler.redirect_request(token, None, 302, "", {}, "https://autre.example/y")

    def test_unreadable_answer(self):
        with _Server() as web, self.assertRaises(net.NetError) as caught:
            net.read_json(urllib.request.Request(web.root + "/texte"))
        self.assertIsNone(caught.exception.code)


class Jobs(unittest.TestCase):
    def test_single_run_error_kept_and_counters_reset(self):
        job, gate = jobs.Job("essai", "Déjà en cours.", done=0), threading.Event()

        def work():
            job.update(done=3)
            gate.wait(5)
            raise ValueError("panne fictive")
        self.assertEqual(job.start(work, total=4)["total"], 4)
        with self.assertRaisesRegex(RuntimeError, "Déjà en cours"):
            job.start(work)
        with self.assertLogs("mangatrack.jobs", "ERROR"):
            gate.set()
            for _ in range(100):
                if not job.status()["running"]:
                    break
                time.sleep(0.02)
        state = job.status()
        self.assertEqual((state["running"], state["done"], state["error"]), (False, 3, "panne fictive"))
        with mock.patch.object(jobs, "_spawn", lambda run, name: run()):
            state = job.start(lambda: None)
        self.assertEqual((state["done"], state["error"]), (0, None))


class Identity(unittest.TestCase):
    def test_phone_keeps_its_own_user_agent_followed_by_mangatrack(self):
        phone = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36"
        token = shops.VISITOR.set(shops.visitor_headers(phone))
        try:
            sent = shops.request_headers()["User-Agent"]
        finally:
            shops.VISITOR.reset(token)
        self.assertEqual(sent, f"{phone} MangaTrack/{config.APP_VERSION}")
        self.assertTrue(config.USER_AGENT.startswith(f"MangaTrack/{config.APP_VERSION} "))


class ReadUpto(Base):
    def upto(self, edition_id):
        with db.session() as connection:
            return catalog.Catalog(connection).reading.get(edition_id)

    def test_derived_from_reads_even_when_the_stored_value_drifted(self):
        with db.session() as connection:
            volume = connection.execute("SELECT id, edition_id, number FROM volumes WHERE number=2").fetchone()
        reading.set_read_until(volume["id"])
        with db.session() as connection:
            connection.execute("UPDATE reading SET read_upto=99 WHERE edition_id=?", (volume["edition_id"],))
        self.assertEqual(self.upto(volume["edition_id"]), 2)
        with db.session() as connection:
            first = connection.execute("SELECT id FROM volumes WHERE edition_id=? AND number=1", (volume["edition_id"],)).fetchone()["id"]
        reading.set_read_until(first, read=False)
        self.assertIsNone(self.upto(volume["edition_id"]))


class OldInterface(unittest.TestCase):
    def test_only_shared_scripts_remain_outside_v4(self):
        static = Path(__file__).parents[1] / "app" / "static"
        self.assertEqual({p.name for p in static.glob("*.js")}, {"login.js", "setup.js", "sw.js", "theme.js"})
        json.loads((static / "manifest.webmanifest").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
