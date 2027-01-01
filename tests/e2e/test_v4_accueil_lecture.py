"""Accueil simple et widgets à la demande ; rubrique Lecture, idée au hasard, rattrapage de lecture. Navigateur réel.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_accueil_lecture -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
SIMPLE = ["mana", "ajouts", "lectures", "parutions"]


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class HomeAndReadingTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def shown(self, page):
        return page.locator("#view [data-widget]").evaluate_all("(all) => all.map((w) => w.dataset.widget)")

    def visit(self, width, scenario):
        with self.subTest(width=width):
            context, page, external, errors = self.open(width, 900)
            page.set_default_timeout(8000)
            try:
                scenario(context, page)
                self.assert_clean_view(page, f"{scenario.__name__} {width}")
            finally:
                context.close()
            self.assertEqual((external, errors), ([], []))

    def test_home_is_simple_and_widgets_are_added_on_demand(self):
        def steps(context, page):
            # Une ancienne disposition, où tout était affiché, ne revient pas.
            self.assertTrue(context.request.put("/api/preferences", headers=H, data={"home": {"widgets": {"order": ["budget"], "hidden": []}}, "autre": 1}).ok)
            page.goto("/#/")
            page.reload()
            self.settle(page)
            self.assertEqual(self.shown(page), SIMPLE)
            self.assertEqual(page.locator(".home-kpis").count(), 0)
            page.get_by_role("button", name="Ajouter un widget").click()
            dialog = page.get_by_role("dialog", name="Widgets de l'accueil")
            dialog.get_by_role("button", name="Ajouter « Que lire ? »").click()
            dialog.get_by_role("button", name="Ajouter « Chiffres clés »").click()
            dialog.get_by_role("button", name="Monter « Chiffres clés »").click()
            self.assertEqual(page.evaluate("document.activeElement.dataset.tool"), "up")  # le clavier reste sur la ligne
            dialog.get_by_role("button", name="Retirer « Dernières sorties »").click()
            with page.expect_response(lambda r: r.url.endswith("/api/preferences") and r.request.method == "PUT"):
                dialog.get_by_role("button", name="Terminé").click()
            expected = ["mana", "ajouts", "lectures", "chiffres", "idee"]
            self.assertEqual(self.shown(page), expected)
            page.reload()
            self.settle(page)
            self.assertEqual(self.shown(page), expected)
            self.assertEqual(context.request.get("/api/preferences").json()["autre"], 1)
            page.get_by_role("button", name="Ajouter un widget").click()
            dialog.get_by_role("button", name="Revenir à l'accueil simple").click()
            dialog.get_by_role("button", name="Terminé").click()
            self.assertEqual(self.shown(page), SIMPLE)
            page.wait_for_timeout(600)
        for width in (390, 1440):
            self.visit(width, steps)

    def test_character_opens_the_home_page(self):
        """Nom du personnage et nom de la collection, niveau depuis les lectures, mana depuis le budget ; une panne reste dans son cadre."""
        def steps(context, page):
            api = context.request
            self.assertTrue(api.put("/api/personnage", headers=H, data={"name": "Kaede"}).ok)
            page.goto("/#/")
            page.reload()
            widget = page.locator("[data-widget=mana]")
            widget.get_by_role("link", name="Kaede").wait_for()
            self.assertIn("Collection : Ma collection", widget.inner_text().replace("\u00a0", " "))
            self.assertTrue(widget.locator(".home-char-title").inner_text().strip())
            known = next(c for c in api.get("/api/personnages").json() if c["character"] == "Kaede")
            self.assertEqual(widget.locator("[data-metric=home-xp]").inner_text(), f"{known['read']} XP")
            self.assertEqual(widget.get_by_role("meter").count(), 2)  # niveau et budget
            self.assertEqual(widget.get_by_role("group", name="Changer de personnage").count(), 0)  # une seule collection
            self.assertLess(widget.bounding_box()["y"], page.locator("[data-widget=ajouts]").bounding_box()["y"])
            page.screenshot(path=str(base.SHOTS / f"accueil-personnage-{page.viewport_size['width']}.png"))
            # Sans nom ni budget : le nom de la collection, et ce qui a été dépensé, sans jauge.
            self.assertTrue(api.put("/api/personnage", headers=H, data={"name": None}).ok)
            budget = api.get("/api/data").json()["settings"]["monthly_budget"]
            self.assertTrue(api.put("/api/settings", headers=H, data={"monthly_budget": 0}).ok)
            try:
                page.reload()
                widget.get_by_role("link", name="Lui donner un nom").wait_for()
                widget.get_by_role("link", name="Ma collection").wait_for()
                widget.get_by_role("link", name="Fixer un budget").wait_for()
                self.assertEqual(widget.get_by_role("meter").count(), 1)
            finally:
                self.assertTrue(api.put("/api/settings", headers=H, data={"monthly_budget": budget}).ok)
            widget.get_by_role("link", name="Voir sa fiche").click()
            page.wait_for_url("**/#/personnage")
        for width in (390, 1440):
            self.visit(width, steps)

    def test_a_failing_character_leaves_the_home_page_alone(self):
        context, page, _, _ = self.open(390, 844)
        try:
            page.add_init_script("""const real = window.fetch; window.fetch = (url, ...rest) => (String(url).endsWith('/api/personnages') && !window.gueri
                ? Promise.resolve(Response.json({ detail: 'Panne fictive' }, { status: 500 })) : real(url, ...rest));""")
            page.reload()
            widget = page.locator("[data-widget=mana]")
            widget.get_by_text("Panne fictive").wait_for()
            page.locator("[data-widget=ajouts] .shelf-item").first.wait_for()
            page.evaluate("window.gueri = true")
            widget.get_by_role("button", name="Réessayer").click()
            widget.locator("[data-metric=home-level]").wait_for()
        finally:
            context.close()

    def test_every_widget_can_be_shown(self):
        def steps(context, page):
            page.get_by_role("button", name="Ajouter un widget").click()
            dialog = page.get_by_role("dialog", name="Widgets de l'accueil")
            add = dialog.get_by_role("button", name="Ajouter «")
            while add.count():
                add.first.click()
            dialog.get_by_role("button", name="Terminé").click()
            self.settle(page)
            self.assertEqual(len(self.shown(page)), 17)
            self.assertEqual(page.locator("#view .error-state").count(), 0)
            page.wait_for_timeout(600)
            self.assertTrue(context.request.put("/api/preferences", headers=H, data={}).ok)
        for width in (390, 1440):
            self.visit(width, steps)

    def test_reading_section_suggests_an_unread_series(self):
        def steps(context, page):
            api = context.request
            for title in (f"Hasard {n} {page.viewport_size['width']}" for n in ("Un", "Deux", "Trois")):  # noms distincts à chaque passage
                api.post("/api/local/series/create", headers=H, data={"title": title, "publisher": "Éditions Fictives", "released": 3, "total": 3, "owned": "1-3", "status": "terminee"})
            page.goto("/#/lecture")
            page.reload()
            self.settle(page)
            unread = {e["series"] for e in api.get("/api/reading").json()["not_started"]}
            started = {e["series"] for e in api.get("/api/reading").json()["in_progress"]}
            idea = page.locator("[data-testid=idee-lecture]")
            seen = set()
            for _ in range(len(unread)):
                seen.add(idea.locator(".idea-title").inner_text())
                idea.get_by_role("button", name="Une autre idée").click()
            self.assertGreaterEqual(len(seen), 3)
            self.assertFalse(seen & started)
            self.assertTrue(seen <= unread, seen - unread)
            title = idea.locator(".idea-title").inner_text()
            idea.get_by_role("button", name="À lire ensuite").click()
            page.locator(".toast", has_text="ajouté à la pile").first.wait_for()
            page.get_by_role("heading", name="Pile à lire").wait_for()
            queue = api.get("/api/reading").json()["queue"]
            self.assertIn(title, [e["series"] for e in queue])
            self.assertNotEqual(idea.locator(".idea-title").inner_text(), title)
            for e in queue:
                self.assertTrue(api.delete(f"/api/reading/queue/{e['edition_id']}", headers=H).ok)
        for width in (390, 1440):
            self.visit(width, steps)

    def test_several_volumes_are_marked_read_at_once(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            made = context.request.post("/api/local/series/create", headers=H, data={"title": "Rattrapage Test", "publisher": "Éditions Fictives", "released": 5, "total": 5, "owned": "1-5", "status": "terminee"}).json()
            page.goto("/#/lecture/a-commencer")
            page.reload()
            self.settle(page)
            row = page.locator(".lib-read-item", has_text="Rattrapage Test")
            self.assertLess(row.bounding_box()["height"], 160)
            row.get_by_role("button", name="Autres actions").click()
            page.get_by_role("menuitem", name="Lu jusqu'au…").click()
            page.get_by_role("dialog").get_by_label("Dernier tome lu").select_option(label="Tome 4")
            page.get_by_role("dialog").get_by_role("button", name="Marquer lus").click()
            page.locator(".toast", has_text="lectures enregistrées").first.wait_for()
            volumes = [v for v in context.request.get("/api/data").json()["volumes"] if v["edition_id"] == made["edition_id"]]
            self.assertEqual(sorted(v["number"] for v in volumes if v["read"]), [1, 2, 3, 4])
            page.goto("/#/lecture/historique")
            self.settle(page)
            page.locator(".list-row", has_text="Rattrapage Test").get_by_text("t. 1-4").wait_for()
            page.goto("/#/")
            self.settle(page)
            page.locator("[data-widget=lectures] .shelf-title", has_text="Rattrapage Test").wait_for()
            self.assert_no_overflow(page, "accueil")

            def state():
                mine = [v for v in context.request.get("/api/data").json()["volumes"] if v["edition_id"] == made["edition_id"]]
                self.assertEqual({v["state"] for v in mine}, {"possede"})  # retirer une lecture ne retire jamais le tome
                return sorted(v["number"] for v in mine if v["read"])

            def reaches(expected):  # affiché d'abord, envoyé ensuite
                for _ in range(20):
                    if state() == expected:
                        return
                    page.wait_for_timeout(100)
                self.assertEqual(state(), expected)

            # Retirer une lecture : le dernier tome lu est proposé d'abord, depuis la liste…
            page.goto("/#/lecture")
            self.settle(page)
            row = page.locator(".lib-read-item", has_text="Rattrapage Test")
            row.get_by_role("button", name="Autres actions").click()
            page.get_by_role("menuitem", name="Retirer une lecture…").click()
            page.get_by_role("dialog").get_by_role("button", name="Retirer", exact=True).click()
            row.get_by_role("button", name="Lu : t.4").wait_for()
            reaches([1, 2, 3])
            # … un tome précis, puis tous, depuis « Lus récemment ».
            page.goto("/#/lecture/historique")
            self.settle(page)
            line = page.locator(".list-row", has_text="Rattrapage Test")
            line.get_by_text("t. 1-3").wait_for()
            self.assert_no_overflow(page, "historique")
            line.get_by_role("button", name="Retirer une lecture").click()
            page.get_by_role("dialog").get_by_label("Tome à remettre").select_option(label="Tome 1")
            page.get_by_role("dialog").get_by_role("button", name="Retirer", exact=True).click()
            line.get_by_text("t. 2-3").wait_for()
            reaches([2, 3])
            line.get_by_role("button", name="Retirer une lecture").click()
            page.get_by_role("dialog").get_by_label("Tome à remettre").select_option(label="Les 2 tomes")
            page.get_by_role("dialog").get_by_role("button", name="Retirer", exact=True).click()
            line.wait_for(state="detached")
            page.get_by_role("dialog").wait_for(state="detached")
            reaches([])
            self.assertEqual((external, errors), ([], []))
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
