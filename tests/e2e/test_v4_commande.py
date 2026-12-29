"""Achat en ligne (panier → commande → réception) et serveur d'envoi réglé dans l'interface.

Serveur isolé de test_e2e.BrowserTests, appels externes bloqués. Lancement :
E2E=1 python -m unittest tests.e2e.test_v4_commande -v — captures : screenshots/apres/commande/.
"""
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "commande"
H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class OrderBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    @classmethod
    def seed(cls):
        """« Commande Test » : 3 tomes parus à acheter, le premier avec ISBN 978."""
        context = cls.browser.new_context(base_url=cls.base)
        api = context.request
        assert api.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H).ok
        made = api.post("/api/local/series/create", headers=H, data={
            "title": "Commande Test", "publisher": "Éditions Fictives", "released": 3, "total": 3, "owned": "", "status": "terminee"}).json()
        cls.ids = [v["id"] for v in sorted(api.get("/api/data").json()["volumes"], key=lambda v: v["number"] or 0) if v["edition_id"] == made["edition_id"]]
        assert api.put(f"/api/catalog/volume/{cls.ids[0]}", headers=H, data={"field": "isbn", "value": "9782723488525"}).ok
        for number, volume in enumerate(cls.ids, start=1):
            assert api.post("/api/todos", headers=H, data={"kind": "volume", "ref_id": volume, "label": f"Commande Test t.{number}", "price": 7}).ok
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

    def test_1_basket_order_then_partial_reception(self):
        def steps(page, api):
            page.goto("/#/achats")
            self.settle(page)
            page.get_by_role("button", name="Acheter en ligne").click()
            dialog = page.get_by_role("dialog", name="Acheter en ligne")
            # Amazon : lien groupé pour le tome qui a un ISBN, les deux autres page par page.
            cart = dialog.get_by_role("link", name="Ouvrir le panier Amazon (1 tome)")
            self.assertIn("/gp/aws/cart/add.html?ASIN.1=2723488527&Quantity.1=1", cart.get_attribute("href"))
            self.assertIn("noreferrer", cart.get_attribute("rel"))
            dialog.get_by_text("2 tomes sans référence Amazon").wait_for()
            page.screenshot(path=str(SHOTS / "panier-amazon-390.png"))
            # FNAC : une page à la fois.
            dialog.get_by_label("Boutique").select_option("fnac")
            dialog.get_by_text("1 sur 3").wait_for()
            self.assertIn("fnac.com", dialog.get_by_role("link", name="Ouvrir sur FNAC").get_attribute("href"))
            self.assert_no_overflow(page, "panier-fnac")
            page.screenshot(path=str(SHOTS / "panier-fnac-390.png"))
            dialog.get_by_role("button", name="J'ai commandé").click()
            order = page.get_by_role("dialog", name="Commander 3 articles")
            self.assertEqual(order.get_by_label("Boutique").input_value(), "FNAC")
            order.locator(".btn--primary").click()
            page.get_by_text("3 articles commandés").wait_for()
            mine = lambda: {v["id"]: v["state"] for v in api.get("/api/data").json()["volumes"] if v["id"] in self.ids}  # noqa: E731
            self.assertNotIn("possede", mine().values(), "commandé n'est pas possédé")
            # Colis partiel : le tome 3 n'est pas arrivé.
            page.get_by_role("button", name="Confirmer la réception : commandé").click()
            receive = page.get_by_role("dialog", name="Confirmer la réception")
            receive.get_by_label("Commande Test t.3").uncheck()
            self.assert_no_overflow(page, "reception")
            page.screenshot(path=str(SHOTS / "reception-390.png"))
            receive.get_by_role("button", name="Marquer reçu").click()
            page.get_by_text("2 articles reçus").wait_for()
            self.assertEqual([mine()[i] == "possede" for i in self.ids], [True, True, False])
        self.run_page(390, steps)

    def test_2_store_mode_has_no_online_purchase(self):
        def steps(page, _api):
            page.goto("/#/magasin")
            self.settle(page)
            self.assertEqual(page.get_by_role("button", name="Acheter en ligne").count(), 0)
        self.run_page(390, steps)

    def test_2b_store_cart_without_budget_shows_no_null(self):
        """Budget injoignable : le panier vide ne doit pas afficher « null »."""
        context, page, _external, _errors = self.open(390, 900)
        try:
            page.route("**/api/budget/overview*", lambda route: route.fulfill(status=503, body="{}"))
            page.goto("/#/magasin")
            self.settle(page)
            cart = page.locator(".shop-cart")
            cart.get_by_text("Vide.").wait_for()
            self.assertNotIn("null", cart.inner_text())
        finally:
            context.close()

    def test_3_mail_server_is_set_in_connected_services(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                def steps(page, api, width=width):
                    page.goto("/#/parametres/notifications")
                    self.settle(page)
                    row = page.locator("[data-connector=smtp]")
                    row.locator("summary").click()
                    row.get_by_label("Serveur", exact=True).fill("smtp.example.org")
                    row.get_by_label("Sécurité").select_option("ssl")
                    self.assertEqual(row.get_by_label("Port").input_value(), "465")
                    row.get_by_label("Identifiant").fill("moi@example.org")
                    row.get_by_label("Mot de passe").fill("fictif-1234")
                    row.get_by_label("Adresse d'expédition").fill("moi@example.org")
                    self.assert_no_overflow(page, "smtp")
                    row.scroll_into_view_if_needed()
                    page.screenshot(path=str(SHOTS / f"smtp-{width}.png"), full_page=True)
                    row.get_by_role("button", name="Enregistrer").click()
                    page.get_by_text("Serveur d'envoi enregistré.").wait_for()
                    self.assertTrue(api.get("/api/account/smtp").json()["configured"])
                    row = page.locator("[data-connector=smtp]")
                    row.locator("summary").click()
                    self.assertEqual(row.get_by_label("Mot de passe").input_value(), "")
                    row.get_by_role("button", name="Tester").wait_for()
                    # L'envoi est alors proposé dans le partage de la liste cadeaux.
                    page.goto("/#/achats/envies")
                    page.get_by_role("button", name="Partager").click()
                    gift = page.get_by_role("dialog", name="Partager une liste cadeaux")
                    gift.locator("summary", has_text="Envoyer par e-mail").click()
                    gift.get_by_label("Destinataire(s)").wait_for()
                    self.assert_no_overflow(page, "partage-mail")
                    page.screenshot(path=str(SHOTS / f"partage-mail-{width}.png"))
                    self.assertTrue(api.delete("/api/account/smtp", headers=H).ok)
                self.run_page(width, steps)


if __name__ == "__main__":
    unittest.main()
