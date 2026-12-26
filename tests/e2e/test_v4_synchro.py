"""Paramètres › Synchronisation côté serveur (navigateur réel) : télécharger l'application, associer un
téléphone avec le code affiché, le voir dans la liste, le révoquer.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_synchro -v
Captures : tests/e2e/screenshots/apres/synchro/ (390 et 1440 px)."""
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "synchro"
H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ServerSyncScreenTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def test_pair_with_the_displayed_code_then_revoke(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width in (390, 1440):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                try:
                    page.goto("/#/parametres/synchro")
                    self.settle(page)
                    self.assertIn("Aucun téléphone associé", page.inner_text("#view"))
                    self.assertEqual(page.get_by_role("link", name="Télécharger").get_attribute("href"), "/telecharger/MangaTrack.apk")
                    page.get_by_role("button", name="Associer un téléphone").click()
                    code = page.locator(".pair-code").inner_text()
                    self.assertIn(self.base, page.inner_text("#view"))
                    page.screenshot(path=str(SHOTS / f"code-{width}.png"), full_page=True)
                    answer = context.request.post("/api/appareils/associer", headers=H, data={"code": code, "name": "Téléphone d'essai"})
                    self.assertEqual(answer.status, 201, answer.text())
                    page.reload()
                    self.settle(page)
                    row = page.locator(".list-row", has_text="Téléphone d'essai")
                    row.wait_for()
                    self.assert_clean_view(page, f"synchro {width}")
                    self.assert_no_overflow(page, f"synchro {width}")
                    row.get_by_role("button", name="Révoquer").click()
                    page.locator("dialog").get_by_role("button", name="Révoquer").click()
                    page.get_by_text("Aucun téléphone associé").wait_for()
                finally:
                    context.close()
                self.assertEqual(external, [])
                self.assertEqual([e for e in errors if "favicon" not in e], [])


if __name__ == "__main__":
    unittest.main()
