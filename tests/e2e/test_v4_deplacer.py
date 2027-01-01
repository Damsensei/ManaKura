"""Déplacer des séries vers une autre collection, et retrouver les autres collections d'un serveur sur un téléphone.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_deplacer -v
Captures : tests/e2e/screenshots/apres/deplacer/."""
from tests.e2e import test_e2e as base
from tests.e2e.test_v4_collections import HEADER, H, CollectionsBase

SHOTS = base.SHOTS / "apres" / "deplacer"


class MoveTests(CollectionsBase):
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def local(self, title, collection="principale"):
        made = self.context.request.post("/api/local/series/create", headers={**H, HEADER: collection}, data={
            "title": title, "publisher": "Studio Démo", "released": 4, "total": 4, "owned": "1-2", "status": "terminee"})
        self.assertTrue(made.ok)
        return made.json()["series_id"]

    def titles(self, collection):
        return {e["series"] for e in self.api("GET", "/api/data", collection=collection)["editions"]}

    def test_from_the_series_menu(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width, scheme in ((390, "light"), (1440, "dark")):
            with self.subTest(width=width):
                page, title = self.page, f"Voyage {width}"
                page.set_viewport_size({"width": width, "height": 900})
                page.emulate_media(color_scheme=scheme)
                series = self.local(title)
                self.activate("principale")
                self.reload(f"serie/{series}")
                page.get_by_role("button", name="Plus d'actions sur la série").click()
                page.get_by_role("menuitem", name="Déplacer vers une autre collection").click()
                dialog = page.locator("dialog.modal")
                dialog.get_by_text("2 tomes").wait_for()
                self.assertNotIn("Grenier", dialog.locator("select").inner_text())  # archivée
                dialog.locator("select").select_option(label="Vide")
                dialog.locator(".btn--primary:enabled").wait_for()
                self.assert_no_overflow(page, f"deplacer {width}")
                page.screenshot(path=str(SHOTS / f"fenetre-{width}-{scheme}.png"))
                dialog.get_by_role("button", name="Déplacer", exact=True).click()
                page.get_by_text("1 série déplacée dans « Vide ».").wait_for()
                page.wait_for_url("**/#/collection")
                self.assertNotIn(title, self.titles("principale"))
                self.assertIn(title, self.titles(self.empty))
                page.locator(".toast").get_by_role("button", name="Ouvrir").click()
                self.shown("Vide")
                page.locator(f"[data-id='{series}']").wait_for()
        self.assertEqual([e for e in self.errors if "favicon" not in e], [])

    def test_several_series_from_the_selection(self):
        page, made = self.page, [self.local(f"Lot {n}") for n in (1, 2)]
        page.set_viewport_size({"width": 390, "height": 900})
        self.reload("collection")
        page.get_by_role("button", name="Affichage").first.click()  # sur téléphone, la sélection est dans la feuille d'affichage
        page.get_by_role("button", name="Sélectionner des éléments").click()
        for series in made:
            page.locator(f"[data-id='{series}']").click()
        page.get_by_role("button", name="Déplacer…").click()
        dialog = page.locator("dialog.modal")
        dialog.get_by_role("heading", name="Déplacer 2 séries").wait_for()
        dialog.locator("select").select_option(label="Bis")
        dialog.locator(".btn--primary:enabled").wait_for()
        dialog.get_by_role("button", name="Déplacer", exact=True).click()
        page.get_by_text("2 séries déplacées dans « Bis ».").wait_for()
        self.assertTrue({"Lot 1", "Lot 2"} <= self.titles(self.second))
        self.assertEqual(page.locator(f"[data-id='{made[0]}']").count(), 0)

    def test_change_between_preview_and_gesture_is_shown_again(self):
        page, series = self.page, self.local("Mouvante")
        self.reload(f"serie/{series}")
        page.get_by_role("button", name="Plus d'actions sur la série").click()
        page.get_by_role("menuitem", name="Déplacer vers une autre collection").click()
        dialog = page.locator("dialog.modal")
        dialog.locator(".btn--primary:enabled").wait_for()
        volume = next(v["id"] for v in self.api("GET", "/api/data")["volumes"] if v["series"] == "Mouvante" and v["number"] == 1)
        self.api("POST", f"/api/volumes/{volume}/read", {"read": True})
        dialog.get_by_role("button", name="Déplacer", exact=True).click()
        page.get_by_text("a changé depuis l'aperçu").wait_for()
        dialog.get_by_text("1 lecture").wait_for()
        self.assertIn("Mouvante", self.titles("principale"))

    def test_only_one_collection_offers_to_create_the_second(self):
        page, series = self.page, self.local("Seule")
        page.route("**/api/collections", lambda route: route.fulfill(json=[c for c in route.fetch().json() if c["id"] == "principale"])
                   if route.request.method == "GET" else route.fallback())
        self.reload(f"serie/{series}")
        page.get_by_role("button", name="Plus d'actions sur la série").click()
        page.get_by_role("menuitem", name="Déplacer vers une autre collection").click()
        page.locator("dialog").get_by_role("button", name="Nouvelle collection").click()
        page.unroute("**/api/collections")
        page.get_by_label("Nom de la collection").fill("Neuve")
        page.get_by_role("button", name="Créer la collection").click()
        dialog = page.locator("dialog.modal")
        dialog.get_by_role("heading", name="Déplacer « Seule »").wait_for()
        self.assertIn("Neuve", dialog.locator("select").inner_text())


class PhoneTests(CollectionsBase):
    """Application Android (pont simulé) reliée à un serveur, dont elle n'a reçu qu'une collection."""
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def setUp(self):
        super().setUp()
        self.page.add_init_script("window.ManaKuraApp = { postMessage(m) { if (typeof m !== 'string') return; const { id } = JSON.parse(m);"
                                  " setTimeout(() => this.onmessage?.({ data: JSON.stringify({ id, value: null }) }), 0); } };")
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.only = lambda route: route.fulfill(json=[c for c in route.fetch().json() if c["id"] == "principale"]) if route.request.method == "GET" else route.fallback()

    def test_the_other_collections_of_the_server(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        page, sent, origin = self.page, {}, "https://maison.example"

        def reply(path, body):
            def handle(route):
                sent[path] = route.request.post_data_json
                route.fulfill(json=body)
            page.route(f"**/api/liaison{path}", handle)
        reply("", {"linked": True, "origin": origin, "account": "camille", "conflicts": 0, "running": False, "error": None, "blocked": None, "last_ok": None,
                   "allowed": True, "hub": {"origin": "https://app.manakura.fr", "name": "ManaKura.fr", "here": False}, "sent": 0, "received": 0, "outdated": None})
        reply("/verifier", {"origin": origin, "version": "0.25.0", "fingerprint": None})
        reply("/connexion", {"account": "camille", "origin": origin, "can_create": True, "local": {"id": "principale", "name": "Ma collection", "linked": True, "empty": False},
                             "collections": [{"id": "a", "name": "Salon", "role": "proprietaire", "here": "principale"}, {"id": "b", "name": "Collectors", "role": "proprietaire", "here": None}]})
        reply("/rattacher", {"collection": self.second})
        page.route("**/api/collections", self.only)
        self.reload("personnage")
        page.get_by_role("button", name="Autre personnage").click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / "telephone-personnage-390.png"))
        page.get_by_role("link", name="Récupérer celles de mon serveur").click()
        page.get_by_role("button", name="Recevoir d'autres collections").click()
        self.assertEqual(page.get_by_label("Nom de connexion").input_value(), "camille")
        page.get_by_label("Mot de passe", exact=True).fill("mot-de-passe-fictif")
        page.get_by_role("button", name="Continuer").click()
        page.get_by_text("Déjà synchronisées : Salon.").wait_for()
        self.assertEqual(page.locator("select[name=here]").count(), 0)  # celle du téléphone garde sa liaison
        self.assert_no_overflow(page, "recevoir")
        page.screenshot(path=str(SHOTS / "telephone-recevoir-390.png"), full_page=True)
        page.unroute("**/api/collections")
        page.get_by_role("button", name="Synchroniser", exact=True).click()
        self.shown("Bis")
        self.assertEqual((sent["/verifier"]["url"], sent["/rattacher"]["here"], sent["/rattacher"]["receive"]), (origin, None, ["b"]))
        self.chip("Ma collection").click()
        self.shown("Ma collection")

    def test_a_new_character_from_the_sheet(self):
        page = self.page
        page.route("**/api/collections", self.only)
        self.reload("personnage")
        page.get_by_role("button", name="Autre personnage").click()
        page.unroute("**/api/collections")
        page.get_by_role("button", name="Nouvelle collection").click()
        page.get_by_label("Nom de la collection").fill("Voyageuse")
        page.get_by_role("button", name="Créer la collection").click()
        self.go("personnage")
        page.locator(".roster-item[aria-current]", has_text="Voyageuse").wait_for()
        page.locator(".roster-item", has_text="Ma collection").click()
        page.locator(".roster-item[aria-current]", has_text="Ma collection").wait_for()
