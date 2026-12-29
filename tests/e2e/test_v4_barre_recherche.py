"""Barre de recherche commune (core/page-search.js) : une seule par écran, qui s'adapte à la page affichée."""
import re
import unittest

from tests.e2e import test_e2e as base


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class SearchBarTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def _go(self, page, path):
        page.goto(f"/#/{path}")
        self.settle(page)

    def test_one_bar_adapts_to_each_page(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 844)
                try:
                    bar = page.locator("#global-search")
                    for path, name, role in (("", "Rechercher partout", "combobox"), ("collection", "Rechercher dans la collection", "searchbox"),
                                             ("collection/createurs", "Chercher un créateur", "searchbox"), ("collection/ventes", "Filtrer les exemplaires", "searchbox"),
                                             ("lecture", "Rechercher dans la lecture", "searchbox"), ("ajout", "Titre de la série", "searchbox"),
                                             ("magasin", "ISBN ou titre", "searchbox"), ("achats", "Rechercher partout", "combobox")):
                        self._go(page, path)
                        page.get_by_role(role, name=name, exact=True).wait_for()
                        self.assertEqual(page.locator("input[type=search]").count(), 1, path)
                        self.assertEqual(bar.input_value(), "", path)
                        self.assert_no_overflow(page, path)
                finally:
                    context.close()
                self.assertEqual((external, errors), ([], []))

    def test_page_search_then_everywhere(self):
        context, page, external, errors = self.open(390, 844)
        try:
            self._go(page, "collection")
            bar = page.locator("#global-search")
            bar.fill("Lame")
            page.wait_for_url("**/#/collection?q=Lame")
            self.assertTrue(page.locator("#search-results").is_hidden())
            page.get_by_role("button", name="Chercher « Lame » partout").click()
            page.locator("[data-group=collection]").get_by_role("option").first.wait_for()
            bar.press("Escape")  # ferme les suggestions, garde le filtre
            page.locator("#search-results").wait_for(state="hidden")
            self.assertEqual(bar.input_value(), "Lame")
            self.assertIn("q=Lame", page.url)
            bar.press("Escape")  # puis efface le filtre
            page.wait_for_url(re.compile(r"#/collection$"))
            # Le filtre d'une page ne suit pas ailleurs, et revient avec elle.
            bar.fill("Lame")
            page.wait_for_url("**/#/collection?q=Lame")
            self._go(page, "achats")
            self.assertEqual(bar.input_value(), "")
            bar.fill("Lame")
            page.locator("[data-group=collection]").get_by_role("option").first.wait_for()
        finally:
            context.close()
        self.assertEqual((external, errors), ([], []))

    def test_reading_and_creators(self):
        context, page, external, errors = self.open(390, 844)
        try:
            self._go(page, "lecture/a-commencer")
            rows = page.locator(".lib-read-item")
            rows.first.wait_for()
            title = rows.first.locator(".lib-row-title").inner_text()
            bar = page.locator("#global-search")
            bar.fill("zzz introuvable")
            page.get_by_text("Aucune série ne correspond.").wait_for()
            bar.fill(title)
            rows.first.wait_for()
            self.assertTrue(all(title in t for t in rows.locator(".lib-row-title").all_inner_texts()))
            follow = {"key": "local:a", "name": "Aiko Fictive", "sources": [{"source": "AniList", "ready": True}], "roles": [], "kinds": []}
            page.route(re.compile(r"/api/createurs$"), lambda r: r.fulfill(json={"follows": [follow, {**follow, "key": "local:b", "name": "Jun Modèle"}], "alerts": [], "unread": 0, "connectors": []}))
            page.route("**/api/createurs/recherche?*", lambda r: r.fulfill(json=[{"key": "local:a", "name": "Aiko Fictive", "source": "AniList", "followed": True},
                                                                                {"key": "local:c", "name": "Aiko Autre", "source": "AniList", "followed": False}]))
            self._go(page, "collection/createurs")
            page.get_by_text("Suivis (2)").wait_for()
            bar.fill("aiko")
            page.get_by_role("heading", name="Autres créateurs de vos séries").wait_for()
            self.assertEqual(page.locator("#view .creator-row:visible").count(), 2)  # la suivie, puis l'autre : aucun doublon
            bar.fill("")
            page.get_by_text("Suivis (2)").wait_for()
        finally:
            context.close()
        self.assertEqual((external, errors), ([], []))


if __name__ == "__main__":
    unittest.main()
