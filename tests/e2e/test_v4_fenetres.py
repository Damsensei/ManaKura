"""Fenêtres et bouton Retour : Retour ferme la fenêtre du dessus sans changer de page, une saisie n'est pas perdue sans
question, un lien ferme la fenêtre avant d'ouvrir la page, l'historique ne garde rien de la fenêtre.

Dans l'application Android, Retour appelle `web.goBack()` : le même parcours que `page.go_back()` ici.
Lancement : E2E=1 python -m unittest tests.e2e.test_v4_fenetres -v
"""
import unittest

from tests.e2e import test_e2e as base

OPEN = "dialog[open]"
ASK = "Abandonner la saisie ?"


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class WindowsAndBackTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    settle = base.BrowserTests.settle

    def setUp(self):
        self.context, self.page, self.external, self.errors = base.BrowserTests.open(self, 390, 844)
        self.addCleanup(self.context.close)
        self.page.set_default_timeout(8000)

    def tearDown(self):
        self.assertEqual((self.external, self.errors), ([], []))

    def visit(self, *routes):
        """Pages ouvertes l'une après l'autre : la dernière est affichée, les autres sont dans l'historique."""
        for route in routes:
            self.page.evaluate("(r) => { location.hash = `#/${r}`; }", route)
            self.at(route)
            self.settle(self.page)

    def at(self, route):
        self.page.wait_for_url(f"**/#/{route}")

    def back(self):
        """Retour sans attendre de chargement : l'adresse peut ne pas changer."""
        self.page.evaluate("() => history.back()")
        self.page.wait_for_timeout(300)

    def windows(self, count):
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator(OPEN).count(), count)

    def rename(self):
        """Fenêtre « Renommer » de Collections et comptes ; renvoie son bouton d'origine."""
        button = self.page.get_by_role("button", name="Renommer").first
        button.click()
        self.page.locator(OPEN).wait_for()
        return button

    def test_back_closes_the_window_then_leaves_the_page(self):
        self.visit("achats", "parametres/collections")
        button = self.rename()
        self.back()
        self.windows(0)
        self.at("parametres/collections")
        self.assertTrue(button.evaluate("(b) => b === document.activeElement"))
        self.back()
        self.at("achats")
        self.page.locator("#view h1", has_text="Achats").wait_for()

    def test_back_on_the_first_page_does_not_leave_the_site(self):
        self.page.goto("about:blank")
        self.page.goto("/#/parametres/collections")
        self.settle(self.page)
        self.rename()
        self.back()
        self.windows(0)
        self.at("parametres/collections")

    def test_normal_close_leaves_no_history_entry(self):
        self.visit("achats", "parametres/collections")
        for how in ("Annuler", "Fermer", "Escape", "fond"):
            with self.subTest(how=how):
                button = self.rename()
                if how == "Escape":
                    self.page.keyboard.press("Escape")
                elif how == "fond":
                    self.page.mouse.click(4, 4)
                else:
                    self.page.locator(OPEN).get_by_role("button", name=how).click()
                self.windows(0)
                self.assertTrue(button.evaluate("(b) => b === document.activeElement"))
        self.back()  # quatre fenêtres plus tard, un seul Retour suffit
        self.at("achats")

    def test_unsaved_text_is_asked_before_being_lost(self):
        self.visit("achats", "parametres/collections")
        for how in ("retour", "Escape", "Fermer"):
            with self.subTest(how=how):
                self.rename()
                field = self.page.locator(f"{OPEN} input[name=name]")
                field.fill("Presque fini")
                leave = {"retour": self.back, "Escape": lambda: self.page.keyboard.press("Escape"),
                         "Fermer": lambda: self.page.locator(OPEN).get_by_role("button", name="Fermer").click()}[how]
                leave()
                self.page.get_by_role("heading", name=ASK).wait_for()
                self.back()  # Retour sur la question : on continue la saisie
                self.windows(1)
                self.assertEqual(field.input_value(), "Presque fini")
                leave()
                self.page.get_by_role("button", name="Abandonner", exact=True).click()
                self.windows(0)
                self.at("parametres/collections")
        self.back()
        self.at("achats")

    def test_text_put_back_or_cancelled_asks_nothing(self):
        self.visit("parametres/collections")
        self.rename()
        field = self.page.locator(f"{OPEN} input[name=name]")
        before = field.input_value()
        field.fill("Autre")
        field.fill(before)
        self.back()
        self.windows(0)
        self.rename()
        field.fill("Autre")
        self.page.locator(OPEN).get_by_role("button", name="Annuler").click()  # renoncement explicite
        self.windows(0)

    def test_stacked_windows_close_one_by_one(self):
        self.visit("achats", "stats")
        self.page.evaluate("""async () => { const { Modal } = await import('/assets/v4/core/ui.js');
            Modal({ title: 'Dessous', content: 'a' }); Modal({ title: 'Dessus', content: 'b' }); }""")
        self.windows(2)
        self.back()
        self.windows(1)
        self.page.get_by_role("heading", name="Dessous").wait_for()
        self.back()
        self.windows(0)
        self.at("stats")
        self.back()
        self.at("achats")

    def test_link_closes_the_window_then_opens_the_page(self):
        self.visit("achats", "stats")
        show = """async () => { const { Modal, h, input } = await import('/assets/v4/core/ui.js');
            Modal({ title: 'Avec lien', content: [input({ name: 'mot' }), h('a', { href: '#/collection', text: 'Vers la collection' })] }); }"""
        self.page.evaluate(show)
        self.page.get_by_role("link", name="Vers la collection").click()
        self.at("collection")
        self.windows(0)
        self.settle(self.page)
        self.back()
        self.at("stats")
        self.settle(self.page)
        self.page.evaluate(show)
        self.page.locator(f"{OPEN} input").fill("brouillon")
        self.page.get_by_role("link", name="Vers la collection").click()
        self.page.get_by_role("button", name="Continuer la saisie").click()
        self.windows(1)
        self.at("stats")
        self.page.get_by_role("link", name="Vers la collection").click()
        self.page.get_by_role("button", name="Abandonner", exact=True).click()
        self.at("collection")
        self.windows(0)

    def test_typed_address_closes_the_window(self):
        self.visit("achats", "stats")
        self.page.evaluate("async () => { (await import('/assets/v4/core/ui.js')).Modal({ title: 'Oubliée', content: 'a' }); }")
        self.page.evaluate("() => { location.hash = '#/collection'; }")
        self.at("collection")
        self.windows(0)
        self.settle(self.page)
        self.back()
        self.at("stats")
        self.back()
        self.at("achats")

    def test_volume_sheet_asks_then_goes_back_to_the_series(self):
        data = self.context.request.get("/api/data").json()
        volume = next(v for v in data["volumes"] if v["state"] == "possede")
        series = next(e["series_id"] for e in data["editions"] if e["id"] == volume["edition_id"])
        self.visit("collection", f"serie/{series}", f"serie/{series}/tome/{volume['id']}")
        self.page.locator(OPEN).get_by_role("button", name="Mon exemplaire").click()
        note = self.page.locator(f"{OPEN} textarea").first
        note.fill("Dédicacé")
        self.back()
        self.page.get_by_role("button", name="Continuer la saisie").click()
        self.assertEqual(note.input_value(), "Dédicacé")
        self.back()
        self.page.get_by_role("button", name="Abandonner", exact=True).click()
        self.at(f"serie/{series}")
        self.windows(0)
        self.back()
        self.at("collection")

    def test_reload_with_a_window_open_leaves_no_entry(self):
        self.visit("achats", "parametres/collections")
        self.rename()
        self.page.reload()
        self.settle(self.page)
        self.windows(0)
        self.back()
        self.at("achats")


if __name__ == "__main__":
    unittest.main()
