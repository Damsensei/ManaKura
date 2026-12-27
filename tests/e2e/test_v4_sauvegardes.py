"""Paramètres › Sauvegardes sur un serveur (navigateur réel) : sauvegarde chiffrée, mauvaise phrase, aperçu,
restauration, retour arrière ; « Synchroniser avec MangaTrack » inerte ; carte de l'APK servi (Aide).

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_sauvegardes -v
Captures : tests/e2e/screenshots/apres/sauvegardes/ (390 et 1440 px, clair et sombre)."""
import tempfile
import unittest
from pathlib import Path

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "sauvegardes"
PHRASE = "les cerisiers fleurissent en avril"


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class BackupScreenTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def visit(self, page, section):
        page.goto(f"/#/parametres/{section}")
        self.settle(page)

    def test_encrypted_backup_restore_and_return(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(30000)
        try:
            self.visit(page, "sauvegardes")
            page.get_by_text("Chiffrer avec une phrase").click()
            page.get_by_role("button", name="Tout le serveur").click()
            dialog = page.locator("dialog")
            self.assertIn("définitivement illisible", dialog.inner_text())
            dialog.get_by_label("Phrase", exact=True).fill(PHRASE)
            dialog.get_by_label("La même, une seconde fois").fill(PHRASE)
            with page.expect_download() as waiting:
                dialog.get_by_role("button", name="J'ai noté ma phrase").click()
            with tempfile.TemporaryDirectory() as folder:
                kept = Path(folder) / waiting.value.suggested_filename
                waiting.value.save_as(kept)
                self.assertTrue(kept.name.endswith(".zip.chiffre"), kept.name)
                self.assertTrue(kept.read_bytes().startswith(b"MTCOFFR1"))
                page.set_input_files("#vault-file", str(kept))
                dialog.get_by_label("Phrase secrète").fill("une autre phrase que la bonne")
                dialog.get_by_role("button", name="Ouvrir").click()
                page.locator(".toast", has_text="hrase").wait_for()
                dialog.get_by_label("Phrase secrète").fill(PHRASE)
                dialog.get_by_role("button", name="Ouvrir").click()
                page.get_by_text("Contenu de la sauvegarde").wait_for()
                page.screenshot(path=str(SHOTS / "apercu-390.png"))
                dialog.get_by_role("button", name="Restaurer").click()
                page.get_by_text("Points de retour").wait_for()
            page.get_by_role("button", name="Revenir à cet état").first.click()
            page.locator("dialog").get_by_role("button", name="Revenir en arrière").click()
            page.get_by_text("Avant le retour arrière").wait_for()
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_former_formats_are_still_there(self):
        context, page, external, _errors = self.open(1440, 900)
        try:
            self.visit(page, "sauvegardes")
            page.get_by_text("Autres formats").click()
            with page.expect_download() as base_file:
                page.get_by_role("button", name="Base complète (.db)").click()
            self.assertTrue(Path(base_file.value.path()).read_bytes().startswith(b"SQLite format 3"))
            with page.expect_download() as waiting:
                page.get_by_role("button", name="Données personnelles (.json)").click()
            with tempfile.TemporaryDirectory() as folder:
                kept = Path(folder) / "perso.json"
                waiting.value.save_as(kept)
                page.set_input_files("#vault-file", str(kept))
                page.locator("dialog").get_by_role("button", name="Restaurer").click()
                page.locator(".toast", has_text="Sauvegarde personnelle restaurée").wait_for()
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_future_service_makes_no_request(self):
        context, page, external, _errors = self.open(1440, 900)
        try:
            self.visit(page, "sauvegardes")
            asked = []
            page.on("request", lambda r: asked.append(r.url))
            button = page.get_by_role("button", name="Activer Synchroniser avec MangaTrack")
            self.assertTrue(button.is_disabled())
            button.dispatch_event("click")
            button.evaluate("b => b.click()")
            page.wait_for_timeout(500)
            self.assertEqual(asked, [])
            self.assertIn("Bientôt disponible", page.inner_text("#view"))
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_screens(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for section in ("sauvegardes", "aide"):
            for width in (390, 1440):
                for theme in ("light", "dark"):
                    with self.subTest(section=section, width=width, theme=theme):
                        context, page, external, errors = self.open(width, 900)
                        try:
                            page.emulate_media(color_scheme=theme)
                            self.visit(page, section)
                            page.get_by_role("heading", name="Application Android" if section == "aide" else "Restaurer").wait_for()
                            self.assert_clean_view(page, f"{section} {width}")
                            self.assert_no_overflow(page, f"{section} {width}")
                            page.screenshot(path=str(SHOTS / f"{section}-{width}-{theme}.png"), full_page=True)
                        finally:
                            context.close()
                        self.assertEqual(external, [])
                        self.assertEqual([e for e in errors if "favicon" not in e], [])


if __name__ == "__main__":
    unittest.main()
