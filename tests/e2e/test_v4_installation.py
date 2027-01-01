"""Première installation, puis serveur d'envoi d'un compte ajouté, navigateur réel.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_installation -v
"""
import unittest
from unittest import mock

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class InstallationBrowserTests(unittest.TestCase):
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    settle = base.BrowserTests.settle

    @classmethod
    def setUpClass(cls):
        real = base.subprocess.Popen

        def without_account(command, env=None, **kwargs):  # serveur neuf : aucun compte fourni par le déploiement
            return real(command, env={**env, "ADMIN_USER": "", "ADMIN_PASSWORD": ""}, **kwargs)
        with mock.patch.object(base.subprocess, "Popen", without_account):
            base.BrowserTests.setUpClass.__func__(cls)

    @classmethod
    def seed(cls):
        """Rien : l'installation se fait dans le navigateur."""

    def test_install_then_the_page_is_closed_and_a_member_cannot_use_a_local_relay(self):
        context = self.browser.new_context(base_url=self.base, viewport={"width": 390, "height": 844}, service_workers="block")
        page = context.new_page()
        page.goto("/")
        page.wait_for_url("**/setup")
        self.assertTrue(context.request.get("/api/setup").json()["needed"])
        page.get_by_label("Utilisateur").fill("principal")
        page.get_by_label("Mot de passe (10").fill(base.PASSWORD)
        page.get_by_label("Confirmation").fill(base.PASSWORD)
        self.assertEqual(page.locator("input").evaluate_all("(all) => all.map((i) => i.name)"), ["username", "password", "confirm", "discord_webhook"])
        self.assertNotIn("mangacollec", page.content().lower())
        page.get_by_text("Paramètres › Services connectés").wait_for()
        for width, height in ((1440, 900), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                page.screenshot(path=str(base.SHOTS / f"installation-{width}-{scheme}.png"), full_page=True)
        page.get_by_role("button", name="Terminer l'installation").click()
        page.wait_for_url(lambda url: "/setup" not in url)
        self.settle(page)
        self.assertEqual(context.request.get("/api/setup").json(), {"needed": False})
        status = context.request.get("/api/status").json()
        self.assertEqual((status["user"], status["log"], status["sync"]["error"]), ("", [], None))
        page.get_by_role("link", name="Services connectés").click()
        page.locator("[data-connector=mangacollec] summary").click()
        source = page.get_by_label("Pseudo MangaCollec")
        source.wait_for()
        self.assertEqual((source.input_value(), source.is_enabled()), ("", True))
        made = context.request.post("/api/comptes", headers=H, data={"username": "lea", "password": base.PASSWORD, "collections": ["principale"]})
        self.assertEqual(made.status, 201, made.text())
        context.close()

        context = self.browser.new_context(base_url=self.base, viewport={"width": 390, "height": 844}, service_workers="block")
        page = context.new_page()
        page.goto("/setup")
        page.wait_for_url("**/login")
        self.assertTrue(context.request.post("/api/login", headers=H, data={"username": "lea", "password": base.PASSWORD}).ok)
        page.goto("/#/parametres/notifications")
        self.settle(page)
        row = page.locator("[data-connector=smtp]")
        row.locator("summary").click()
        # L'envoi d'e-mails appartient à l'administrateur : un Utilisateur ne peut pas en choisir le serveur.
        self.assertEqual(row.get_by_label("Serveur", exact=True).count(), 0)
        refused = context.request.put("/api/account/smtp", headers=H, data={"host": "127.0.0.1", "port": 587, "sender": "lea@example.org"})
        self.assertEqual(refused.status, 403)
        context.close()
