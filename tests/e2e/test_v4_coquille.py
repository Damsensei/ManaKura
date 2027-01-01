"""Coquille Sakura, navigateur réel : cibles tactiles, onglet ouvert visible, thème système, sélecteur de collection.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_coquille -v
"""
import unittest

from tests.e2e import test_e2e as base

COLLECTIONS = [
    {"id": "maison", "name": "Maison", "role": "proprietaire", "owner": "admin", "archived_at": None, "active": True, "volumes": 31},
    {"id": "bureau", "name": "Bureau", "role": "lecteur", "owner": "lea", "archived_at": None, "active": False, "volumes": 3},
    {"id": "grenier", "name": "Grenier", "role": "proprietaire", "owner": "admin", "archived_at": "2026-12-01", "active": False, "volumes": 0},
]


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ShellBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    def go(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def mock_collections(self, page, items):
        """Liste simulée : la coquille est testée ici, les droits et le stockage le sont côté serveur."""
        state = {"active": items[0]["id"], "opened": []}

        def status(route):
            asked = route.request.headers.get("x-manakura-collection")
            body = route.fetch(headers={k: v for k, v in route.request.headers.items() if k != "x-manakura-collection"}).json()
            chosen = next(c for c in items if c["id"] == (asked if asked in {i["id"] for i in items} else state["active"]))
            route.fulfill(json={**body, "collection": {"id": chosen["id"], "name": chosen["name"], "role": chosen["role"], "archived": False}})

        def activate(route):
            state["active"] = route.request.url.split("/")[-2]
            state["opened"].append(state["active"])
            route.fulfill(json={})

        # Collections inventées : le vrai serveur ne les connaît pas, leur nom est retiré des requêtes.
        page.route("**/api/**", lambda r: r.continue_(headers={k: v for k, v in r.request.headers.items() if k != "x-manakura-collection"}))
        page.route("**/api/collections", lambda r: r.fulfill(json=[{**c, "active": c["id"] == state["active"]} for c in items]))
        page.route("**/api/collections/*/activer", activate)
        page.route("**/api/status", status)
        page.reload()
        self.settle(page)
        return state

    def test_hidden_story_page(self):
        for width, scheme in ((390, "light"), (390, "dark"), (1440, "light")):
            context, page, _, errors = self.open(width, 844)
            try:
                page.emulate_media(color_scheme=scheme)
                page.goto("/#/parametres/aide")
                self.settle(page)
                self.assertEqual(page.locator("a[href*=histoire]").count(), 0)  # cachée : aucun lien
                door = page.locator(".version-door")
                for _ in range(5):
                    door.click()
                page.wait_for_url("**/#/histoire")
                page.get_by_role("heading", name="L'histoire").wait_for()
                self.assertEqual(page.locator(".story-chapter").count(), 4)
                self.assertEqual(page.get_by_text("À suivre").count(), 0)
                words = page.get_by_role("group", name="Les cinq mots du nom")
                self.assertEqual(page.locator(".story-all li").count(), 5)  # au départ : les cinq ensemble
                words.get_by_role("button", name="Agura").focus()
                page.keyboard.press("Enter")
                page.locator(".story-word").get_by_text("S'asseoir en tailleur").wait_for()
                self.assertEqual(words.locator("[aria-pressed=true]").all_inner_texts(), ["Agura"])
                page.screenshot(path=str(base.SHOTS / f"histoire-mot-{width}-{scheme}.png"), full_page=True)
                words.get_by_role("button", name="Agura").click()
                self.assertEqual(page.locator(".story-all li").count(), 5)
                self.settle(page)
                logo = page.locator(".story-logo").evaluate("""async (e) => { const i = new Image();
                    i.src = getComputedStyle(e).backgroundImage.slice(5, -2); await i.decode(); return [i.src.split("/").at(-1), e.clientHeight > 50]; }""")
                self.assertEqual(logo, ["brand-full-dark.webp" if scheme == "dark" else "brand-full.webp", True])
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)
                page.screenshot(path=str(base.SHOTS / f"histoire-{width}-{scheme}.png"), full_page=True)
                self.assertEqual(errors, [])
            finally:
                context.close()

    def test_open_tab_stands_out_and_filters_fit_one_row(self):
        context, page, _, errors = self.open(390, 844)
        try:
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                page.goto("/#/collection")
                self.settle(page)
                ground = lambda selector: page.locator(selector).first.evaluate("(e) => getComputedStyle(e).backgroundColor")
                self.assertNotEqual(ground(".tabs [aria-current=page]"), ground(".tabs a:not([aria-current])"))
                self.assertEqual(ground(".tabs [aria-current=page]"), ground(".nav-add"))  # couleur pleine de la marque
            # Il reste des onglets à droite : bord estompé, qui passe à gauche au bout.
            page.locator(".tabs.has-after:not(.has-before)").wait_for()
            page.locator(".tabs").evaluate("(e) => { e.scrollLeft = e.scrollWidth; }")
            page.locator(".tabs.has-before:not(.has-after)").wait_for()
            # Filtres, puces et Affichage : une seule rangée ; la puce enfoncée ne se répète pas dessous.
            bar = page.locator(".lib-bar")
            self.assertLess(bar.bounding_box()["height"], 56)
            bar.get_by_role("button", name="Incomplètes").click()
            self.assertTrue(page.locator(".lib-active").is_hidden())
            bar.get_by_role("button", name="Filtres").click()
            sheet = page.get_by_role("dialog", name="Filtres")
            sheet.get_by_text("Aide de la recherche").click()
            sheet.locator(".lib-help-row").first.click()
            self.assertNotEqual(page.locator("#search-input, .global-search input").first.input_value(), "")
            for route, name in (("achats", "Trier"), ("achats/envies", "Trier les envies")):
                page.goto(f"/#/{route}")
                self.settle(page)
                self.assertLess(page.locator(".filter-row").first.bounding_box()["height"], 56, route)
                page.get_by_role("button", name=name).click()
                self.assertEqual(page.locator(".menu [aria-current=true]").inner_text().strip(), "Priorité")
                page.keyboard.press("Escape")
            page.goto("/#/achats")
            self.settle(page)
            page.get_by_role("button", name="Autres actions").first.click()
            for item in ("Article libre", "Sélectionner", "Exporter (Excel)", "Envoyer par e-mail"):
                page.get_by_role("menuitem", name=item).wait_for()
            page.get_by_role("menuitem", name="Sélectionner").click()
            page.get_by_role("button", name="Terminer la sélection").wait_for()
            self.assertGreater(page.locator(".picker").bounding_box()["width"], 100)  # la rangée tient aussi pendant la sélection
            self.assertLess(page.locator(".achats-toolbar").bounding_box()["height"], 56)
            page.get_by_role("button", name="Terminer la sélection").click()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_text_links_are_real_touch_targets_on_a_phone(self):
        context, page, _, errors = self.open(390, 844)
        small = """() => [...document.querySelectorAll('#view a, #view button')].filter(e => e.getClientRects().length
            && getComputedStyle(e).display !== 'inline' && !e.matches('.lib-thumb') && e.getBoundingClientRect().height < 43.5)
            .map(e => e.className + ' ' + e.textContent.slice(0, 30))"""
        for route in ("", "lecture", "achats", "achats/envies", "stats", "stats/auteurs", "stats/temps"):
            with self.subTest(route=route):
                self.go(page, route)
                self.assertEqual(page.evaluate(small), [])
        self.assertEqual(errors, [])
        context.close()

    def test_open_tab_is_scrolled_into_view(self):
        context, page, _, _ = self.open(390, 844)
        self.go(page, "stats/progression")
        page.wait_for_timeout(200)
        box = page.locator(".tabs [aria-current=page]").bounding_box()
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + box["width"], 390)
        context.close()

    def test_unknown_page_has_a_title(self):
        context, page, _, _ = self.open(390, 844)
        page.goto("/#/nulle-part")
        page.locator("#view h1", has_text="Page introuvable").wait_for()  # l'ancien écran reste affiché un instant
        context.close()

    def test_login_follows_the_system_theme_with_brand_colors(self):
        for scheme, color in (("light", "rgb(143, 42, 144)"), ("dark", "rgb(240, 166, 238)")):
            with self.subTest(scheme=scheme):
                context = self.browser.new_context(base_url=self.base, color_scheme=scheme)
                page = context.new_page()
                page.goto("/login")
                self.assertEqual(page.locator("button[type=submit]").evaluate("e => getComputedStyle(e).backgroundColor"), color)
                context.close()

    def test_selector_is_hidden_with_a_single_collection(self):
        context, page, _, _ = self.open(390, 844)
        self.mock_collections(page, COLLECTIONS[:1])
        self.assertEqual(page.locator(".collection-row:visible").count(), 0)
        context.close()

    def test_selector_opens_another_collection(self):
        for width in (390, 768, 1440):
            with self.subTest(width=width):
                context, page, _, errors = self.open(width, 900)
                state = self.mock_collections(page, COLLECTIONS)
                row = page.locator(".collection-row:visible")
                row.wait_for()
                self.assertIn("Maison", row.locator("[aria-pressed=true]").inner_text())
                self.go(page, "stats")
                self.assertEqual(row.get_by_role("button", name="Grenier").count(), 0)  # archivée : pas proposée
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                self.assertGreaterEqual(row.bounding_box()["y"], 0)  # toujours sous la main, même en bas de page
                row.get_by_role("button", name="Bureau").click()  # un seul geste
                row.locator("[aria-pressed=true]", has_text="Bureau").wait_for()
                self.assertEqual(state["opened"], ["bureau"])
                self.assertTrue(page.url.endswith("/#/stats"))  # même page, sans rechargement
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                self.assertEqual(errors, [])
                context.close()

    def test_target_names_the_collection_and_its_read_only_state(self):
        context, page, _, _ = self.open(390, 844)
        self.mock_collections(page, COLLECTIONS)
        page.locator(".collection-row:visible").wait_for()
        text = page.evaluate("""async () => { const { CollectionTarget } = await import('/assets/v4/core/ui.js');
            const { collections } = await import('/assets/v4/core/collections.js');
            return [CollectionTarget({ label: 'Ajout dans' }), CollectionTarget({ collection: collections()[1] })].map(e => e.textContent); }""")
        self.assertEqual(text, ["Ajout dans\u00a0: Maison", "Collection\u00a0: BureauLecture seule"])
        context.close()

    def test_french_spaces_are_display_only(self):
        """Espaces insécables posées à l'affichage (core/ui.js) : jamais dans un champ, une option, une adresse ou un texte à recopier."""
        context, page, _, _ = self.open(390, 844)
        text = "Est-ce « Lame » ? Oui : tome 2 !"
        kept = page.evaluate("""async (text) => { const { h, input, select, textarea } = await import('/assets/v4/core/ui.js');
            const list = select({ value: text }, [[text, text]]), area = textarea({ text }), bare = h('option', {}, text);
            return [input({ value: text }).value, input({ placeholder: text }).placeholder, list.value, list.options[0].text, area.value, bare.value,
                    h('textarea', {}, text).value, h('code', { text }).textContent, h('a', { href: '#/x?q=' + text }).getAttribute('href').slice(6), h('p', { title: text }).title]; }""", text)
        self.assertEqual(kept, [text] * len(kept))
        shown = page.evaluate("async (text) => { const { h } = await import('/assets/v4/core/ui.js'); return [h('p', { text }).textContent, h('p', {}, text).textContent]; }", text)
        self.assertEqual(shown, ["Est-ce «\u00a0Lame\u00a0»\u00a0? Oui\u00a0: tome 2\u00a0!"] * 2)
        # Saisie réelle : ce qui est tapé reste tel quel.
        page.goto("/#/magasin")
        field = page.get_by_label("ISBN ou titre")
        field.fill(text)
        page.get_by_role("button", name="Chercher").click()
        self.assertEqual(field.input_value(), text)
        context.close()

    def test_store_search_is_visible_on_first_visit(self):
        """Mode magasin, aide encore ouverte : « Chercher » et « Scanner » au-dessus de la barre de navigation, sans défiler."""
        for width, height in ((390, 844), (360, 640)):
            with self.subTest(width=width):
                context, page, _, _ = self.open(width, height)
                page.goto("/#/magasin")
                page.get_by_text("Comment ça marche").wait_for()
                self.assertEqual(page.locator("#view details[open]").count(), 1)
                limit = page.locator(".app-nav").bounding_box()["y"]
                for name in ("Chercher", "Scanner"):
                    box = page.locator(".search-prompt").get_by_role("button", name=name).bounding_box()
                    self.assertLessEqual(box["y"] + box["height"], limit)
                    self.assertLessEqual(box["x"] + box["width"], width)
                self.assertEqual(page.evaluate("[...document.querySelectorAll('.search-prompt .btn')].filter(b => b.scrollWidth > b.clientWidth).length"), 0)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                context.close()
