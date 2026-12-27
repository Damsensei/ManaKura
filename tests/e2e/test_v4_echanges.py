"""Importer / Exporter et créateurs, navigateur réel : téléphone et ordinateur, clair et sombre.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_echanges -v (captures dans E2E_SHOTS si défini)
"""
import os
import unittest
from pathlib import Path

from tests.e2e import test_e2e as base

CSV = "Titre;Tome;EAN;Prix d'achat;Couleur\nÉchange fictif;1;9782000000013;7,50;bleu\nÉchange fictif;3;;;\nÉchange fictif;1;9782000000013;5;\n"


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ExchangeBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)

    @classmethod
    def seed(cls):
        base.BrowserTests.seed.__func__(cls)
        context = cls.browser.new_context(base_url=cls.base)
        headers = {"X-Requested-With": "fetch"}
        context.request.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=headers)
        cls.series = context.request.post("/api/local/series/create", headers=headers, data={
            "title": "Échos Fictifs", "publisher": "Studio Démo", "released": 3, "total": 3, "owned": "1-2", "status": "en_cours",
            "authors": "Aïko Fictive, Ren Imaginaire"}).json()["series_id"]
        context.close()

    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    def go(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def shot(self, page, name):
        if os.getenv("E2E_SHOTS"):
            page.screenshot(path=str(Path(os.environ["E2E_SHOTS"]) / f"{name}.png"), full_page=True)

    def fits(self, page):
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)

    def test_import_preview_confirm_and_undo(self):
        for width, height in ((390, 844), (1440, 900)):
            with self.subTest(width=width):
                context, page, _, errors = self.open(width, height)
                self.go(page, "parametres/transfert")
                self.assertIn("Collection concernée", page.get_by_test_id("transfert-cible").inner_text())
                page.set_input_files("#transfer-file", {"name": "autre.csv", "mimeType": "text/csv", "buffer": CSV.encode()})
                report = page.get_by_test_id("transfert-apercu")
                report.get_by_text("2 tomes ajoutés à la collection").wait_for()
                self.assertIn("Couleur", report.inner_text())
                self.assertIn("Ligne 4", report.inner_text())
                self.fits(page)
                self.shot(page, f"import-{width}")
                report.get_by_role("button", name="Importer dans").click()
                report.get_by_text("Import terminé").wait_for()
                report.get_by_role("button", name="Annuler cet import").click()
                page.get_by_role("dialog").get_by_role("button", name="Annuler l'import").click()
                page.get_by_text("Import annulé", exact=False).first.wait_for()
                self.assertEqual(errors, [])
                context.close()

    def test_import_names_the_target_before_confirming(self):
        context, page, _, errors = self.open(390, 844)
        headers = {"X-Requested-With": "fetch"}
        other = context.request.post("/api/collections", headers=headers, data={"name": "Grenier"}).json()["id"]
        context.request.post(f"/api/collections/{other}/activer", headers=headers)
        try:
            page.reload()
            self.go(page, "parametres/transfert")
            page.set_input_files("#transfer-file", {"name": "autre.csv", "mimeType": "text/csv", "buffer": CSV.encode()})
            report = page.get_by_test_id("transfert-apercu")
            target = report.locator(".collection-target")
            target.wait_for()
            self.assertIn("Importer dans : Grenier", " ".join(target.inner_text().split()))
            self.assertIn("1 prix payé", report.inner_text())
            self.fits(page)
            self.shot(page, "import-cible-390")
            report.get_by_role("button", name="Importer dans « Grenier »").click()
            report.get_by_text("Import terminé").wait_for()
            titles = {c["id"]: c["volumes"] for c in context.request.get("/api/collections").json()}
            self.assertEqual(titles[other], 2)
            self.assertEqual(errors, [])
        finally:
            first = next(c["id"] for c in context.request.get("/api/collections").json() if c["id"] != other)
            context.request.post(f"/api/collections/{first}/activer", headers=headers)
            context.close()

    def test_workbook_by_mail(self):
        """Serveur d'envoi simulé : le bouton n'apparaît que s'il est réglé, et la demande part avec les adresses saisies."""
        context, page, _, errors = self.open(390, 844)
        sent = []
        page.route("**/api/status", lambda r: r.fulfill(json={**r.fetch().json(), "mail": True, "mail_default_to": "a@example.org"}))
        page.route("**/api/mail", lambda r: (sent.append(r.request.post_data_json), r.fulfill(json={"ok": True})))
        page.reload()
        self.go(page, "parametres/transfert")
        page.get_by_role("button", name="Envoyer par e-mail").click()
        dialog = page.get_by_role("dialog", name="Envoyer le classeur")
        dialog.get_by_label("Destinataire(s)").fill("a@example.org, b@example.org")
        dialog.get_by_role("button", name="Envoyer").click()
        page.get_by_text("Classeur envoyé.").wait_for()
        self.assertEqual(sent, [{"to": ["a@example.org", "b@example.org"], "subject": "Ma collection manga"}])
        self.assertEqual(errors, [])
        context.close()

    def test_export_downloads(self):
        context, page, _, errors = self.open(390, 844)
        self.go(page, "parametres/transfert")
        with page.expect_download() as waiting:
            page.get_by_role("button", name="Toute la collection (CSV)").click()
        self.assertTrue(Path(waiting.value.path()).read_bytes().startswith("\ufeffLigne MangaTrack v1;".encode()))
        self.assertEqual(errors, [])
        context.close()

    def test_creator_from_series_to_follow(self):
        for width, height in ((390, 844), (1440, 900)):
            with self.subTest(width=width):
                context, page, _, errors = self.open(width, height)
                self.go(page, f"serie/{self.series}")
                page.locator(".serie-sub a").first.click()
                page.get_by_test_id("createur-oeuvres").wait_for()
                self.assertIn("/createur/local", page.url)
                self.fits(page)
                self.shot(page, f"createur-{width}")
                page.get_by_role("button", name="Suivre", exact=True).click()
                page.get_by_role("dialog").get_by_role("button", name="Suivre", exact=True).click()
                page.get_by_role("button", name="Ne plus suivre").wait_for()
                self.go(page, "collection/createurs")
                page.get_by_text("Suivis (1)").wait_for()
                self.fits(page)
                self.shot(page, f"createurs-suivis-{width}")
                page.locator(".list-row-main", has_text="Aïko Fictive").first.click()
                page.get_by_role("button", name="Ne plus suivre").click()
                page.get_by_role("button", name="Suivre", exact=True).wait_for()
                self.assertEqual(errors, [])
                context.close()

    def test_other_widths_and_dark_theme(self):
        for width, height in ((390, 844), (768, 1024), (1920, 1080)):
            with self.subTest(width=width):
                context, page, _, errors = self.open(width, height)
                page.emulate_media(color_scheme="dark")
                for name, route in (("transfert", "parametres/transfert"), ("createur", "collection/createurs"), ("serie", f"serie/{self.series}")):
                    self.go(page, route)
                    self.fits(page)
                    self.shot(page, f"sombre-{name}-{width}")
                self.assertEqual(errors, [])
                context.close()

    def test_creator_in_global_search(self):
        context, page, _, errors = self.open(1440, 900)
        page.fill("#global-search", "fictive")
        page.locator('[data-group="createurs"] [role=option]').first.wait_for()
        self.assertEqual(errors, [])
        context.close()


if __name__ == "__main__":
    unittest.main()
