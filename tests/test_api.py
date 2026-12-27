"""Tests HTTP de bout en bout avec TestClient (nécessite httpx)."""
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

os.environ.setdefault("SCHEDULER_ENABLED", "false")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config, connectors, db, jobs, main, mangacollec, pricing, runtime, scheduler, shops, sync, timeutil  # noqa: E402
from tests import fixtures as fx  # noqa: E402

H = {"X-Requested-With": "fetch"}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        config.DATA_DIR = Path(self.tmp.name)
        config.DB_PATH = config.DATA_DIR / "api.db"
        config.MANGACOLLEC_USER = "tester"
        config.ADMIN_USER = "admin"
        config.ADMIN_HASH = auth.hash_password("motdepasse")
        config.SESSION_SECRET = "x" * 40
        config.COOKIE_SECURE = False
        config.SCHEDULER_ENABLED = False
        auth._failures.clear()
        db.reset_for_tests()
        sync.run("complet", client=fx.FakeClient())
        self.client = TestClient(main.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        db.reset_for_tests()
        self.tmp.cleanup()

    def login(self):
        response = self.client.post("/api/login", json={"username": "admin", "password": "motdepasse"}, headers=H)
        self.assertEqual(response.status_code, 200)

    def test_requires_login(self):
        self.assertEqual(self.client.get("/api/data").status_code, 401)
        self.assertEqual(self.client.get("/", follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get("/assets/v4/main.js").status_code, 401)
        self.assertEqual(self.client.get("/assets/app.js").status_code, 404)  # interface v3 retirée
        self.assertEqual(self.client.get("/assets/style.css").status_code, 200)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_bad_password_and_throttle(self):
        for _ in range(5):
            r = self.client.post("/api/login", json={"username": "admin", "password": "non"}, headers=H)
            self.assertEqual(r.status_code, 401)
        r = self.client.post("/api/login", json={"username": "admin", "password": "motdepasse"}, headers=H)
        self.assertEqual(r.status_code, 429)

    def test_mutations_require_fetch_header(self):
        self.login()
        r = self.client.post("/api/todos", json={"label": "x"})
        self.assertEqual(r.status_code, 403)

    def test_data_and_security_headers(self):
        self.login()
        r = self.client.get("/api/data")
        self.assertEqual(r.status_code, 200)
        self.assertIn("default-src 'self'", r.headers["content-security-policy"])
        body = r.json()
        self.assertEqual(body["stats"]["totals"]["volumes"], 4)
        self.assertTrue(body["suggestions"])

    def test_todo_lifecycle_and_duplicates(self):
        self.login()
        item = {"kind": "volume", "ref_id": "v-o2", "label": "Saint Seiya t.2", "price": 7.2}
        self.assertEqual(self.client.post("/api/todos/bulk", json={"items": [item, item]}, headers=H).json()["added"], 1)
        todos = self.client.get("/api/todos").json()
        self.assertEqual(len(todos), 1)
        tid = todos[0]["id"]
        # Le statut ne change plus par PATCH (422 explicite) : machine à états via /order.
        refused = self.client.patch(f"/api/todos/{tid}", json={"status": "commande"}, headers=H)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("/order", refused.json()["detail"])
        self.assertEqual(self.client.post(f"/api/todos/{tid}/order", json={}, headers=H).json()["status"], "commande")
        self.assertEqual(self.client.get("/api/todos").json()[0]["status"], "commande")
        self.client.delete(f"/api/todos/{tid}", headers=H)
        self.assertEqual(self.client.get("/api/todos").json(), [])

    def test_exports(self):
        self.login()
        r = self.client.post("/api/export", headers=H, json={
            "title": "Manquants", "columns": [{"key": "series", "label": "Série"}], "rows": [["Naruto"]]})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"PK"))
        self.assertIn("manquants-", r.headers["content-disposition"])
        workbook = self.client.get("/api/export/workbook.xlsx")
        self.assertEqual(workbook.status_code, 200)

    def test_mail_without_smtp_is_explicit(self):
        self.login()
        r = self.client.post("/api/mail", headers=H, json={"to": ["a@example.org"]})
        self.assertEqual(r.status_code, 400)

    def test_settings_and_edition_price(self):
        self.login()
        r = self.client.put("/api/settings", headers=H, json={"used_ratio": 0.5, "notify_days_before": [3, 0]})
        self.assertEqual(r.json()["used_ratio"], 0.5)
        self.assertEqual(self.client.put("/api/settings", headers=H, json={"notify_days_before": [99]}).status_code, 422)
        self.client.put("/api/editions/e-naruto/price", headers=H, json={"unit_price": 10})
        editions = {e["id"]: e for e in self.client.get("/api/data").json()["editions"]}
        self.assertEqual(editions["e-naruto"]["value_new"], 30)

    def _web(self, robots=None, redirect=None):
        """Réseau simulé pour app/pricing.py : robots.txt par hôte, fiche produit BDfugue, redirection."""
        isbn = fx.ONGOING_VOLS[1]["isbn"]
        product = ('<script type="application/ld+json">{"@type":"Product","name":"Saint Seiya 2","isbn":"%s",'
                   '"offers":{"@type":"Offer","price":"6.90","availability":"https://schema.org/InStock"}}</script>' % isbn)
        calls = []

        class Resp:
            def __init__(self, body, url):
                self.body, self.url, self.status = body.encode(), url, 200

            def read(self, n=-1):
                return self.body

            def geturl(self):
                return self.url

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def network(request, timeout, redirects=False):
            url = request.full_url
            calls.append(url)
            host = urllib.parse.urlparse(url).netloc
            if url.endswith("/robots.txt"):
                if host in (robots or {}):
                    return Resp(robots[host], url)
                raise urllib.error.HTTPError(url, 404, "absent", {}, None)
            if redirect and host in redirect:
                raise urllib.error.HTTPError(url, 302, "ailleurs", {"Location": redirect[host]}, None)
            return Resp(product if "bdfugue" in host else "<html>rien</html>", url)
        return network, calls

    def test_price_check_uses_polite_path(self):
        """POST /api/volumes/{id}/prices : robots.txt lu puis page, par app/pricing.py (plus de lecture directe)."""
        connectors.set_enabled("shops", True)  # consentement explicite
        self.login()
        network, calls = self._web(robots={"www.fnac.com": "User-agent: *\nDisallow: /*Search="})
        with mock.patch.object(pricing, "_network", network), mock.patch.object(pricing, "public_url", lambda url: True), \
                mock.patch.object(jobs, "_spawn", lambda run, name: run()), \
                mock.patch.object(pricing, "POLITE", pricing.Polite(delay=0)):
            self.assertEqual(self.client.post("/api/volumes/v-o2/prices", headers=H).status_code, 202)
            r = self.client.get("/api/volumes/v-o2/prices")
        self.assertEqual(r.status_code, 200, r.text)
        rows = {row["shop"]: row for row in r.json()["shops"]}
        self.assertEqual((rows["bdfugue"]["status"], rows["bdfugue"]["price"]), ("ok", 6.9))
        self.assertEqual(rows["fnac"]["status"], "refuse")  # joker robots.txt respecté (RFC 9309)
        self.assertTrue(any(u.endswith("/robots.txt") for u in calls))
        self.assertFalse(any("fnac.com/SearchResult" in u for u in calls))
        self.assertFalse(any("mangacollec" in u for u in calls))

    def test_redirect_to_private_address_is_refused(self):
        connectors.set_enabled("shops", True)
        self.login()
        network, calls = self._web(redirect={"www.bdfugue.com": "http://127.0.0.1:8000/admin"})
        with mock.patch.object(pricing, "_network", network), \
                mock.patch.object(pricing, "public_url", lambda url: "127.0.0.1" not in url), \
                mock.patch.object(jobs, "_spawn", lambda run, name: run()), \
                mock.patch.object(pricing, "POLITE", pricing.Polite(delay=0)):
            self.client.post("/api/volumes/v-o2/prices", headers=H)
            r = self.client.get("/api/volumes/v-o2/prices").json()
        row = {x["shop"]: x for x in r["shops"]}["bdfugue"]
        self.assertEqual((row["status"], row["price"]), ("refuse", None))
        self.assertFalse(any("127.0.0.1" in u for u in calls))  # ni robots.txt ni page sur l'adresse interne

    def test_removed_routes_and_brave(self):
        self.login()
        self.assertIn(self.client.post("/api/prices/check", headers=H, json={"volume_ids": ["v-o2"]}).status_code, (404, 405))
        self.assertIn(self.client.put("/api/editions/e-naruto/reading", headers=H, json={"read_upto": 1}).status_code, (404, 405))
        self.assertIn(self.client.post("/api/search", headers=H, json={"query": "Naruto"}).status_code, (404, 405))
        self.assertNotIn("brave", {c["id"] for c in self.client.get("/api/connectors").json()})
        self.assertNotIn("brave", self.client.get("/api/status").json()["account"])
        # Une ancienne interface qui envoie encore la clé : ignorée, rien n'est enregistré.
        self.assertEqual(self.client.put("/api/account/integrations", headers=H, json={"brave_api_key": "k"}).status_code, 200)
        with db.session() as connection:
            self.assertIsNone(db.get_meta(connection, "brave_api_key"))

    def test_shop_url_must_target_public_host(self):
        self.login()
        base = {"id": "x", "name": "X", "condition": "neuf"}
        for url in ("https://127.0.0.1/s?q={isbn}", "https://localhost/s", "https://nas.local/s", "https://user:pw@shop.example/s",
                    "https://[::1]/s", "https://10.0.0.5/s", "https://intranet/s"):
            r = self.client.put("/api/settings", headers=H, json={"shops": [{**base, "url": url}]})
            self.assertEqual(r.status_code, 422, url)
        ok = self.client.put("/api/settings", headers=H, json={"shops": [{**base, "url": "https://shop.example/s?q={isbn}"}]})
        self.assertEqual(ok.status_code, 200, ok.text)

    def test_purchase_date_follows_status(self):
        self.login()
        self.client.post("/api/todos", headers=H, json={"kind": "volume", "ref_id": "v-o2", "label": "t2", "price": 7})
        tid = self.client.get("/api/todos").json()[0]["id"]
        get = lambda: self.client.get("/api/todos").json()[0]  # noqa: E731
        self.client.post(f"/api/todos/{tid}/receive", headers=H, json={})
        self.assertEqual(get()["purchased_at"], timeutil.today())
        # Date de débit corrigée : le registre suit (une seule ligne, déplacée de mois).
        self.client.patch(f"/api/todos/{tid}", headers=H, json={"purchased_at": "2026-01-15"})
        self.client.post(f"/api/todos/{tid}/receive", headers=H, json={})  # ne réécrit pas la date
        self.assertEqual(get()["purchased_at"], "2026-01-15")
        lines = self.client.get("/api/ledger").json()["lines"]
        self.assertEqual([(line["booked_on"], line["amount"]) for line in lines], [("2026-01-15", 7)])
        self.assertEqual(self.client.put("/api/settings", headers=H, json={"monthly_budget": 80}).json()["monthly_budget"], 80)

    def test_reading_progress_and_to_read(self):
        self.login()
        self.assertIsNone({e["id"]: e for e in self.client.get("/api/data").json()["editions"]}["e-naruto"]["to_read"])
        self.client.post("/api/volumes/v-n1/read-until", headers=H, json={"read": True})
        data = self.client.get("/api/data").json()
        naruto = {e["id"]: e for e in data["editions"]}["e-naruto"]
        self.assertEqual((naruto["read_upto"], naruto["to_read"], naruto["to_read_value"]), (1, 2, 15.0))  # 2 × barème « poche » 7,50 €
        self.assertEqual((data["stats"]["totals"]["to_read"], data["stats"]["totals"]["reading_tracked"]), (2, 1))
        self.client.post("/api/volumes/v-n1/read-until", headers=H, json={"read": False})
        self.assertEqual(self.client.get("/api/data").json()["stats"]["totals"]["reading_tracked"], 0)

    def test_calendar_feed_with_secret_address(self):
        self.login()
        self.assertEqual(self.client.get("/calendar/inconnu.ics").status_code, 404)
        token = self.client.post("/api/calendar", headers=H, json={}).json()["token"]
        anonymous = TestClient(main.app)  # un agenda n'a pas de session
        feed = anonymous.get(f"/calendar/{token}.ics")
        self.assertEqual(feed.status_code, 200)
        self.assertIn("text/calendar", feed.headers["content-type"])
        body = feed.text
        self.assertIn("BEGIN:VCALENDAR", body)
        self.assertIn("UID:v-o3@mangatrack", body)
        self.assertIn("DTSTART;VALUE=DATE:" + fx.day(7).replace("-", ""), body)
        self.assertNotIn("v-o2@", body)  # déjà paru : pas dans le planning
        self.assertTrue(all(len(line.encode()) <= 75 for line in body.split("\r\n")))
        new = self.client.post("/api/calendar", headers=H, json={}).json()["token"]
        self.assertEqual(anonymous.get(f"/calendar/{token}.ics").status_code, 404)  # ancienne adresse révoquée
        self.client.post("/api/calendar", headers=H, json={"action": "disable"})
        self.assertEqual(anonymous.get(f"/calendar/{new}.ics").status_code, 404)

    def test_plain_password_file_is_hashed_at_startup(self):
        self.client.__exit__(None, None, None)
        config.ADMIN_HASH, config.ADMIN_PASSWORD = "", "genere-par-ansible"
        try:
            with TestClient(main.app) as client:
                r = client.post("/api/login", json={"username": "admin", "password": "genere-par-ansible"}, headers=H)
                self.assertEqual(r.status_code, 200)
        finally:
            config.ADMIN_PASSWORD = ""
        self.client.__enter__()

    def test_notify_without_webhook(self):
        self.login()
        self.assertEqual(self.client.post("/api/notify/test", headers=H).status_code, 400)


    def meta(self, key):
        with db.session() as connection:
            return db.get_meta(connection, key)

    def test_mangacollec_account_can_be_changed_even_when_deployed(self):
        """MANGACOLLEC_USER n'est qu'une valeur de départ : la saisie l'emporte et relance la lecture."""
        self.login()
        account = self.client.get("/api/status").json()
        self.assertEqual((account["user"], account["account"]["user_locked"]), ("tester", False))
        change = lambda user: self.client.put("/api/account/integrations", json={"mangacollec_user": user}, headers=H)  # noqa: E731
        with mock.patch.object(sync, "run_async", return_value=True) as run:
            self.assertFalse(change("tester").json()["sync_started"])
            run.assert_not_called()
            self.assertTrue(change("autre.compte").json()["sync_started"])
            run.assert_called_once()
            self.assertEqual(change("a/../b").status_code, 422)
            with mock.patch.dict(sync.state, running=True):
                self.assertEqual(change("encore").status_code, 409)
        self.assertEqual(self.client.get("/api/status").json()["user"], "autre.compte")
        self.assertEqual(self.meta("initial_sync_done"), "0")

    def test_unreadable_new_account_keeps_the_collection(self):
        self.login()
        before = len(self.client.get("/api/data").json()["volumes"])
        with mock.patch.object(sync, "run_async", return_value=True):
            self.client.put("/api/account/integrations", json={"mangacollec_user": "inconnu"}, headers=H)

        class Missing(fx.FakeClient):
            def collection(self, username):
                assert username == "inconnu"
                raise mangacollec.SourceError("Profil introuvable.")
        sync.run("complet", client=Missing())
        self.assertEqual(sync.state["error"], "Profil introuvable.")
        self.assertEqual(len(self.client.get("/api/data").json()["volumes"]), before)

    def test_account_survives_its_removal_from_the_deployment(self):
        self.assertIsNone(self.meta("mangacollec_user"))  # jamais saisi : seul le déploiement le donnait
        config.MANGACOLLEC_USER = ""
        self.assertEqual(runtime.mangacollec_user(), "tester")  # dernier profil synchronisé


class SetupTests(unittest.TestCase):
    """Assistant de première installation : ouvert au réseau local tant qu'aucun compte n'existe."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        config.DATA_DIR = Path(self.tmp.name)
        config.DB_PATH = config.DATA_DIR / "setup.db"
        config.ADMIN_HASH = config.ADMIN_PASSWORD = config.SESSION_SECRET = ""
        config.MANGACOLLEC_USER = config.DISCORD_WEBHOOK_URL = ""
        config.COOKIE_SECURE = False
        db.reset_for_tests()
        self.patch = mock.patch.object(sync, "run_async")  # pas de synchronisation réseau
        self.run_async = self.patch.start()

    def tearDown(self):
        self.patch.stop()
        db.reset_for_tests()
        self.tmp.cleanup()

    def client(self, ip):
        return TestClient(main.app, client=(ip, 50000))

    def body(self, **changes):
        return {"username": "dams", "password": "un-long-mot-de-passe",
                "discord_webhook": "https://discord.com/api/webhooks/1/abc", **changes}

    def test_first_visit_redirects_to_setup_then_never_again(self):
        with self.client("192.168.1.20") as client:
            self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/setup")
            self.assertEqual(client.get("/login", follow_redirects=False).headers["location"], "/setup")
            self.assertTrue(client.get("/api/setup").json()["needed"])
            r = client.post("/api/setup", json=self.body(), headers=H)
            self.assertEqual(r.status_code, 201)
            self.assertTrue(client.get("/api/status").json()["discord"])  # cookie posé par l'assistant
            self.assertEqual(client.post("/api/setup", json=self.body(username="pirate"), headers=H).status_code, 409)
            self.assertEqual(client.get("/setup", follow_redirects=False).headers["location"], "/login")
        # Redémarrage / redéploiement : le compte et la clé de session sont dans le volume.
        config.SESSION_SECRET = ""
        db.reset_for_tests()
        with self.client("192.168.1.20") as client:
            self.assertFalse(client.get("/api/setup").json()["needed"])
            r = client.post("/api/login", json={"username": "dams", "password": "un-long-mot-de-passe"}, headers=H)
            self.assertEqual(r.status_code, 200)

    def test_setup_refused_outside_local_network(self):
        with self.client("8.8.8.8") as client:
            self.assertEqual(client.post("/api/setup", json=self.body(), headers=H).status_code, 403)
            self.assertTrue(client.get("/api/setup").json()["needed"])

    def test_setup_validates_input(self):
        with self.client("10.0.0.5") as client:
            self.assertEqual(client.post("/api/setup", json=self.body(password="court"), headers=H).status_code, 422)
            self.assertEqual(client.post("/api/setup", json=self.body(discord_webhook="https://evil.example/x"), headers=H).status_code, 422)

    def test_setup_without_source_works_and_reads_nothing(self):
        with self.client("10.0.0.5") as client, mock.patch("urllib.request.urlopen", side_effect=AssertionError("aucun réseau attendu")) as network:
            self.assertEqual(client.post("/api/setup", json=self.body(discord_webhook=""), headers=H).status_code, 201)
            self.run_async.assert_not_called()
            scheduler.tick()
            sync.run("force")  # demandée à la main : rien à lire n'est pas une panne
            made = client.post("/api/local/series/create", headers=H, json={"title": "Sans source", "released": 3, "owned": "1-2"})
            self.assertEqual(made.status_code, 201, made.text)
            with db.session() as connection:  # série venue d'un fichier, avec l'identifiant d'une source
                connection.execute("UPDATE editions SET id='ed-source', series_id='serie-source'")
                connection.execute("UPDATE series SET id='serie-source'")
                connection.execute("UPDATE volumes SET edition_id='ed-source'")
                connection.execute("UPDATE follows SET edition_id='ed-source'")
                self.assertEqual(sync.due_series(connection, force=True), ["serie-source"])  # serait lue si la source était active
            sync.run("force")
            status = client.get("/api/status").json()
            self.assertEqual((status["user"], status["sync"]["error"], {row["status"] for row in status["log"]}), ("", None, {"ok"}))
            self.assertEqual(client.get("/api/data").json()["stats"]["totals"]["volumes"], 2)
            network.assert_not_called()
            # Connectée plus tard : la lecture part comme avant.
            self.run_async.reset_mock()
            changed = client.put("/api/account/integrations", json={"mangacollec_user": "lecteur"}, headers=H)
            self.assertEqual((changed.status_code, changed.json()["sync_started"]), (200, True))
            self.run_async.assert_called_once()

    def test_setup_keeps_the_source_of_the_deployment(self):
        config.MANGACOLLEC_USER = "deploiement"
        self.addCleanup(setattr, config, "MANGACOLLEC_USER", "")
        with self.client("10.0.0.5") as client:
            self.assertEqual(client.get("/api/setup").json(), {"needed": True, "discord_locked": False})
            self.assertEqual(client.post("/api/setup", json=self.body(), headers=H).status_code, 201)
            self.run_async.assert_called_once()
            self.assertEqual(client.get("/api/status").json()["user"], "deploiement")
            # Valeur de départ seulement : la saisie dans Services connectés la remplace, redémarrage compris.
            self.assertEqual(client.put("/api/account/integrations", json={"mangacollec_user": "lecteur"}, headers=H).status_code, 200)
        db.reset_for_tests()
        self.assertEqual(runtime.mangacollec_user(), "lecteur")

    def test_setup_ignores_a_source_sent_by_a_former_page(self):
        """Page d'installation d'une version antérieure restée ouverte : le compte est créé, aucune source n'est reliée."""
        with self.client("10.0.0.5") as client:
            self.assertNotIn("mangacollec_user", client.get("/api/setup").json())
            self.assertEqual(client.post("/api/setup", json=self.body(mangacollec_user="lecteur"), headers=H).status_code, 201)
            self.assertEqual(client.get("/api/status").json()["user"], "")
            self.run_async.assert_not_called()

    def test_deployment_secret_takes_precedence(self):
        config.ADMIN_PASSWORD = "secret-de-semaphore"
        with self.client("192.168.1.20") as client:
            self.assertFalse(client.get("/api/setup").json()["needed"])
            r = client.post("/api/login", json={"username": "admin", "password": "secret-de-semaphore"}, headers=H)
            self.assertEqual(r.status_code, 200)
        config.ADMIN_PASSWORD = ""

    def test_change_password_after_setup(self):
        with self.client("192.168.1.20") as client:
            client.post("/api/setup", json=self.body(), headers=H)
            self.assertEqual(client.post("/api/account/password", headers=H,
                                         json={"current": "faux", "new": "nouveau-mot-de-passe"}).status_code, 403)
            self.assertEqual(client.post("/api/account/password", headers=H,
                                         json={"current": "un-long-mot-de-passe", "new": "nouveau-mot-de-passe"}).status_code, 200)
            client.post("/api/logout", headers=H)
            r = client.post("/api/login", json={"username": "dams", "password": "nouveau-mot-de-passe"}, headers=H)
            self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
