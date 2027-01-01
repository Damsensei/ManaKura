"""Paramètres : rubriques groupées sous quatre intertitres, téléphone et ordinateur, clair et sombre, navigateur réel.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_parametres -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
GROUPS = [
    ("Général", [("Profil et collections", "profil"), ("Apparence", "apparence"), ("Notifications", "notifications")]),
    ("Mes données", [("Importer / Exporter", "transfert"), ("Sauvegardes", "sauvegardes"), ("Synchronisation", "synchro")]),
    ("Sources et prix", [("Connecteurs", "connecteurs"), ("Prix et boutiques", "prix")]),
    ("Application", [("Lexique", "lexique"), ("Aide et diagnostic", "aide"), ("Mises à jour", "mises-a-jour"), ("Avancé", "avance"), ("Crédits", "credits")]),
]


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class SettingsGroupsBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def visit(self, page, route="parametres"):
        page.goto(f"/#/{route}")
        self.settle(page)

    def read(self, page):
        """Ce qu'annonce un lecteur d'écran : [(titre, liste nommée par ce titre, [(rubrique, adresse)])]."""
        menu, found = page.locator(".settings-nav"), []
        for title in menu.get_by_role("heading", level=2).all_inner_texts():
            links = menu.get_by_role("list", name=title, exact=True).get_by_role("link")
            found.append((title, [(link.inner_text().split("\n")[0].replace("\u00a0", " "), link.get_attribute("href").rsplit("/", 1)[1]) for link in links.all()]))
        self.assertEqual(menu.get_by_role("link").count(), sum(len(links) for _, links in found), "rubrique hors d'un groupe")
        return found

    def test_same_groups_on_phone_and_desktop(self):
        for width, height in ((390, 844), (768, 1024), (1440, 900), (1920, 1080)):
            context, page, external, errors = self.open(width, height)
            try:
                for scheme in ("light", "dark"):
                    with self.subTest(width=width, scheme=scheme):
                        page.emulate_media(color_scheme=scheme)
                        self.visit(page)
                        self.assertEqual(self.read(page), GROUPS)
                        self.assertEqual(page.locator(".settings-content").count(), 0)
                        self.assert_no_overflow(page, f"parametres {width} {scheme}")
                        page.screenshot(path=str(base.SHOTS / f"parametres-groupes-{width}-{scheme}.png"), full_page=True)
                self.assertEqual((external, errors), ([], []))
            finally:
                context.close()

    def test_gear_opens_a_page_of_its_own_on_desktop(self):
        """Ordinateur : la roue ouvre une page à part ; la barre latérale ne montre jamais les rubriques."""
        context, page, _, errors = self.open(1440, 900)
        try:
            self.visit(page, "")
            side = page.locator(".app-nav")
            before = side.inner_text()
            page.locator("#settings-link").click()
            page.locator(".settings-nav").wait_for()
            self.assertEqual(page.locator("#settings-link").get_attribute("aria-current"), "page")
            page.locator(".settings-nav").get_by_role("link", name="Apparence").click()
            page.get_by_role("heading", level=1, name="Apparence").wait_for()
            for label in ("Paramètres", "Apparence", "Notifications", "Sauvegardes"):
                self.assertEqual(side.get_by_text(label, exact=True).count(), 0, label)
            page.locator(".back-link", has_text="Paramètres").click()
            page.locator(".settings-nav").wait_for()
            page.locator(".nav-tree-link", has_text="Accueil").click()
            page.wait_for_url("**/#/")
            self.assertEqual(side.inner_text(), before)
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_every_address_still_opens_its_section(self):
        former = [("Aide et diagnostic", "rapport"), ("Mises à jour", "application"), ("Sauvegardes", "donnees")]
        for width, height in ((390, 844), (1440, 900)):
            context, page, _, errors = self.open(width, height)
            try:
                for label, route in [row for _, rows in GROUPS for row in rows if row[1] != "profil"] + former:  # Profil : test_v4_profil
                    with self.subTest(width=width, route=route):
                        self.visit(page, f"parametres/{route}")
                        page.locator(".settings-content > h2.sr-only").get_by_text(label, exact=True).wait_for(state="attached")
                        self.assertEqual(page.locator("h1").inner_text(), label)
                        self.assertEqual(page.locator(".app-nav [aria-current=page]").count(), 0)
                self.assertEqual(errors, [])
            finally:
                context.close()

    def test_source_differences_join_the_sources_group(self):
        """« Écarts entre sources » n'apparaît qu'avec un import relié : dans Sources et prix, après les connecteurs, et sur la roue."""
        context, page, _, _ = self.open(390, 844)
        try:
            page.route("**/api/sources/diff", lambda route: route.fulfill(json={"to_decide": 3, "sources": [{"id": "fictive", "name": "Source fictive", "available": True, "items": []}]}))
            page.goto("about:blank")
            self.visit(page)
            page.locator(".settings-nav").get_by_role("link", name="Écarts entre sources").wait_for()
            found = self.read(page)
            self.assertEqual([title for title, _ in found], [title for title, _ in GROUPS])
            self.assertEqual(found[2][1], [GROUPS[2][1][0], ("Écarts entre sources", "ecarts"), GROUPS[2][1][1]])
            self.assertEqual(page.locator("#settings-link .nav-badge").inner_text(), "3")
        finally:
            context.close()

    def test_contact_address(self):
        context, page, _, _ = self.open(390, 844)
        try:
            self.visit(page, "parametres/aide")
            self.assertEqual(page.get_by_role("link", name="contact@manakura.fr").get_attribute("href"), "mailto:contact@manakura.fr")
        finally:
            context.close()

    def test_glossary(self):
        """Lexique : ouvert depuis le personnage sur son thème, cherche partout sans les accents, et suit les règles du jeu."""
        rules = base.json.loads((base.ROOT / "app/static/v4/classes/07-progression.json").read_text(encoding="utf-8"))
        for width, height, scheme in ((390, 844, "light"), (1440, 900, "dark")):
            context, page, _, errors = self.open(width, height)
            try:
                with self.subTest(width=width):
                    page.emulate_media(color_scheme=scheme)
                    self.visit(page, "personnage")
                    page.get_by_test_id("pouvoirs").get_by_role("link", name="Lexique").click()
                    words = page.locator(".glossary-words")
                    page.get_by_text("Ascendance", exact=True).wait_for()
                    self.assertEqual(words.count(), 1)
                    text = words.inner_text()
                    self.assertIn(f"{rules['niveaux']['seuils'][-1]:,}".replace(",", " ") + " XP", text)
                    for term in ("€", "budget", "prix", "dépens", "achat"):  # la fiche ne parle que de mana
                        self.assertNotIn(term, text.lower())
                    self.assert_no_overflow(page, f"lexique {width}")
                    page.screenshot(path=str(base.SHOTS / f"lexique-{width}-{scheme}.png"), full_page=True)
                    page.get_by_role("searchbox", name="Chercher un mot").fill("engage")
                    self.assertEqual(page.locator(".glossary-words dt").all_inner_texts()[0], "Engagé")
                    page.get_by_role("searchbox").fill("zzz")
                    page.get_by_text("Aucun mot pour « zzz ».").wait_for()
                    page.get_by_role("searchbox").fill("")
                    page.get_by_role("button", name="Tout", exact=True).click()
                    self.assertEqual(words.count(), 7)
                    self.assertEqual(page.locator(".glossary-words .glyph:not(:has(path))").count(), 0)
                    page.screenshot(path=str(base.SHOTS / f"lexique-tout-{width}-{scheme}.png"), full_page=True)
                    self.assertEqual(errors, [])
            finally:
                context.close()

    def test_trait_meaning_and_credits(self):
        """Les genres de chaque caractéristique viennent des matrices ; les crédits citent chaque auteur et chaque source."""
        for width, height, scheme in ((390, 844, "dark"), (1440, 900, "light")):
            context, page, _, errors = self.open(width, height)
            try:
                with self.subTest(width=width):
                    page.emulate_media(color_scheme=scheme)
                    self.visit(page, "parametres/lexique?theme=caracteristiques")
                    force = page.locator("[data-trait=force]")
                    force.get_by_text("Samouraï").wait_for()
                    self.assertNotIn("Fantasy", force.inner_text())
                    self.assertIn("Fantasy", page.locator("[data-trait=magie]").inner_text())
                    page.get_by_role("link", name="voir les crédits").click()
                    page.get_by_text("Delapouite").wait_for()
                    for name in ("Lorc", "game-icons.net", "CC BY 3.0", "AniList", "Nunito", "FastAPI"):
                        self.assertTrue(page.get_by_text(name).first.is_visible(), name)
                    self.assert_no_overflow(page, f"crédits {width}")
                    page.screenshot(path=str(base.SHOTS / f"credits-{width}-{scheme}.png"), full_page=True)
                    self.assertEqual(errors, [])
            finally:
                context.close()

    def test_a_reader_sees_no_empty_group(self):
        context, page, _, _ = self.open(390, 844)
        try:
            made = context.request.post("/api/comptes", headers=H, data={"username": "lectrice", "password": base.PASSWORD, "role": "viewer", "collections": ["principale"]})
            self.assertTrue(made.ok, made.text())
            self.assertTrue(context.request.post("/api/login", headers=H, data={"username": "lectrice", "password": base.PASSWORD}).ok)
            self.assertTrue(context.request.post("/api/collections/principale/activer", headers=H, data={}).ok)
            for width, height in ((390, 844), (1440, 900)):
                with self.subTest(width=width):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto("about:blank")
                    self.visit(page)
                    self.assertEqual(self.read(page), [("Général", [("Profil et collections", "profil"), ("Apparence", "apparence")]), ("Application", [("Lexique", "lexique"), ("Crédits", "credits")])])
                    self.visit(page, "parametres/lexique")
                    page.get_by_text("Viewer", exact=True).wait_for()
                    self.assertEqual(page.get_by_text("Mana", exact=True).count() + page.get_by_text("Engagé", exact=True).count(), 0)
                    self.visit(page, "parametres/connecteurs")  # adresse saisie à la main : la vitrine à la place
                    page.locator(".vitrine-list").wait_for()
        finally:
            context.close()
