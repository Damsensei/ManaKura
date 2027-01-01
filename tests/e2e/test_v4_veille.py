"""Prix au moment d'acheter (navigateur réel) : comparaison et alerte occasion dans Ma liste et Envies,
surveillance des prix et clés eBay dans Paramètres. Serveur isolé, appels externes bloqués, relevés simulés.

E2E=1 python -m unittest tests.e2e.test_v4_veille -v — captures : screenshots/apres/veille/.
"""
import re
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "veille"
H = {"X-Requested-With": "fetch"}
NOW = "2026-12-26T10:00:00+01:00"


def offer(price, shop, name, **more):
    return {"price": price, "shop": shop, "name": name, "url": f"https://www.{shop}.fr/x", "offers": 3, "checked_at": NOW, **more}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class WatchBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    @classmethod
    def seed(cls):
        """« Veille Test » : série en envie, 3 tomes parus ; « Liste Test » : tome 1 à acheter."""
        context = cls.browser.new_context(base_url=cls.base)
        api = context.request
        assert api.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H).ok
        cls.ids = {}
        for title in ("Veille Test", "Liste Test"):
            made = api.post("/api/local/series/create", headers=H, data={"title": title, "publisher": "Éditions Fictives", "released": 3, "total": 3, "owned": "", "status": "terminee"}).json()
            data = api.get("/api/data").json()
            cls.ids[title] = [v["id"] for v in sorted(data["volumes"], key=lambda v: v["number"] or 0) if v["edition_id"] == made["edition_id"]]
            if title == "Veille Test":
                cls.series = next(e["series_id"] for e in data["editions"] if e["id"] == made["edition_id"])
        assert api.put(f"/api/wishlist/series/{cls.series}", headers=H, data={"wish": True, "priority": 1}).ok
        assert api.post("/api/todos", headers=H, data={"kind": "volume", "ref_id": cls.ids["Liste Test"][0], "label": "Liste Test t.1", "price": 7}).ok
        context.close()

    def setUp(self):
        SHOTS.mkdir(parents=True, exist_ok=True)

    def visit(self, width, steps):
        context, page, external, errors = self.open(width, 900)
        page.set_default_timeout(8000)
        try:
            steps(page, context.request)
        finally:
            context.close()
        self.assertEqual(external, [])
        self.assertEqual(errors, [])

    def with_prices(self, page, api):
        """Ajoute des prix relevés aux réponses réelles (le serveur d'essai ne lit aucune boutique)."""
        best = {"neuf": offer(7.2, "fnac", "FNAC"), "occasion": offer(2.5, "vinted", "Vinted")}

        def wishlist(route):
            data = route.fetch().json()
            for item in data["items"]:
                if item["series_id"] == self.series and item["kind"] == "series":
                    item["best"] = {k: {**v, "number": 2, "volume_id": self.ids["Veille Test"][1]} for k, v in best.items()}
                    if item["used_target"]:
                        item["target_hit"] = {**item["best"]["occasion"], "target": item["used_target"], "condition": "occasion"}
            route.fulfill(json=data)

        def todos(route):
            if route.request.method != "GET":
                return route.continue_()
            data = route.fetch().json()
            for t in data:
                t["best"] = best if t["ref_id"] == self.ids["Liste Test"][0] else {}
            return route.fulfill(json=data)
        page.route(re.compile(r"/api/wishlist\?"), wishlist)
        page.route(re.compile(r"/api/todos$"), todos)

    def test_wishes_compare_and_used_alert(self):
        def steps(page, api):
            api.put(f"/api/wishlist/series/{self.series}/target", headers=H, data={"target_price": None})
            self.with_prices(page, api)
            page.goto("/#/achats/envies")
            self.settle(page)
            row = page.locator(f'.envie-row[data-series-id="{self.series}"]')
            row.locator(".best-price[data-condition=occasion]", has_text="Vinted").wait_for()
            self.assertIn("tome 2", row.locator(".best-price[data-condition=neuf]").inner_text())
            # Seuil : occasion seulement, une valeur nulle est refusée.
            row.get_by_role("button", name="Alerte occasion : Veille Test").click()
            dialog = page.get_by_role("dialog", name="Alerte occasion")
            field = dialog.get_by_label("M'alerter si un tome d'occasion est à (€) ou moins")
            field.fill("0")
            dialog.get_by_role("button", name="Enregistrer").click()
            page.get_by_text("plus de 0 €").first.wait_for()
            field.fill("3")
            page.screenshot(path=str(SHOTS / f"alerte-{page.viewport_size['width']}.png"))
            dialog.get_by_role("button", name="Enregistrer").click()
            row.get_by_role("button", name="Alerte occasion ≤ 3,00").wait_for()
            row.get_by_text("Occasion à 2,50").wait_for()
            item = next(i for i in api.get("/api/wishlist").json()["items"] if i["series_id"] == self.series)
            self.assertEqual(item["used_target"], 3)
            self.assert_no_overflow(page, "envies")
            page.screenshot(path=str(SHOTS / f"envies-{page.viewport_size['width']}.png"), full_page=True)
            # Comparer une série : le tome se choisit, celui de l'occasion est proposé d'abord.
            row.get_by_role("button", name="Comparer les prix : Veille Test").click()
            compare = page.get_by_role("dialog", name="Comparer les prix : Veille Test")
            self.assertEqual(compare.get_by_label("Tome").input_value(), self.ids["Veille Test"][1])
            compare.locator(".value-shop").first.wait_for()
            with page.expect_response(lambda r: f"/api/volumes/{self.ids['Veille Test'][2]}/prices" in r.url):
                compare.get_by_label("Tome").select_option(label="Tome 3")
            compare.locator(".value-shop").first.wait_for()
            self.assert_no_overflow(page, "comparer")
            page.screenshot(path=str(SHOTS / f"comparer-{page.viewport_size['width']}.png"))
        for width in (390, 1440):
            with self.subTest(width=width):
                self.visit(width, steps)

    def test_list_compares_before_ordering(self):
        def steps(page, api):
            self.with_prices(page, api)
            page.goto("/#/achats")
            page.reload()  # la liste est lue au démarrage
            self.settle(page)
            card = page.locator(".todo-card", has_text="Liste Test t.1")
            self.assertIn("FNAC", card.locator(".best-price[data-condition=neuf]").inner_text())
            card.screenshot(path=str(SHOTS / f"liste-{page.viewport_size['width']}.png"))
            card.get_by_role("button", name="Comparer les prix : Liste Test t.1").click()
            compare = page.get_by_role("dialog", name="Comparer les prix : Liste Test — tome 1")
            compare.locator(".value-shop[data-shop=fnac]").wait_for()
            self.assertEqual(compare.get_by_label("Tome").count(), 0)
            page.keyboard.press("Escape")
            compare.wait_for(state="detached")
            card.get_by_role("button", name="Plus d'actions").click()
            page.get_by_role("menuitem", name=re.compile("Alerte occasion")).click()
            page.get_by_role("dialog", name="Alerte occasion").wait_for()
            self.assert_no_overflow(page, "liste")
        for width in (390, 1440):
            with self.subTest(width=width):
                self.visit(width, steps)

    def test_watch_settings_and_ebay_keys(self):
        def steps(page, api):
            width = page.viewport_size["width"]
            page.goto("/#/parametres/prix")
            page.get_by_role("heading", name="Surveillance des prix").wait_for()
            page.get_by_text("Le service « Boutiques » est inactif").wait_for()
            self.assertTrue(page.get_by_role("button", name="Lancer maintenant").is_disabled())
            self.assertIn("Clé à saisir", page.locator(".list-row", has=page.get_by_text("eBay", exact=True)).inner_text())
            page.get_by_label("Toutes les (heures)").fill("48")
            page.get_by_label("Tomes par passage").fill("5")
            page.get_by_label("Garder un prix (jours)").fill("14")
            page.locator("form", has=page.get_by_label("Tomes par passage")).get_by_role("button", name="Enregistrer").click()
            page.get_by_text("Surveillance enregistrée.").wait_for()
            st = api.get("/api/settings").json()
            self.assertEqual((st["price_watch_enabled"], st["price_watch_hours"], st["price_watch_count"], st["price_cache_days"]), (True, 48, 5, 14))
            page.get_by_text("Aucun passage pour l'instant").wait_for()
            self.assert_clean_view(page, f"veille-{width}")
            page.screenshot(path=str(SHOTS / f"parametres-{width}.png"), full_page=True)
            # Clés eBay : les deux ensemble, jamais réaffichées, retirables — dans Connecteurs.
            page.goto("/#/parametres/connecteurs")
            row = page.locator("[data-connector=ebay]")
            row.locator("summary").click()
            row.get_by_label("Identifiant (App ID)").fill("Mon-App.1")
            row.get_by_role("button", name="Enregistrer").click()
            page.get_by_text("Remplissez tous les champs.").wait_for()
            row.get_by_label("Secret (Cert ID)").fill("PRD-abc")
            page.screenshot(path=str(SHOTS / f"ebay-{width}.png"))
            row.get_by_role("button", name="Enregistrer").click()
            row.get_by_text("Clé enregistrée").wait_for()
            self.assertNotIn("PRD-abc", page.content())
            row.locator("summary").click()
            row.get_by_role("button", name="Retirer la clé").click()
            row.get_by_text("Clé enregistrée").wait_for(state="detached")
        for width in (390, 1440):
            with self.subTest(width=width):
                self.visit(width, steps)


if __name__ == "__main__":
    unittest.main()
