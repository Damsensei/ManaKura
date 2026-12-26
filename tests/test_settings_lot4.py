"""Paramètres, audit 2026-12 lot 4 : table unique des secrets (jamais renvoyés), clés API
saisissables, migration v16, ticket GitHub direct (client simulé, aucun réseau), diagnostic
technique (.zip sans donnée personnelle ni clé), pseudo retiré des erreurs MangaCollec.
Données fictives, base isolée (fixtures)."""
import io
import json
import sqlite3
import urllib.error
import zipfile
from contextlib import closing
from unittest import mock

from app import backup, config, db, diagnostics, mangacollec, migrations, runtime
from tests.test_features import Base, H

GOOGLE_KEY = "AIzaFictiveKey_1234567890"
GITHUB_TOKEN = "github_pat_FICTIF1234567890abcdef"
WEBHOOK = "https://discord.com/api/webhooks/123/fictif-secret"


class SecretsTableTests(Base):
    def test_status_lists_editable_secrets_without_values(self):
        self.client.put("/api/account/integrations", headers=H, json={"google_books_api_key": GOOGLE_KEY, "github_token": GITHUB_TOKEN})
        raw = self.client.get("/api/status").text
        self.assertNotIn(GOOGLE_KEY, raw)
        self.assertNotIn(GITHUB_TOKEN, raw)
        secrets = json.loads(raw)["secrets"]
        self.assertEqual(set(secrets), set(runtime.EDITABLE))
        self.assertEqual(secrets["google_books_api_key"], {"label": "Clé API Google Books", "set": True, "locked": False})
        self.assertTrue(secrets["github_token"]["set"])
        self.assertEqual(runtime.google_books_key(), GOOGLE_KEY)

    def test_empty_value_removes_and_invalid_value_is_refused(self):
        self.client.put("/api/account/integrations", headers=H, json={"github_token": GITHUB_TOKEN})
        self.assertEqual(self.client.put("/api/account/integrations", headers=H, json={"github_token": "pas-un-jeton"}).status_code, 422)
        self.assertEqual(self.client.put("/api/account/integrations", headers=H, json={"google_books_api_key": "a b"}).status_code, 422)
        r = self.client.put("/api/account/integrations", headers=H, json={"github_token": ""}).json()
        self.assertFalse(r["secrets"]["github_token"]["set"])
        self.assertEqual(runtime.github_token(), "")

    def test_deployment_value_is_locked_and_never_replaced(self):
        with mock.patch.object(config, "GITHUB_TOKEN", "github_pat_DEPLOIEMENT123456"):
            r = self.client.put("/api/account/integrations", headers=H, json={"github_token": GITHUB_TOKEN}).json()
            self.assertEqual(r["secrets"]["github_token"], {"label": "Jeton GitHub (tickets)", "set": True, "locked": True})
            self.assertEqual(runtime.github_token(), "github_pat_DEPLOIEMENT123456")
        with db.session() as connection:
            self.assertIsNone(db.get_meta(connection, "github_token"))

    def test_downloaded_database_has_no_secret(self):
        self.client.put("/api/account/integrations", headers=H, json={"google_books_api_key": GOOGLE_KEY, "github_token": GITHUB_TOKEN, "discord_webhook": WEBHOOK})
        # Liste unique : dbcopy.strip_secrets lit directement runtime.SECRET_KEYS (test_backup_lot6).
        self.assertIn("brave_api_key", runtime.SECRET_KEYS)  # retirée : toujours expurgée des copies
        data = self.client.get("/api/backup/full.sqlite").content
        for value in (GOOGLE_KEY, GITHUB_TOKEN, WEBHOOK):
            self.assertNotIn(value.encode(), data)


class MigrationV16Tests(Base):
    def test_v16_on_a_v15_base_keeps_data_and_is_idempotent(self):
        self.client.post("/api/reports", headers=H, json={"kind": "bug", "title": "Rapport fictif", "include_context": False})
        with db.session() as connection:
            connection.execute("ALTER TABLE bug_reports DROP COLUMN issue_url")
            connection.execute("ALTER TABLE bug_reports DROP COLUMN issue_number")
            connection.execute("UPDATE meta SET value='15' WHERE key='schema_version'")
            connection.commit()
            before = migrations.inventory(connection)
            report = migrations.apply(connection, config.DB_PATH)
            self.assertEqual(report["applied"], list(range(16, migrations.LATEST + 1)))
            self.assertEqual(migrations.inventory(connection), before)
            self.assertEqual(connection.execute("SELECT title, issue_url FROM bug_reports").fetchone()[:], ("Rapport fictif", None))
            migrations._v16(connection)  # idempotente
            self.assertEqual(migrations.apply(connection, config.DB_PATH)["applied"], [])
        backups = list((config.DATA_DIR / "backups").glob("pre-migration-v15-*.db"))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as copy:
            self.assertNotIn("issue_url", {r[1] for r in copy.execute("PRAGMA table_info(bug_reports)")})


class FakeGitHub:
    """Remplace urllib.request.urlopen : garde la requête, renvoie un ticket ou une erreur."""

    def __init__(self, status=201):
        self.requests, self.status = [], status

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.status >= 400:
            raise urllib.error.HTTPError(request.full_url, self.status, "refus", {}, None)
        body = json.dumps({"html_url": "https://github.com/exemple/depot/issues/7", "number": 7}).encode()
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = body
        return response


class GitHubIssueTests(Base):
    def report(self, title="La recherche plante"):
        r = self.client.post("/api/reports", headers=H, json={
            "kind": "bug", "title": title, "description": f"Contacter dev@example.org, profil tester, clé {GOOGLE_KEY}",
            "include_context": False})
        return r.json()["id"]

    def test_without_token_the_route_explains(self):
        rid = self.report()
        self.assertFalse(self.client.get("/api/reports").json()["github"])
        r = self.client.post(f"/api/reports/{rid}/github", headers=H)
        self.assertEqual(r.status_code, 409)
        self.assertIn("Connecteurs et clés API", r.json()["detail"])

    def test_issue_created_once_with_redacted_body(self):
        rid = self.report()
        self.client.put("/api/account/integrations", headers=H, json={"github_token": GITHUB_TOKEN, "google_books_api_key": GOOGLE_KEY})
        self.assertTrue(self.client.get("/api/reports").json()["github"])
        fake = FakeGitHub()
        with mock.patch("urllib.request.urlopen", fake):
            r = self.client.post(f"/api/reports/{rid}/github", headers=H)
            again = self.client.post(f"/api/reports/{rid}/github", headers=H).json()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"url": "https://github.com/exemple/depot/issues/7", "number": 7, "created": True})
        self.assertFalse(again["created"])
        self.assertEqual(len(fake.requests), 1)  # un seul ticket par rapport
        sent = fake.requests[0]
        self.assertEqual(sent.full_url, f"https://api.github.com/repos/{config.UPDATE_REPO}/issues")
        self.assertEqual(sent.get_header("Authorization"), f"Bearer {GITHUB_TOKEN}")
        payload = json.loads(sent.data)
        self.assertTrue(payload["title"].endswith("La recherche plante"))
        for value in ("dev@example.org", GOOGLE_KEY, GITHUB_TOKEN, "tester"):
            self.assertNotIn(value, payload["body"])
        item = next(i for i in self.client.get("/api/reports").json()["items"] if i["id"] == rid)
        self.assertEqual((item["issue_url"], item["issue_number"]), ("https://github.com/exemple/depot/issues/7", 7))

    def test_refused_token_gives_readable_error_without_token(self):
        rid = self.report()
        self.client.put("/api/account/integrations", headers=H, json={"github_token": GITHUB_TOKEN})
        with mock.patch("urllib.request.urlopen", FakeGitHub(status=401)):
            r = self.client.post(f"/api/reports/{rid}/github", headers=H)
        self.assertEqual(r.status_code, 502)
        self.assertIn("Issues", r.json()["detail"])
        self.assertNotIn(GITHUB_TOKEN, r.text)
        self.assertEqual(self.client.post("/api/reports/9999/github", headers=H).status_code, 404)


class DiagnosticTests(Base):
    def test_zip_is_technical_only_and_matches_preview(self):
        self.client.put("/api/account/integrations", headers=H, json={"google_books_api_key": GOOGLE_KEY, "github_token": GITHUB_TOKEN, "discord_webhook": WEBHOOK})
        with db.session() as connection:
            title = connection.execute("SELECT title FROM series WHERE length(title) >= 6 ORDER BY title LIMIT 1").fetchone()[0]
        diagnostics.install()
        diagnostics._BUFFER.clear()  # tampon partagé par toute la suite : partir d'un journal vide
        diagnostics._BUFFER.append(f"INFO test erreur pour tester (dev@example.org) depuis 192.168.1.20 sur « {title} » "
                                   f"https://exemple.fr/api?key={GOOGLE_KEY} {GITHUB_TOKEN} {WEBHOOK} à 13:08:01")
        client = {"user_agent": "Mozilla/5.0 Chrome/120.0.0.0", "viewport": "390x844", "page": "#/collection",
                  "errors": [f"TypeError sur {title} pour dev@example.org"], "cookie": "session=secret-cookie"}
        preview = self.client.post("/api/diagnostics/preview", headers=H, json={"client": client}).json()
        r = self.client.post("/api/diagnostics.zip", headers=H, json={"client": client})
        self.assertEqual(r.headers["content-type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
            files = {name: archive.read(name).decode("utf-8") for name in archive.namelist()}
        self.assertEqual(set(files), {"LISEZMOI.txt", "serveur.json", "navigateur.json", "journal.txt"})
        self.assertEqual(set(files), set(preview["files"]))
        # Même contenu ; le journal a seulement pu s'allonger entre l'aperçu et le téléchargement.
        self.assertTrue(files["journal.txt"].startswith(preview["files"]["journal.txt"].rstrip("\n")))
        self.assertEqual(files["navigateur.json"], preview["files"]["navigateur.json"])
        everything = "\n".join(files.values())
        for value in (GOOGLE_KEY, GITHUB_TOKEN, WEBHOOK, "dev@example.org", "192.168.1.20", "tester", title,
                      "secret-cookie", config.SESSION_SECRET):
            self.assertNotIn(value, everything, value)
        self.assertIn("13:08:01", files["journal.txt"])  # une heure n'est pas une adresse IP
        browser = json.loads(files["navigateur.json"])
        self.assertEqual(browser["user_agent"], "Mozilla/5.0 Chrome/120.0.0.0")
        self.assertNotIn("cookie", browser)
        server = json.loads(files["serveur.json"])
        self.assertEqual(server["schema"], migrations.LATEST)
        self.assertTrue(server["secrets_configures"]["github_token"]["configure"])
        self.assertIn("bug_reports", server["tables"])

    def test_error_codes_never_carry_the_message(self):
        self.assertEqual(diagnostics.error_code("/user/tester : HTTP 429"), "HTTP 429")
        self.assertEqual(diagnostics.error_code("Délai dépassé pour Naruto"), "délai dépassé")
        self.assertEqual(diagnostics.error_code("Quelque chose sur Naruto"), "erreur")
        self.assertIsNone(diagnostics.error_code(None))


class MangaCollecErrorTests(Base):
    def test_pseudo_is_not_in_source_errors(self):
        self.assertEqual(mangacollec._public_path("/user/tester/collection"), "/user/[pseudo]/collection")
        self.assertEqual(mangacollec._public_path("/series/abc"), "/series/abc")
