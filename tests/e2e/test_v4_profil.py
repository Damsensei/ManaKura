"""Profil, comptes et collections : menu d'en-tête, rubriques séparées, suppression d'un compte (serveur) et d'un profil (téléphone).

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_profil -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ProfileBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def visit(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def api(self, context, method, path, data=None):
        response = context.request.fetch(path, method=method, data=data, headers=H)
        self.assertTrue(response.ok, f"{method} {path} : {response.status} {response.text()}")
        return response.json()

    def test_header_menu(self):
        """Ordinateur et tablette : bouton de profil dans l'en-tête ; téléphone : la roue seule, l'en-tête reste lisible."""
        for width, shown in ((390, False), (768, True), (1440, True), (1920, True)):
            for scheme in ("light", "dark"):
                with self.subTest(width=width, scheme=scheme):
                    context, page, _, errors = self.open(width, 900)
                    page.set_default_timeout(8000)
                    try:
                        page.emulate_media(color_scheme=scheme)
                        self.visit(page, "")
                        self.assertEqual(page.locator("#profile-btn").is_visible(), shown)
                        self.assert_no_overflow(page, f"en-tête {width}")
                        if shown:
                            page.locator("#profile-btn").click()
                            menu = page.get_by_role("menu")
                            self.assertEqual([t.split("\n")[0] for t in menu.get_by_role("menuitem").all_inner_texts()], ["Mon profil", "Gérer les collections", "Se déconnecter"])
                            page.screenshot(path=str(base.SHOTS / f"profil-menu-{width}-{scheme}.png"))
                            menu.get_by_role("menuitem", name="Mon profil").click()
                            page.wait_for_url("**/#/parametres/profil")
                        else:
                            self.visit(page, "parametres/profil")
                        page.get_by_role("heading", name="Mon compte").wait_for()
                        self.settle(page)
                        self.assert_no_overflow(page, f"profil {width}")
                        page.screenshot(path=str(base.SHOTS / f"profil-{width}-{scheme}.png"), full_page=True)
                        self.assertEqual(errors, [])
                    finally:
                        context.close()

    def test_disconnect_from_the_header(self):
        context, page, _, _ = self.open(1440, 900)
        page.set_default_timeout(10000)
        try:
            self.visit(page, "")
            page.locator("#profile-btn").click()
            page.get_by_role("menuitem", name="Se déconnecter").click()
            page.locator("input[name=password]").wait_for()
        finally:
            context.close()

    def test_sections_are_separate(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.visit(page, "parametres/collections")
            page.locator("[data-collection=principale]").wait_for()
            self.assertEqual(page.locator("[data-account]").count() + page.get_by_text("Mon compte", exact=True).count(), 0)
            self.visit(page, "parametres/profil")
            page.locator("[data-account=admin]").wait_for()
            self.assertEqual(page.locator("[data-collection]").count(), 0)
            page.get_by_role("link", name="1 collection").click()
            page.locator("[data-collection=principale]").wait_for()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_rename_disable_then_erase_an_account(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.api(context, "POST", "/api/comptes", {"username": "zoe", "password": base.PASSWORD})
            self.visit(page, "parametres/profil")
            row = page.locator("[data-account=zoe]")
            row.get_by_role("button", name="Renommer").click()
            page.get_by_role("dialog").get_by_label("Nom de connexion").fill("zoé")
            page.get_by_role("dialog").get_by_role("button", name="Renommer").click()
            row = page.locator("[data-account=zoé]")
            row.wait_for()
            self.assertEqual(row.get_by_role("button", name="Supprimer").count(), 0, "actif : à désactiver d'abord")
            self.assertEqual(page.locator("[data-account=admin]").get_by_role("button").count(), 0)
            row.get_by_role("button", name="Désactiver").click()
            row.get_by_role("button", name="Supprimer zoé").click()
            dialog = page.get_by_role("dialog", name="Supprimer le compte « zoé » ?")
            dialog.get_by_text("Suppression définitive").wait_for()
            self.assert_no_overflow(page, "suppression du compte")
            page.screenshot(path=str(base.SHOTS / "compte-suppression-390.png"))
            confirm = dialog.get_by_role("button", name="Supprimer définitivement")
            confirm.click()  # nom vide : rien ne part
            dialog.get_by_label("Nom du compte, pour confirmer").fill("autre")
            confirm.click()
            page.locator(".toast").first.wait_for()
            self.assertIn("zoé", [a["username"] for a in self.api(context, "GET", "/api/comptes")])
            dialog.get_by_label("Nom du compte, pour confirmer").fill("zoé")
            confirm.click()
            row.wait_for(state="detached")
            self.assertNotIn("zoé", [a["username"] for a in self.api(context, "GET", "/api/comptes")])
        finally:
            context.close()
        self.assertEqual((external, [e for e in errors if "status of 4" not in e]), ([], []))

    def test_a_member_sees_only_their_own_account(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.api(context, "POST", "/api/comptes", {"username": "noe", "password": base.PASSWORD})
            self.api(context, "POST", "/api/login", {"username": "noe", "password": base.PASSWORD})
            page.goto("about:blank")
            self.visit(page, "parametres/profil")
            page.get_by_text("Membre", exact=True).wait_for()
            self.assertEqual(page.locator("[data-account]").count(), 0)
        finally:
            context.close()

    def test_phone_profiles(self):
        """Application Android, passerelle et réponses simulées : pas de compte ni de déconnexion, un profil se supprime par son nom."""
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        context.add_init_script("window.ManaKuraApp = { postMessage() {} };")
        people = [{"id": "proprietaire", "username": "Moi", "role": "admin", "me": True, "disabled_at": None},
                  {"id": "u2", "username": "Léo", "role": "membre", "me": False, "disabled_at": None}]
        sent = []

        def erase(route):
            sent.append(route.request.post_data_json)
            del people[1:]
            route.fulfill(json={"status": "ok"})

        page.route("**/api/comptes", lambda r: r.fulfill(json=people))
        page.route("**/api/comptes/u2/suppression", lambda r: r.fulfill(json={"name": "Léo", "collections": 2, "unreadable": 0, "members": 0, "devices": 0,
                   "counts": {"volumes": 12, "copies": 0, "read": 3, "purchases": 1, "sales": 0, "loans": 0}}))
        page.route("**/api/comptes/u2", erase)
        try:
            self.visit(page, "parametres/profil")
            page.reload()
            self.settle(page)
            self.assertEqual(page.locator("h1").inner_text(), "Profils")
            self.assertEqual(page.get_by_role("button", name="Se déconnecter").count(), 0)
            page.get_by_role("button", name="Supprimer Léo").click()
            dialog = page.get_by_role("dialog", name="Supprimer le profil « Léo » ?")
            for text in ("2 collections", "12 tomes possédés, 3 tomes lus, 1 achat", "Enregistrer d'abord une copie…"):
                dialog.get_by_text(text).first.wait_for()
            self.assert_no_overflow(page, "suppression du profil")
            page.screenshot(path=str(base.SHOTS / "profil-suppression-390.png"))
            dialog.get_by_label("Nom du profil, pour confirmer").fill("Léo")
            dialog.get_by_role("button", name="Supprimer définitivement").click()
            page.locator("[data-account=Léo]").wait_for(state="detached")
            self.assertEqual(sent, [{"name": "Léo"}])
            self.assertEqual([e for e in errors if "status of 4" not in e], [])
        finally:
            context.close()
