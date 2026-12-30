"""Correctifs de la 0.18.0 : prix payé jamais inventé, panier magasin, pile à lire sans réseau, dates de lecture, recherche.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_correctifs -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class FixesBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    def visit(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def api(self, context, method, path, data=None):
        response = context.request.fetch(path, method=method, data=data, headers=H)
        self.assertTrue(response.ok, f"{method} {path} : {response.status} {response.text()}")
        return response.json()

    def series(self, context, title, owned="1-3", released=5):
        self.api(context, "POST", "/api/local/series/create", {"title": title, "publisher": "Éditeur fictif", "released": released, "total": released,
                                                               "owned": owned, "status": "terminee"})
        return sorted((v for v in self.api(context, "GET", "/api/data")["volumes"] if v["series"] == title), key=lambda v: v["number"])

    def isbn(self, context, volume, value):
        self.api(context, "PUT", f"/api/catalog/volume/{volume['id']}", {"field": "isbn", "value": value})

    def cart(self, page, *isbns):
        page.goto("about:blank")
        self.visit(page, "magasin")
        field = page.get_by_label("ISBN ou titre")
        for n, value in enumerate(isbns, 1):
            field.fill(value)
            field.press("Enter")
            page.get_by_role("button", name="Ajouter au panier").click()
            page.locator(".cart-line").nth(n - 1).wait_for()

    def lines(self, context, volume):
        return [line["amount"] for line in self.api(context, "GET", "/api/ledger")["lines"] if line.get("volume_id") == volume["id"]]

    def test_cart_without_a_price_books_nothing_and_a_failure_buys_nothing_twice(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volumes = self.series(context, "Panier Fragile", owned="1")
            first, second = volumes[1], volumes[2]
            self.isbn(context, first, "9780306406157")
            self.isbn(context, second, "9781861972712")
            self.cart(page, "9780306406157", "9781861972712")
            bought = []
            page.on("request", lambda r: bought.append(r.url) if r.url.endswith("/buy") else None)
            page.route(f"**/api/volumes/{second['id']}/buy", lambda r: r.fulfill(status=500, json={"detail": "Panne simulée"}))
            page.get_by_role("button", name="J'ai acheté ces tomes").click()
            page.get_by_text("aucune dépense comptée").wait_for()
            self.assertEqual(page.locator(".cart-line").count(), 1, "le tome acheté quitte le panier, l'autre reste")
            page.unroute(f"**/api/volumes/{second['id']}/buy")
            page.get_by_role("button", name="J'ai payé ces prix estimés").click()
            page.get_by_role("button", name="J'ai acheté ces tomes").click()
            page.locator(".cart-line").wait_for(state="detached")
            self.assertEqual(len([u for u in bought if first["id"] in u]), 1)
            self.assertEqual([a for a in self.lines(context, first) if a], [], "aucun montant inventé")
            self.assertEqual(len([a for a in self.lines(context, second) if a]), 1, "estimation reprise à la demande")
        finally:
            context.close()

    def test_reading_lists_without_network(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(10000)
        try:
            queued, other = self.series(context, "Pile Hors Ligne"), self.series(context, "Entamée Hors Ligne")
            self.api(context, "POST", f"/api/reading/queue/{queued[0]['edition_id']}", {})
            self.api(context, "POST", f"/api/volumes/{other[0]['id']}/read", {"read": True})
            page.goto("about:blank")
            self.visit(page, "")
            page.wait_for_timeout(500)  # copie IndexedDB
            page.route("**/api/**", lambda r: r.abort())
            self.visit(page, "lecture")
            page.get_by_text("Serveur injoignable : listes calculées depuis la copie du").wait_for()
            page.locator("section", has_text="Pile à lire (").locator(".lib-row-title", has_text="Pile Hors Ligne").wait_for()
            page.get_by_role("button", name="Lu : t.2, Entamée Hors Ligne").click()
            page.get_by_role("button", name="Lu : t.3, Entamée Hors Ligne").wait_for()
            page.screenshot(path=str(base.SHOTS / "lecture-hors-ligne-390.png"), full_page=True)
            page.unroute("**/api/**")
            page.evaluate("window.dispatchEvent(new Event('online'))")
            page.get_by_text("Serveur injoignable").wait_for(state="detached")
            state = {v["id"]: v["read"] for v in self.api(context, "GET", "/api/data")["volumes"]}
            self.assertTrue(state[other[1]["id"]], "lecture cochée sans réseau, envoyée au retour")
        finally:
            context.close()
        self.assertEqual([e for e in errors if "Failed to" not in e and "ERR_" not in e], [])

    def test_catch_up_with_an_unknown_date(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volumes = self.series(context, "Rattrapage Daté")
            self.api(context, "POST", f"/api/reading/queue/{volumes[0]['edition_id']}", {})
            page.goto("about:blank")
            self.visit(page, "lecture")
            page.get_by_role("button", name="Autres actions, Rattrapage Daté").click()
            page.get_by_role("menuitem", name="Lu jusqu'au…").click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_label("Dernier tome lu").select_option(label="Tome 2")
            dialog.get_by_label("Date de lecture").select_option(label="Je ne sais plus")
            dialog.get_by_role("button", name="Marquer lus").click()
            page.get_by_role("button", name="Lu : t.3, Rattrapage Daté").wait_for()
            found = {v["number"]: (bool(v["read"]), v.get("read_at")) for v in self.api(context, "GET", "/api/data")["volumes"] if v["series"] == "Rattrapage Daté"}
            self.assertEqual([found[1], found[2], found[3][0]], [(True, None), (True, None), False])
        finally:
            context.close()

    def test_search_leaves_filters_and_unknown_isbn_in_their_place(self):
        context, page, _, _ = self.open(1440, 900)
        page.set_default_timeout(8000)
        asked = []
        page.on("request", lambda r: asked.append(r.url) if "/api/catalog/search" in r.url else None)
        try:
            self.visit(page, "")
            field = page.locator("#global-search")
            field.fill("tome:3")
            page.locator("#search-results").wait_for()
            page.wait_for_timeout(600)
            self.assertEqual(asked, [], "un filtre seul ne part pas en recherche")
            self.assertEqual(page.locator("a.search-footer").count(), 0)
            field.fill("9780000000002")
            unknown = page.locator("[data-group=isbn]")
            unknown.get_by_text("Pas dans votre collection").wait_for()
            self.assertFalse(page.locator("[data-group=collection]").is_visible())
            field.fill("9782505088288")
            link = page.locator("#search-results [role=option]").first
            link.wait_for()
            page.wait_for_function("() => document.querySelector('#search-results [role=option]')?.getAttribute('href').includes('/tome/')")
        finally:
            context.close()
