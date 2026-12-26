"""Fiche série façon BetaSeries (besoins D2, D3, D4, D6, C3), navigateur réel.

Serveur isolé (méthodes empruntées à test_e2e.BrowserTests, sans ses tests) : connecteurs coupés, appels
externes bloqués. Les réponses de /reference, /casting, /concordance et /api/connectors sont simulées
par page.route pour vérifier l'affichage « connecteurs actifs » ; l'état réel (connecteurs coupés) est aussi vérifié.
Lancement : E2E=1 python -m unittest tests.e2e.test_v4_fiche -v
Captures : tests/e2e/screenshots/apres/fiche/.
"""
import base64
import re
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "fiche"
H = {"X-Requested-With": "fetch"}
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
REF = {"rating": 8.4, "votes": 1234, "scale": 10, "source": "mangaupdates", "credit": "Données : MangaUpdates",
       "url": "https://www.mangaupdates.com/series/fiche-test", "status": "en_cours", "status_label": "En cours",
       "status_detail": "15 Volumes (Ongoing)", "genres": ["Action"], "demographic_hint": "seinen", "title": "Fiche Test",
       "available": True, "errors": []}
CAST = {"authors": [{"name": "Autrice Fictive", "role": "Scénario"}],
        "staff": [{"name": "Dessinateur Fictif", "native": "架空", "role": "Art", "image": "https://s4.anilist.co/file/staff/1.png", "url": "https://anilist.co/staff/1"}],
        "characters": [{"name": "Héroïne Fictive", "native": "ヒロイン", "role": "MAIN", "image": "https://s4.anilist.co/file/char/1.png", "url": "https://anilist.co/character/1"},
                       {"name": "Rival Fictif", "native": None, "role": "SUPPORTING", "image": None, "url": None}],
        "source": "anilist", "credit": "Données : AniList", "url": "https://anilist.co/manga/1", "errors": []}
SAME = {"available": True, "source": "mangacollec", "identical": True, "differences": 0,
        "fields": [{"field": "title", "label": "Titre", "entity": "series", "id": "x", "local": "Fiche Test", "remote": "Fiche Test", "same": True}]}
DIFF = {"available": True, "source": "mangacollec", "identical": False, "differences": 2, "fields": [
    {"field": "publisher", "label": "Éditeur", "entity": "edition", "id": "e", "edition": "Simple", "local": "Éditions Fictives", "remote": "Fictives Éd.", "same": False},
    {"field": "isbn", "label": "ISBN", "entity": "volume", "id": "v", "edition": "Simple", "number": 3, "local": "9782505000017", "remote": None, "same": False}]}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class FicheBrowserTests(unittest.TestCase):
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

    def make(self, context, title, isbn=None):
        made = context.request.post("/api/local/series/create", headers=H, data={
            "title": title, "publisher": "Éditions Fictives", "released": 4, "owned": "1-2"})
        self.assertTrue(made.ok, made.text())
        made = made.json()
        volumes = [v for v in context.request.get("/api/data").json()["volumes"] if v["edition_id"] == made["edition_id"]]
        made["v3"] = next(v["id"] for v in volumes if v["number"] == 3)
        if isbn:
            done = context.request.put(f"/api/catalog/volume/{made['v3']}", headers=H, data={"field": "isbn", "value": isbn})
            self.assertTrue(done.ok, done.text())
        return made

    @staticmethod
    def simulate(page, reference=REF, concordance=SAME, casting=None, anilist=False):
        page.route("**/api/series/*/reference*", lambda r: r.fulfill(json={"series_id": "x", **reference}))
        def prices(route):
            data = route.fetch().json()
            offer = {"offers": 3, "checked_at": "2026-12-26T10:00:00+01:00", "url": "https://s.example/p"}
            data["best"] = {"neuf": {**offer, "price": 7.2, "shop": "fnac", "name": "FNAC"}, "occasion": {**offer, "price": 2.5, "shop": "vinted", "name": "Vinted"}}
            route.fulfill(json=data)
        page.route("**/api/volumes/*/prices", prices)
        page.route("**/api/series/*/concordance", lambda r: r.fulfill(json={"series_id": "x", **concordance}))
        if casting:
            page.route("**/api/series/*/casting*", lambda r: r.fulfill(json={"series_id": "x", **casting}))
            page.route("https://s4.anilist.co/**", lambda r: r.fulfill(body=PNG, content_type="image/png"))
        if anilist:
            page.route("**/api/connectors", lambda r: r.fulfill(json=[{"id": "anilist", "enabled": True}]))

    def finish(self, context, external, errors, allow=()):
        context.close()
        self.assertEqual(external, [])
        self.assertEqual([e for e in errors if "favicon" not in e and not any(a in e for a in allow)], [])

    @staticmethod
    def go(page, path):
        """Ouvre une route après une création par l'API : rechargement pour relire /api/data."""
        page.goto(path)
        page.reload()

    # ------------------------------------------------------------------ en-tête (note simulée)
    def test_header_reference_widths_and_themes(self):
        for width in (390, 768, 1440):
            for scheme in ("light", "dark"):
                with self.subTest(width=width, scheme=scheme):
                    context, page, external, errors = self.open(width, 900)
                    page.emulate_media(color_scheme=scheme)
                    page.set_default_timeout(8000)
                    try:
                        sid = self.make(context, f"Fiche Test {width} {scheme}")["series_id"]
                        self.simulate(page)
                        self.go(page, f"/#/serie/{sid}")
                        self.settle(page)
                        self.assertGreater(page.locator(".vol-grid .vol").count(), 0, "grille des tomes affichée")
                        score = page.locator(".serie-ref .ref-score")
                        score.wait_for()
                        self.assertIn("8,4", score.inner_text())
                        credit = page.get_by_role("link", name="Données : MangaUpdates")
                        self.assertEqual(credit.get_attribute("href"), REF["url"])
                        self.assertIn("1 234 votes".replace(" ", " "), page.locator(".ref-meta").inner_text().replace(" ", " ").replace("\xa0", " "))
                        page.get_by_text("VO : En cours").wait_for()
                        page.locator(".demo-badge").wait_for()
                        page.locator(".concord-slot").get_by_text("Identique à MangaCollec").wait_for()
                        # « Où l'acheter » : prix les plus bas seulement ; les boutiques sont dans la comparaison.
                        buy = page.locator(".serie-buy")
                        self.assertIn("FNAC", buy.locator(".best-price[data-condition=neuf]").inner_text())
                        self.assertIn("à partir de", buy.locator(".best-price[data-condition=occasion]").inner_text())
                        self.assertEqual(buy.locator("a").count(), 2)
                        buy.screenshot(path=str(SHOTS / f"acheter-{width}-{scheme}.png"))
                        buy.get_by_role("button", name="Comparer les prix").click()
                        compare = page.get_by_role("dialog", name=re.compile("Comparer les prix"))
                        compare.locator(".value-shop[data-shop=bdfugue]").wait_for()
                        page.keyboard.press("Escape")
                        compare.wait_for(state="detached")
                        tabs = page.get_by_role("navigation", name="Rubriques de la série")
                        for name in ("Tomes", "Casting", "Univers", "Infos"):
                            tabs.get_by_role("link", name=name).wait_for()
                        self.assert_clean_view(page, f"fiche-{width}-{scheme}")
                        page.screenshot(path=str(SHOTS / f"fiche-{width}-{scheme}.png"), full_page=True)
                    finally:
                        self.finish(context, external, errors)

    # ------------------------------------------------------------------ casting
    def test_casting_tab_with_anilist_and_disabled(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            sid = self.make(context, "Casting Test")["series_id"]
            # Connecteurs coupés (état réel) : auteurs locaux + invitation à activer AniList.
            self.go(page, f"/#/serie/{sid}/casting")
            self.settle(page)
            page.get_by_text("Activez AniList dans Paramètres › Services connectés pour voir les personnages").wait_for()
            self.assert_clean_view(page, "casting-coupe")
            page.screenshot(path=str(SHOTS / "casting-390-coupe.png"), full_page=True)
            # AniList simulé : équipe et personnages avec image.
            self.simulate(page, casting=CAST, anilist=True)
            page.reload()
            self.settle(page)
            page.get_by_role("heading", name="Personnages").wait_for()
            page.get_by_text("Héroïne Fictive").wait_for()
            self.assertIn("Principal", page.locator(".person", has_text="Héroïne Fictive").inner_text())
            self.assertEqual(page.locator(".person", has_text="Héroïne Fictive").locator("img").get_attribute("src"), CAST["characters"][0]["image"])
            self.assertEqual(page.locator(".person", has_text="Rival Fictif").locator(".person-initials").inner_text(), "RF")
            page.get_by_text("Autrice Fictive").wait_for()
            page.get_by_text("Données : AniList").wait_for()
            self.assert_clean_view(page, "casting")
            page.screenshot(path=str(SHOTS / "casting-390.png"), full_page=True)
        finally:
            self.finish(context, external, errors)

    # ------------------------------------------------------------------ concordance, sources, univers
    def test_concordance_differences_and_disabled_state(self):
        context, page, external, errors = self.open(1440, 900)
        page.set_default_timeout(8000)
        try:
            sid = self.make(context, "Concordance Test")["series_id"]
            self.simulate(page, concordance=DIFF)
            self.go(page, f"/#/serie/{sid}/infos")
            self.settle(page)
            page.locator(".concord-slot").get_by_text("2 écarts avec MangaCollec").wait_for()
            table = page.locator(".concord-table")
            table.wait_for()
            self.assertIn("Fictives Éd.", table.inner_text())
            self.assertIn("Éditions Fictives", table.inner_text())
            self.assertIn("tome 3", table.inner_text())
            sites = page.locator(".other-sites .site-row")
            sites.first.wait_for()
            names = page.locator(".other-sites .site-main > a").all_inner_texts()
            for name in ("MangaUpdates", "AniList", "Manga-Sanctuary", "Bédéthèque", "Manga-News"):
                self.assertTrue(any(name in n for n in names), (name, names))
            self.assertIn("Lien seulement", page.locator('.site-row[data-site="manga-sanctuary"]').inner_text())
            self.assert_clean_view(page, "infos-ecarts")
            page.screenshot(path=str(SHOTS / "infos-ecarts-1440.png"), full_page=True)
            # État réel, connecteurs coupés : pas de note, pas de badge de concordance, raison affichée.
            page.unroute("**/api/series/*/reference*")
            page.unroute("**/api/series/*/concordance")
            page.reload()
            self.settle(page)
            page.locator(".ref-none").get_by_role("link", name="activer MangaUpdates ou AniList").wait_for()
            page.locator(".concord").get_by_text("Connecteur MangaCollec inactif.").wait_for()  # raison renvoyée par /concordance
            self.assertEqual(page.locator(".concord-slot .tag").count(), 0)
            self.assert_clean_view(page, "infos-coupe")
            page.screenshot(path=str(SHOTS / "infos-1440-coupe.png"), full_page=True)
            self.go(page, f"/#/serie/{sid}/univers")
            self.settle(page)
            page.locator(".serie-universe").get_by_text("Aucune série liée").wait_for()
        finally:
            self.finish(context, external, errors)

    def test_demographic_correction(self):
        context, page, external, errors = self.open(768, 900)
        page.set_default_timeout(8000)
        try:
            sid = self.make(context, "Demographie Test")["series_id"]
            self.go(page, f"/#/serie/{sid}")
            self.settle(page)
            page.locator(".demo-badge").click()
            page.get_by_role("menuitem", name="Seinen").click()
            page.get_by_text("Démographie : Seinen.").wait_for()
            self.assertEqual(page.locator(".demo-badge").get_attribute("data-demo"), "seinen")
            sheet = context.request.get(f"/api/series/{sid}/sheet").json()["series"]
            self.assertEqual(sheet["demographic"], "seinen")
            page.locator(".demo-badge").click()
            page.get_by_role("menuitem", name="Détection automatique").click()
            page.get_by_text("retour à la détection automatique").wait_for()
            self.assertNotEqual(context.request.get(f"/api/series/{sid}/sheet").json()["series"]["demographic_source"], "correction")
        finally:
            self.finish(context, external, errors)


if __name__ == "__main__":
    unittest.main()
