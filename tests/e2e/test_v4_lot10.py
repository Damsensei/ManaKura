"""Lot 10 dans le navigateur : onglet Plan unique, Découverte, tome déjà possédé dans une autre édition.

Serveur isolé de test_e2e.BrowserTests (connecteurs coupés, appels externes bloqués), sans ses tests.
Lancement : E2E=1 python -m unittest tests.e2e.test_v4_lot10 -v — captures : screenshots/apres/lot10/.
"""
import datetime
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "lot10"
H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class PlanBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    @classmethod
    def seed(cls):
        """« Plan Test » : t.1-2 possédés, t.3 paru, t.4 dans 40 jours ; édition spéciale dont le t.3 est
        possédé ; « Suivie Test » : suivie, aucun tome possédé."""
        context = cls.browser.new_context(base_url=cls.base)
        api = context.request
        assert api.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H).ok
        assert api.put("/api/settings", data={"monthly_budget": 60}, headers=H).ok
        made = api.post("/api/local/series/create", headers=H, data={
            "title": "Plan Test", "publisher": "Éditions Fictives", "released": 4, "total": 5, "owned": "1-2", "status": "en_cours"}).json()
        cls.series, cls.main = made["series_id"], made["edition_id"]
        special = api.post(f"/api/series/{cls.series}/editions", headers=H, data={
            "title": "Édition spéciale", "publisher": "Éditions Fictives", "released": 3, "total": 3, "owned": "3"})
        assert special.ok, special.text()
        followed = api.post("/api/local/series/create", headers=H, data={
            "title": "Suivie Test", "publisher": "Éditions Fictives", "released": 2, "total": 2, "owned": "", "status": "terminee"})
        assert followed.ok, followed.text()
        volumes = {v["number"]: v["id"] for v in api.get("/api/data").json()["volumes"] if v["edition_id"] == cls.main}
        cls.third, cls.fourth = volumes[3], volumes[4]
        upcoming = volumes[5]
        cls.upcoming = upcoming
        cls.day = (datetime.date.today() + datetime.timedelta(days=40)).isoformat()
        assert api.put(f"/api/catalog/volume/{upcoming}", headers=H, data={"field": "release_date", "value": cls.day}).ok
        context.close()

    def setUp(self):
        SHOTS.mkdir(parents=True, exist_ok=True)

    def run_page(self, width, steps):
        context, page, external, errors = self.open(width, 900)
        page.set_default_timeout(8000)
        try:
            steps(page, context.request)
        finally:
            context.close()
        self.assertEqual(external, [])
        self.assertEqual(errors, [])

    def test_1_single_plan_tab(self):
        def steps(page, _api):
            page.goto("/#/achats/plan")
            self.settle(page)
            tabs = page.locator(".achats .tabs a, .achats .tabs [role=tab]").all_inner_texts()
            self.assertEqual([t.strip() for t in tabs], ["Ma liste", "Envies", "Budget", "Plan"])
            # Séries suivies sans tome possédé proposées ; tome possédé en édition spéciale absent.
            buy = page.locator("[data-testid=plan-achats]")
            buy.get_by_text("Série suivie à commencer").first.wait_for()
            self.assertEqual(buy.locator(f'[data-volume-id="{self.fourth}"]').count(), 1)
            self.assertEqual(buy.locator(f'[data-volume-id="{self.third}"]').count(), 0)
            # Mois de la sortie : déplié, le tome se précommande et le mois le compte.
            month = page.locator(f'.plan-month[data-month="{self.day[:7]}"]')
            month.locator("summary").click()
            month.locator(f'[data-volume-id="{self.upcoming}"]').wait_for()
            self.assert_clean_view(page, f"plan-{width}")
            page.screenshot(path=str(SHOTS / f"plan-{width}.png"), full_page=True)
            page.get_by_role("button", name="Calendrier", exact=True).click()
            page.locator(".mcal").wait_for()
            self.assert_clean_view(page, f"plan-calendrier-{width}")
            page.screenshot(path=str(SHOTS / f"plan-calendrier-{width}.png"))
            page.get_by_role("button", name="Par mois", exact=True).click()
            # Agenda et Discord conservés.
            page.get_by_text("Recevoir les sorties").click()
            page.get_by_role("button", name="Envoyer sur Discord").wait_for()
            page.locator(".share-calendar").wait_for()
            # Découverte : désactivée au départ ; sans analyse, renvoie vers les idées.
            toggle = page.locator("label.switch", has_text="Découverte")
            self.assertFalse(toggle.locator("input").is_checked())
            toggle.click()
            page.get_by_role("link", name="Ouvrir les idées").wait_for()
            self.assertEqual(page.get_by_role("group", name="Stratégie").count(), 0)
            self.assert_clean_view(page, f"decouverte-{width}")
            page.screenshot(path=str(SHOTS / f"decouverte-{width}.png"), full_page=True)
            toggle.click()
            page.get_by_role("group", name="Stratégie").wait_for()
        for width in (390, 1440):
            with self.subTest(width=width):
                self.run_page(width, steps)

    def test_2_owned_in_another_edition(self):
        def steps(page, _api):
            page.goto(f"/#/serie/{self.series}")
            self.settle(page)
            page.locator(f'[data-volume-id="{self.third}"][data-state="autre-edition"]').first.wait_for()
            page.goto(f"/#/serie/{self.series}/tome/{self.third}")
            panel = page.locator(".tome-panel")
            panel.get_by_text("Déjà possédé en « Édition spéciale »").first.wait_for()
            self.assertEqual(panel.get_by_text("À paraître").count(), 0)      # paru, date inconnue
            panel.get_by_role("button", name="Ajouter à la liste").wait_for()
            page.wait_for_timeout(400)                                       # fin de l'ouverture du volet
            self.assert_no_overflow(page, f"tome-{width}")
            page.screenshot(path=str(SHOTS / f"tome-{width}.png"))
        for width in (390, 1440):
            with self.subTest(width=width):
                self.run_page(width, steps)

    def test_3_preorder_and_manual_add(self):
        def steps(page, api):
            page.goto("/#/achats/plan")
            month = page.locator(f'.plan-month[data-month="{self.day[:7]}"]')
            month.locator("summary").click()
            row = month.locator(f'[data-volume-id="{self.upcoming}"]')
            row.get_by_role("button", name="Précommander").click()
            row.get_by_text("Précommandé", exact=True).wait_for()      # mois resté ouvert après mise à jour
            month.get_by_text("1 précommandé").wait_for()
            # Ajout à la main du tome possédé ailleurs : il revient dans le plan.
            page.goto(f"/#/serie/{self.series}/tome/{self.third}")
            page.locator(".tome-panel").get_by_role("button", name="Ajouter à la liste").click()
            page.locator('.tome-panel[data-state="manquant"]').wait_for()
            ids = {i["id"] for i in api.post("/api/plan", data={}, headers=H).json()["plan"]["items"]}
            self.assertIn(self.third, ids)
        self.run_page(1440, steps)


if __name__ == "__main__":
    unittest.main()
