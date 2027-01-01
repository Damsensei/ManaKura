"""Profil, comptes et collections : entrée à gauche, comptes liés à des collections, invitation, lien public, suppression d'un compte (serveur) et d'un profil (téléphone).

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

    def profile_link(self, page):
        """Une seule entrée visible : à gauche dès qu'il y a une navigation à gauche, première ligne de Paramètres sur téléphone."""
        if page.viewport_size["width"] < 768:
            self.visit(page, "parametres")
            self.assertEqual(page.locator(".settings-nav a").first.get_attribute("href"), "#/profil")
        link = page.locator('a[href="#/profil"]:visible').filter(has_text="Profil")
        self.assertEqual(link.count(), 1)
        return link

    def act(self, page, row, action=None):
        """Ligne de Profil (collection, compte, profil) : ouvre ses réglages, puis l'action demandée. Renvoie le panneau."""
        page.locator(f"{row} .settings-open, {row} button.settings-link").first.click()
        sheet = page.locator("dialog.sheet")
        sheet.wait_for()
        if action:
            sheet.get_by_role("button", name=action).click()
        return sheet

    def test_entry_on_the_left_and_page(self):
        for width in (360, 390, 768, 1440, 1920):
            for scheme in ("light", "dark"):
                with self.subTest(width=width, scheme=scheme):
                    context, page, _, errors = self.open(width, 900)
                    page.set_default_timeout(8000)
                    try:
                        page.emulate_media(color_scheme=scheme)
                        self.visit(page, "")
                        self.assert_no_overflow(page, f"en-tête {width}")
                        link = self.profile_link(page)
                        self.assertEqual(link.evaluate("e => Boolean(e.closest('.app-nav'))"), width >= 768)
                        link.click()
                        page.wait_for_url("**/#/profil")
                        for title in ("Mes collections", "Accès et partage", "Mon compte"):
                            page.get_by_role("heading", name=title, exact=True).wait_for()
                        self.assertEqual(page.get_by_role("group", name="Thème").count(), 0)  # Paramètres › Apparence et en-tête
                        if width >= 768:
                            self.assertEqual(link.get_attribute("aria-current"), "page")
                        self.settle(page)
                        self.assert_no_overflow(page, f"profil {width}")
                        page.screenshot(path=str(base.SHOTS / f"profil-{width}-{scheme}.png"), full_page=True)
                        self.assertEqual(errors, [])
                    finally:
                        context.close()

    def test_a_series_that_arrives_shows_without_leaving_the_page(self):
        """Synchronisation du téléphone, ou autre appareil : la liste ouverte se complète, vide ou non."""
        context, page, _, errors = self.open(390, 900)
        page.set_default_timeout(8000)
        fresh = "import('/assets/v4/core/store.js').then((m) => m.revalidate({ delay: 0 })).then(() => true)"
        try:
            made = self.api(context, "POST", "/api/collections", {"name": "Arrivages"})["id"]
            self.api(context, "POST", f"/api/collections/{made}/activer", {})
            page.reload()
            for route, title in (("collection", "Première arrivée"), ("collection", "Seconde arrivée")):
                self.visit(page, route)
                done = context.request.post("/api/local/series/create", headers={**H, "X-ManaKura-Collection": made},
                                            data={"title": title, "publisher": "Studio Démo", "released": 2, "total": 2, "owned": "1-1", "status": "terminee"})
                self.assertTrue(done.ok, done.text())
                self.assertEqual(page.locator("#view").get_by_text(title).count(), 0)
                page.evaluate(fresh)
                page.locator("#view").get_by_text(title).first.wait_for()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_theme_in_settings_follows_the_header(self):
        context, page, _, errors = self.open(390, 900)
        page.set_default_timeout(8000)
        try:
            self.visit(page, "parametres/apparence")
            for label, mode in (("Sombre", "dark"), ("Clair", "light")):
                page.get_by_role("group", name="Thème").get_by_role("button", name=label).click()
                self.assertEqual(page.evaluate("document.documentElement.dataset.theme"), mode)
            page.locator("#theme-btn").click()
            page.get_by_role("group", name="Thème").locator("[aria-pressed=true]", has_text="Sombre").wait_for()
            page.get_by_role("group", name="Thème").get_by_role("button", name="Automatique").click()
            self.assertIsNone(page.evaluate("document.documentElement.dataset.theme || null"))
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_old_addresses_lead_here(self):
        context, page, _, _ = self.open(390, 900)
        try:
            for old in ("profil", "compte", "collections"):
                page.goto("about:blank")
                page.goto(f"/#/parametres/{old}")
                page.wait_for_url("**/#/profil")
                page.get_by_role("heading", name="Mon compte").wait_for()
        finally:
            context.close()

    def test_account_linked_to_a_new_collection_then_invited(self):
        """Un compte se crée avec sa collection, nommée au même endroit ; « Inviter » donne un lien à envoyer ou à copier."""
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.visit(page, "profil")
            page.get_by_role("button", name="Ajouter un compte").click()
            page.get_by_label("Nom de connexion").fill("malo")
            page.get_by_label("Mot de passe provisoire").fill(base.PASSWORD)
            page.get_by_role("button", name="Créer le compte").click()
            page.locator(".toast", has_text="Choisissez au moins une collection").wait_for()
            page.get_by_label("Ou en créer une").fill("Étagère de Malo")
            page.get_by_role("button", name="Créer le compte").click()
            row = page.locator("[data-account=malo]")
            row.wait_for()
            self.assertIn("Utilisateur · Étagère de Malo", row.inner_text())
            self.act(page, "[data-account=malo]", "Inviter")
            dialog = page.get_by_role("dialog", name="Inviter malo")
            link = dialog.get_by_label("Lien d'invitation").input_value()
            self.assertRegex(link, r"^http://[^/]+/rejoindre#[A-Z0-9]{16}$")
            self.assertTrue(dialog.get_by_role("link", name="Envoyer par e-mail").get_attribute("href").startswith("mailto:?"))
            self.assert_no_overflow(page, "invitation")
            page.screenshot(path=str(base.SHOTS / "invitation-390.png"))
            page.keyboard.press("Escape")
            self.act(page, "[data-account=malo]", "Modifier")
            dialog = page.get_by_role("dialog", name="Modifier malo")
            self.assertTrue(dialog.get_by_label("Étagère de Malo").is_checked())
            dialog.get_by_label("Rôle").select_option("viewer")
            dialog.get_by_role("button", name="Enregistrer").click()
            page.locator("[data-account=malo]", has_text="Viewer").wait_for()
            guest = context.browser.new_context(base_url=self.base, viewport={"width": 390, "height": 844})
            other = guest.new_page()
            other.goto(link)
            self.assertRegex(other.get_by_role("link", name="Ouvrir l'invitation").get_attribute("href"), r"^manakura://synchro\?url=http.*&code=[A-Z0-9]{16}$")
            self.assertLessEqual(other.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            other.screenshot(path=str(base.SHOTS / "rejoindre-390.png"))
            guest.close()
        finally:
            context.close()
        self.assertEqual((external, [e for e in errors if "status of 4" not in e]), ([], []))

    def test_public_link(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.visit(page, "profil")
            self.act(page, "[data-collection=principale]", "Lien public")
            page.get_by_role("button", name="Créer le lien public").click()
            link = page.get_by_label("Lien public", exact=True).input_value()
            guest = context.browser.new_context(base_url=self.base, viewport={"width": 390, "height": 844})
            other = guest.new_page()
            other.goto(link)
            other.get_by_role("heading", name="Ma collection").wait_for()
            self.assertEqual(other.get_by_text("€").count(), 0)
            self.assertLessEqual(other.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            other.screenshot(path=str(base.SHOTS / "vitrine-publique-390.png"), full_page=True)
            page.get_by_role("button", name="Couper le lien").click()
            page.get_by_role("button", name="Créer le lien public").wait_for()
            self.assertEqual(other.goto(link).status, 404)
            guest.close()
        finally:
            context.close()

    def test_same_destinations_on_phone_and_desktop(self):
        """Chaque sous-écran du menu de gauche est un onglet du téléphone, et inversement."""
        found = {}
        for width in (390, 1440):
            context, page, _, _ = self.open(width, 900)
            page.set_default_timeout(8000)
            try:
                for route in ("collection", "lecture", "achats", "stats"):
                    self.visit(page, route)
                    links = page.locator(f"#nav-sub-{route} a") if width == 1440 else page.locator("#view nav.tabs a").filter(visible=True)
                    found[(width, route)] = sorted({a.inner_text().split("\n")[0].strip() for a in links.all()})
            finally:
                context.close()
        for route in ("collection", "lecture", "achats", "stats"):
            with self.subTest(route=route):
                self.assertEqual(found[(390, route)], found[(1440, route)])

    def test_phone_header_with_several_collections(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            other = self.api(context, "POST", "/api/collections", {"name": "Seconde collection"})["id"]
            for width in (360, 390):
                page.set_viewport_size({"width": width, "height": 844})
                page.goto("about:blank")
                self.visit(page, "")
                for selector in (".brand-house", ".collection-row", "#character-link", "#theme-btn", "#settings-link", "#global-search"):
                    self.assertTrue(page.locator(selector).is_visible(), selector)
                self.assertGreaterEqual(page.locator("#global-search").bounding_box()["width"], 90)
                self.assert_no_overflow(page, f"deux collections {width}")
                page.screenshot(path=str(base.SHOTS / f"entete-collections-{width}.png"))
            self.api(context, "POST", f"/api/collections/{other}/archiver")
            self.api(context, "DELETE", f"/api/collections/{other}", {"name": "Seconde collection"})
        finally:
            context.close()

    def test_search_help_on_phone(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.visit(page, "collection")
            page.get_by_role("button", name="Affichage").click()
            page.get_by_role("button", name="Aide de la recherche").click()
            self.assertGreater(page.get_by_role("menuitem").count(), 3)
        finally:
            context.close()

    def test_disconnect_from_the_profile(self):
        context, page, _, _ = self.open(1440, 900)
        page.set_default_timeout(10000)
        try:
            self.visit(page, "")
            self.profile_link(page).click()
            page.get_by_role("button", name="Se déconnecter").click()
            page.locator("input[name=password]").wait_for()
        finally:
            context.close()

    def test_rename_disable_then_erase_an_account(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.api(context, "POST", "/api/comptes", {"username": "zoe", "password": base.PASSWORD, "collections": ["principale"]})
            self.visit(page, "profil")
            row = page.locator("[data-account=zoe]")
            self.act(page, "[data-account=zoe]", "Modifier")
            page.get_by_role("dialog").get_by_label("Nom de connexion").fill("zoé")
            page.get_by_role("dialog").get_by_role("button", name="Enregistrer").click()
            row = page.locator("[data-account=zoé]")
            row.wait_for()
            sheet = self.act(page, "[data-account=zoé]")
            self.assertEqual(sheet.get_by_role("button", name="Supprimer").count(), 0, "actif : à désactiver d'abord")
            self.assertEqual(page.locator("[data-account=admin]").get_by_role("button").count(), 0)
            sheet.get_by_role("button", name="Désactiver").click()
            row.get_by_text("Désactivé").wait_for()
            self.act(page, "[data-account=zoé]", "Supprimer")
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
            self.api(context, "POST", "/api/comptes", {"username": "noe", "password": base.PASSWORD, "collections": ["principale"]})
            self.api(context, "POST", "/api/login", {"username": "noe", "password": base.PASSWORD})
            page.goto("about:blank")
            self.visit(page, "profil")
            page.locator("#view header", has_text="noe").get_by_text("Utilisateur").wait_for()
            self.assertEqual(page.get_by_role("button", name="Nouvelle collection").count(), 0)  # seul l'Admin en crée
            self.assertEqual(page.get_by_role("heading", name="Accès et partage").count(), 0)
            sheet = self.act(page, "[data-collection=principale]")
            self.assertEqual(sheet.locator("li").count(), 1)  # son personnage, rien à régler
            self.assertEqual(sheet.get_by_role("link", name="Personnage").get_attribute("href"), "#/personnage")
            self.assertEqual(page.locator("[data-account]").count(), 0)
        finally:
            context.close()

    def test_password_and_character_name(self):
        """Mot de passe d'un compte créé ici, refus compris ; nom du personnage sur la ligne de sa collection."""
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.assertTrue(context.request.put("/api/personnage", data={"name": "Kaito"}, headers={**H, "X-ManaKura-Collection": "principale"}).ok)
            self.api(context, "POST", "/api/comptes", {"username": "ines", "password": base.PASSWORD, "role": "viewer", "collections": ["principale"]})
            self.visit(page, "profil")
            page.locator("[data-collection=principale]", has_text="Kaito").wait_for()
            self.api(context, "POST", "/api/login", {"username": "ines", "password": base.PASSWORD})
            page.goto("about:blank")
            self.visit(page, "profil")
            page.get_by_role("button", name="Mot de passe").click()
            dialog = page.get_by_role("dialog", name="Changer le mot de passe")
            save = dialog.get_by_role("button", name="Changer le mot de passe")
            dialog.get_by_label("Mot de passe actuel").fill("pas-le-bon-mot")
            dialog.get_by_label("Nouveau mot de passe").fill("court")
            save.click()  # trop court : le formulaire ne part pas
            self.assertEqual(page.locator(".toast").count(), 0)
            dialog.get_by_label("Nouveau mot de passe").fill("un-nouveau-mot-de-passe")
            save.click()
            page.locator(".toast--error").first.wait_for()
            dialog.get_by_label("Mot de passe actuel").fill(base.PASSWORD)
            save.click()
            page.get_by_text("Mot de passe changé.").wait_for()
            dialog.wait_for(state="detached")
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
            self.visit(page, "profil")
            page.reload()
            self.settle(page)
            self.assertEqual(page.locator("h1").inner_text(), "Profil")
            self.assertEqual(page.get_by_role("button", name="Se déconnecter").count(), 0)
            self.act(page, "[data-account=Léo]", "Supprimer")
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
