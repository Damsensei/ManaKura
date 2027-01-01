"""Lot 9 (navigateur réel) : inventaire du mode magasin, « Annuler », prix cible atteint, nouvelles
éditions sur l'accueil, jeton d'API personnel. Aucun réseau : serveur de test, données fictives.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_lot9 -v
Captures : tests/e2e/screenshots/apres/lot9/ (390 et 1440 px)."""
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "lot9"
H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class Lot9Tests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def setUp(self):
        SHOTS.mkdir(parents=True, exist_ok=True)

    def state(self, context, volume_id):
        return next(v for v in context.request.get("/api/data").json()["volumes"] if v["id"] == volume_id)["state"]

    def visit(self, width, scenario):
        with self.subTest(width=width):
            context, page, external, errors = self.open(width, 900)
            page.set_default_timeout(8000)
            try:
                scenario(context, page, width)
                self.assert_clean_view(page, f"{scenario.__name__} {width}")
            finally:
                page.unroute_all(behavior="ignoreErrors")  # réponse simulée encore en cours : son échec sortirait à la visite suivante
                context.close()
            self.assertEqual(external, [], "aucune requête externe ne doit partir du navigateur")
            self.assertEqual([e for e in errors if "favicon" not in e], [])

    def test_inventory_marks_counts_and_undoes(self):
        def inventory(context, page, width):
            missing, owned = self.store_missing["id"], self.store_owned["id"]
            page.goto("/#/magasin")
            self.settle(page)
            page.locator("label.switch", has_text="Inventaire").click()
            self.assertFalse(page.locator(".shop-cart").is_visible())
            field = page.get_by_role("searchbox", name="ISBN ou titre")
            counter = page.get_by_test_id("inventaire-compteur")
            for isbn in ("9782505088288", "9782723492607", "9782505088288", "9791032700013"):
                field.fill(isbn)
                field.press("Enter")
                page.wait_for_timeout(400)
            page.get_by_text("ISBN 9791032700013 inconnu de votre catalogue.").wait_for()
            self.assertEqual(counter.inner_text(), "1 tome ajouté · 1 déjà possédé · 1 inconnu")
            self.assertEqual(self.state(context, missing), "possede")
            self.assertEqual(field.input_value(), "")
            page.screenshot(path=str(SHOTS / f"inventaire-{width}.png"), full_page=True)
            page.locator("li[data-kind=ajoute]").get_by_role("button", name="Annuler").click()
            page.locator("li[data-kind=annule]").wait_for()
            self.assertEqual((self.state(context, missing), self.state(context, owned)), ("manquant", "possede"))
            page.locator("label.switch", has_text="Inventaire").click()
            page.locator(".shop-cart").wait_for()
        for width in (390, 1440):
            self.visit(width, inventory)

    CAMERA = """() => {
      window.codes = [];
      window.BarcodeDetector = class { async detect() { return window.codes.length ? [{ rawValue: window.codes[0] }] : []; } };
      navigator.mediaDevices.getUserMedia = async () => { const c = document.createElement("canvas"); c.getContext("2d").fillRect(0, 0, 9, 9); return c.captureStream(5); };
    }"""

    def test_inventory_camera_stays_open_between_volumes(self):
        def camera(context, page, width):
            page.evaluate(self.CAMERA)
            page.goto("/#/magasin")
            self.settle(page)
            page.locator("label.switch", has_text="Inventaire").click()
            page.locator(".search-prompt").get_by_role("button", name="Scanner").click()
            dialog = page.locator("dialog[open]")
            dialog.wait_for()
            for isbn, text in (("9782505088288", "1 tome ajouté."), ("9782723492607", "1 tome ajouté · 1 déjà possédé.")):
                page.evaluate("(code) => { window.codes = [code]; }", isbn)
                dialog.get_by_text(text).wait_for()
                page.wait_for_timeout(700)  # même code toujours devant la caméra : compté une seule fois
            page.screenshot(path=str(SHOTS / f"scan-{width}.png"))
            dialog.get_by_role("button", name="Fermer").click()
            self.assertEqual(page.get_by_test_id("inventaire-compteur").inner_text(), "1 tome ajouté · 1 déjà possédé")
            page.locator("li[data-kind=ajoute]").get_by_role("button", name="Annuler").click()
            page.locator("li[data-kind=annule]").wait_for()
            self.assertEqual(self.state(context, self.store_missing["id"]), "manquant")
        self.visit(390, camera)

    def test_undo_after_owned_and_removed(self):
        def undo(context, page, width):
            volume = self.store_missing
            series = next(e for e in context.request.get("/api/data").json()["editions"] if e["id"] == volume["edition_id"])["series_id"]
            page.goto(f"/#/serie/{series}/tome/{volume['id']}")
            self.settle(page)
            toast = page.locator(".toast", has_text="marqué possédé")
            page.get_by_role("button", name="Marquer possédé", exact=True).click()
            toast.get_by_role("button", name="Annuler").wait_for()
            self.assertEqual(self.state(context, volume["id"]), "possede")
            page.get_by_role("button", name="Retirer de la collection").wait_for()
            page.screenshot(path=str(SHOTS / f"annuler-{width}.png"))
            toast.get_by_role("button", name="Annuler").click()
            page.get_by_text("Action annulée.").wait_for()
            page.get_by_role("button", name="Marquer possédé", exact=True).wait_for()
            self.assertEqual(self.state(context, volume["id"]), "manquant")
        for width in (390, 1440):
            self.visit(width, undo)

    def test_target_reached_and_new_edition_are_shown(self):
        def shown(context, page, width):
            data = context.request.get("/api/data").json()
            edition = data["editions"][0]
            data["new_editions"] = [{"id": "e-deluxe", "series_id": edition["series_id"], "series": edition["series"], "edition": "Édition Deluxe",
                                     "publisher": "Éditions Fictives", "volumes": 1, "release_date": "2027-02-03", "image": None,
                                     "found_at": "2026-12-26T10:00:00+01:00"}]
            todos = context.request.get("/api/todos").json()
            todo = next(t for t in todos if t["status"] == "a_acheter")
            todo.update(target_price=5, target_hit={"target": 5, "price": 4.5, "shop": "vinted", "name": "Vinted", "condition": "occasion",
                                                    "url": "https://www.vinted.fr/x", "checked_at": "2026-12-26T10:00:00+01:00"},
                        best={"occasion": {"price": 4.5, "shop": "vinted", "name": "Vinted", "url": "https://www.vinted.fr/x", "offers": 3, "checked_at": "2026-12-26T10:00:00+01:00"}})
            page.route("**/api/data", lambda r: r.fulfill(json=data))
            page.route("**/api/todos", lambda r: r.fulfill(json=todos))
            sent = []
            page.route("**/api/new-editions/*/dismiss", lambda r: (sent.append(r.request.url), data.update(new_editions=[]), r.fulfill(json={"status": "ok"})))
            page.goto("/#/achats")
            page.reload()
            self.settle(page)
            card = page.locator(f'.todo-card[data-todo-id="{todo["id"]}"]')
            card.get_by_text("Occasion à 4,50").wait_for()
            self.assertIn("Vinted", card.locator(".best-price[data-condition=occasion]").inner_text())
            self.assert_no_overflow(page, "liste")
            card.screenshot(path=str(SHOTS / f"cible-{width}.png"))
            self.assertTrue(context.request.put("/api/preferences", headers=H, data={"home": {"shown": ["reeditions"]}}).ok)
            page.goto("/#/")
            page.reload()
            self.settle(page)
            widget = page.locator("[data-widget=reeditions]")
            widget.get_by_text("Édition Deluxe").wait_for()
            widget.screenshot(path=str(SHOTS / f"reeditions-{width}.png"))
            widget.get_by_role("button", name="Ne plus afficher").click()
            widget.get_by_text("Aucune nouvelle édition").wait_for()
            self.assertEqual(len(sent), 1)
        for width in (390, 1440):
            self.visit(width, shown)

    def test_services_hold_their_own_keys(self):
        """Clé, webhook et pseudo se règlent dans la ligne du service ; valeurs jamais réaffichées."""
        def services(context, page, width):
            api = context.request
            # Chaque service se règle dans une seule rubrique : aucun oublié, aucun en double.
            placed = []
            for section in ("connecteurs", "prix", "notifications", "aide"):
                page.goto(f"/#/parametres/{section}")
                self.settle(page)
                placed += page.locator(".connector-row[data-connector]").evaluate_all("(rows) => rows.map((r) => r.dataset.connector)")
            self.assertEqual(sorted(placed), sorted(c["id"] for c in api.get("/api/connectors").json()))
            for section, service, label, value, tag in (
                    ("connecteurs", "github", "Jeton GitHub (signalements)", "github_pat_fictif123", "Jeton enregistré"),
                    ("connecteurs", "discord", "Adresse du webhook", "https://discord.com/api/webhooks/1/fictif", "Webhook enregistré"),
                    ("connecteurs", "googlebooks", "Clé Google Books", "AIzaFictive123", "Clé enregistrée"),
                    ("connecteurs", "mangacollec", "Pseudo MangaCollec (profil public)", "lecteur-test", "lecteur-test")):
                if not page.url.endswith(section):
                    page.goto(f"/#/parametres/{section}")
                    self.settle(page)
                row = page.locator(f'[data-connector="{service}"]')
                row.locator("summary").click()
                row.get_by_label(label).fill(value)
                row.get_by_role("button", name="Enregistrer").click()
                row.locator(".tag", has_text=tag).wait_for()
                if service != "mangacollec":
                    self.assertNotIn(value, page.content())
            page.locator('[data-connector="mangacollec"] summary').click()
            page.locator('[data-connector="googlebooks"] summary').click()
            self.assert_clean_view(page, f"services-{width}")
            page.screenshot(path=str(SHOTS / f"services-{width}.png"), full_page=True)
            page.goto("/#/parametres/notifications")
            row = page.locator("[data-service=discord]")
            row.get_by_text("Actif", exact=True).wait_for()
            self.assertEqual(row.locator("a").get_attribute("href"), "#/parametres/connecteurs?service=discord")
            self.assertEqual(page.get_by_text("Aucun salon relié").count(), 0)
            page.screenshot(path=str(SHOTS / f"notifications-{width}.png"), full_page=True)
            # Remise à l'état initial pour la largeur suivante et les autres tests.
            self.assertTrue(api.put("/api/account/integrations", headers=H, data={
                "google_books_api_key": "", "github_token": "", "discord_webhook": ""}).ok)
            self.assertTrue(api.put("/api/connectors/mangacollec", headers=H, data={"enabled": False}).ok)
        for width in (390, 1440):
            self.visit(width, services)

    def test_unreadable_source_is_explained_and_a_drop_is_confirmed(self):
        def look(context, page, width):
            sent = []

            def sources(route):
                body = route.fetch().json()
                body["mangacollec"].update(user="lecteur", changed={"since": "2026-12-27T05:00:00+01:00", "tried": "2026-12-28T05:00:00+01:00"},
                                           shrunk={"losses": {"possessions": [512, 3, 509]}, "at": "2026-12-28T05:00:00+01:00"})
                route.fulfill(json=body)

            def status(route):
                route.fulfill(json={**route.fetch().json(), "user": "lecteur", "source_changed": True})

            def start(route):
                sent.append(route.request.post_data_json)
                route.fulfill(json={"status": "started"})
            page.route("**/api/sources", sources)
            page.route("**/api/status", status)
            page.route("**/api/sync", start)
            page.goto("/#/")
            page.reload()
            self.settle(page)
            page.goto("/#/parametres/connecteurs")
            self.settle(page)
            row = page.locator('[data-connector="mangacollec"]')
            row.locator("summary").click()
            row.get_by_text("Votre collection est intacte").wait_for()
            row.get_by_text("3 tomes au lieu de 512").wait_for()
            self.assert_no_overflow(page, "source illisible")
            page.screenshot(path=str(SHOTS / f"source-illisible-{width}.png"))
            row.get_by_role("button", name="Accepter cette baisse").click()
            page.get_by_role("button", name="Annuler").click()
            self.assertEqual(sent, [])
            row.get_by_role("button", name="Accepter cette baisse").click()
            page.get_by_role("button", name="Accepter", exact=True).click()
            page.wait_for_timeout(300)
            self.assertEqual(sent, [{"mode": "rapide", "accept": True}])
        for width in (390, 1440):
            self.visit(width, look)

    def test_mangacollec_account_is_changed_after_confirmation(self):
        def change(context, page, width):
            sent = []

            def sources(route):
                body = route.fetch().json()
                body["counts"]["mangacollec_possessions"] = 12
                route.fulfill(json=body)

            def status(route):
                body = route.fetch().json()
                body["user"] = "ancien"
                route.fulfill(json=body)

            def save(route):
                sent.append(route.request.post_data_json)
                route.fulfill(json={"status": "ok", "secrets": {}, "sync_started": False})
            page.route("**/api/sources", sources)
            page.route("**/api/status", status)
            page.route("**/api/account/integrations", save)
            page.goto("/#/parametres/connecteurs")
            page.reload()
            self.settle(page)
            row = page.locator('[data-connector="mangacollec"]')
            row.locator("summary").click()
            field = row.get_by_label("Pseudo MangaCollec (profil public)")
            self.assertEqual(field.input_value(), "ancien")
            field.fill("nouveau")
            row.get_by_role("button", name="Enregistrer").click()
            page.get_by_text("Les 12 tomes venant de « ancien »").wait_for()
            self.assert_no_overflow(page, "compte")
            page.screenshot(path=str(SHOTS / f"compte-mangacollec-{width}.png"))
            page.get_by_role("button", name="Annuler").click()
            self.assertEqual(sent, [])
            row.get_by_role("button", name="Enregistrer").click()
            page.get_by_role("button", name="Changer de compte").click()
            page.get_by_text("Compte « nouveau » enregistré").wait_for()
            self.assertEqual(sent, [{"mangacollec_user": "nouveau"}])
        for width in (390, 1440):
            self.visit(width, change)

    def test_api_token_is_shown_once_then_revoked(self):
        def token(context, page, width):
            page.goto("/#/parametres/avance")
            self.settle(page)
            page.get_by_role("button", name="Créer un jeton").click()
            field = page.get_by_label("Votre jeton")
            field.wait_for()
            value = field.input_value()
            self.assertTrue(value.startswith("mt_"))
            self.assert_no_overflow(page, "jeton")
            field.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"jeton-{width}.png"))
            script = self.playwright.request.new_context(base_url=self.base, extra_http_headers={"Authorization": f"Bearer {value}"})
            self.assertEqual((script.get("/api/stats").status, script.get("/api/status").status), (200, 403))
            page.get_by_role("button", name="Terminé").click()
            page.get_by_role("button", name="Révoquer").click()
            page.get_by_role("button", name="Créer un jeton").wait_for()
            self.assertEqual(page.get_by_label("Votre jeton").count(), 0)
            self.assertEqual(script.get("/api/stats").status, 401)
            script.dispose()
        for width in (390, 1440):
            self.visit(width, token)
