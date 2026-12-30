"""Paramètres : rubriques groupées sous quatre intertitres, téléphone et ordinateur, clair et sombre, navigateur réel.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_parametres -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
GROUPS = [
    ("Général", [("Apparence", "apparence"), ("Notifications", "notifications"), ("Collections et comptes", "collections"), ("Mises à jour", "mises-a-jour")]),
    ("Mes données", [("Importer / Exporter", "transfert"), ("Sauvegardes", "sauvegardes"), ("Synchronisation", "synchro")]),
    ("Sources et prix", [("Services connectés", "connecteurs"), ("Prix et boutiques", "prix")]),
    ("Aide", [("Aide et diagnostic", "aide"), ("Avancé", "avance")]),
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

    def menu(self, page, width):
        """Le menu en place : liste de la page au téléphone, barre latérale sur ordinateur. Un seul à la fois."""
        phone, desktop = page.locator(".settings-nav"), page.locator("#nav-sub-parametres")
        self.assertEqual((phone.is_visible(), desktop.is_visible()), (width < 1024, width >= 1280))
        return phone if width < 1024 else desktop

    def read(self, page, width):
        """Ce qu'annonce un lecteur d'écran : [(titre, liste nommée par ce titre, [(rubrique, adresse)])]."""
        menu, found = self.menu(page, width), []
        for title in menu.get_by_role("heading", level=2).all_inner_texts():
            links = menu.get_by_role("list", name=title, exact=True).get_by_role("link")
            found.append((title, [(link.inner_text().split("\n")[0].replace("\u00a0", " "), link.get_attribute("href").rsplit("/", 1)[1]) for link in links.all()]))
        self.assertEqual(menu.get_by_role("link").count(), sum(len(links) for _, links in found), "rubrique hors d'un groupe")
        return found

    def test_same_groups_on_phone_and_desktop(self):
        for width, height in ((390, 844), (1440, 900)):
            context, page, external, errors = self.open(width, height)
            try:
                for scheme in ("light", "dark"):
                    with self.subTest(width=width, scheme=scheme):
                        page.emulate_media(color_scheme=scheme)
                        self.visit(page)
                        self.assertEqual(self.read(page, width), GROUPS)
                        if width >= 1280:  # la première rubrique s'ouvre à côté du menu
                            page.locator(".settings-content").get_by_text("Automatique", exact=True).wait_for()
                        self.assert_no_overflow(page, f"parametres {width} {scheme}")
                        page.screenshot(path=str(base.SHOTS / f"parametres-groupes-{width}-{scheme}.png"), full_page=True)
                self.assertEqual((external, errors), ([], []))
            finally:
                context.close()

    def test_gear_is_the_only_way_in_on_desktop(self):
        """Ordinateur : la roue ouvre Paramètres, dont le menu n'apparaît à gauche que là."""
        context, page, _, errors = self.open(1440, 900)
        try:
            self.visit(page, "")
            self.assertEqual(page.locator(".app-nav").get_by_text("Paramètres", exact=True).locator("visible=true").count(), 0)
            page.locator("#settings-link").click()
            page.locator("#nav-sub-parametres").wait_for()
            self.assertEqual(page.evaluate("document.querySelector('.app-nav').scrollTop"), 0)
            page.locator(".nav-tree-link", has_text="Achats").click()
            page.locator("#nav-sub-parametres").wait_for(state="hidden")
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_every_address_still_opens_its_section(self):
        former = [("Aide et diagnostic", "rapport"), ("Mises à jour", "application"), ("Sauvegardes", "donnees"), ("Collections et comptes", "compte")]
        for width, height in ((390, 844), (1440, 900)):
            context, page, _, errors = self.open(width, height)
            try:
                for label, route in [row for _, rows in GROUPS for row in rows] + former:
                    with self.subTest(width=width, route=route):
                        self.visit(page, f"parametres/{route}")
                        page.locator(".settings-content > h2.sr-only").get_by_text(label, exact=True).wait_for(state="attached")
                        if width >= 1280:
                            self.assertEqual(page.locator("#nav-sub-parametres [aria-current=page]").all_inner_texts(), [label])
                self.assertEqual(errors, [])
            finally:
                context.close()

    def test_source_differences_join_the_sources_group(self):
        """« Écarts entre sources » n'apparaît qu'avec une source lisible : en tête de Sources et prix, avec son compteur."""
        context, page, _, _ = self.open(390, 844)
        try:
            page.route("**/api/sources/diff", lambda route: route.fulfill(json={"to_decide": 3, "sources": [{"id": "fictive", "name": "Source fictive", "available": True, "items": []}]}))
            page.goto("about:blank")
            self.visit(page)
            page.locator(".settings-nav").get_by_role("link", name="Écarts entre sources").wait_for()
            found = self.read(page, 390)
            self.assertEqual([title for title, _ in found], [title for title, _ in GROUPS])
            self.assertEqual(found[2][1], [("Écarts entre sources", "ecarts"), *GROUPS[2][1]])
        finally:
            context.close()

    def test_a_reader_sees_no_empty_group(self):
        context, page, _, _ = self.open(390, 844)
        try:
            made = context.request.post("/api/comptes", headers=H, data={"username": "lectrice", "password": base.PASSWORD, "role": "membre"})
            self.assertTrue(made.ok, made.text())
            self.assertTrue(context.request.put("/api/collections/principale/membres/lectrice", headers=H, data={"role": "lecteur"}).ok)
            self.assertTrue(context.request.post("/api/login", headers=H, data={"username": "lectrice", "password": base.PASSWORD}).ok)
            self.assertTrue(context.request.post("/api/collections/principale/activer", headers=H, data={}).ok)
            for width, height in ((390, 844), (1440, 900)):
                with self.subTest(width=width):
                    page.set_viewport_size({"width": width, "height": height})
                    page.goto("about:blank")
                    self.visit(page)
                    self.assertTrue(page.locator(".readonly-banner").is_visible())
                    found = self.read(page, width)
                    self.assertEqual(found, GROUPS)
                    self.assertTrue(all(links for _, links in found))
                    self.visit(page, "parametres/connecteurs")  # droits inchangés : rubrique lisible, réglages refusés
                    page.get_by_text("ne se modifient pas en lecture seule").wait_for()
        finally:
            context.close()
