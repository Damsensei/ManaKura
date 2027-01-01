"""Passer d'une collection à l'autre, toutes ensemble, classes et personnages (navigateur réel, données fictives).

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_collections -v
"""
import json
import re
import unittest
from pathlib import Path

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
HEADER = "X-ManaKura-Collection"
REFERENCE = Path(__file__).resolve().parents[1] / "fixtures" / "classes-reference.json"
RULES = """async () => { const { prepare, classify } = await import('/assets/v4/core/classes.js');
    const read = async (n) => (await fetch(`/assets/v4/classes/${n}.json`)).json();
    const raw = { bases: await read('01-bases'), genres: await read('02-genres'), titles: await read('03-titres'), bonus: await read('04-bonus') };"""


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class CollectionsBase(unittest.TestCase):
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    @classmethod
    def setUpClass(cls):
        base.BrowserTests.setUpClass.__func__(cls)
        context = cls.browser.new_context(base_url=cls.base)
        context.request.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H)
        cls.second = cls.make(context, "Bis", ("Conte du Lac", "1-2"))
        cls.empty = cls.make(context, "Vide")
        cls.old = cls.make(context, "Grenier", ("Vieux Récit", "1-3"))
        assert context.request.post(f"/api/collections/{cls.old}/archiver", headers=H).ok
        context.close()

    @classmethod
    def make(cls, context, name, *series):
        made = context.request.post("/api/collections", data={"name": name}, headers=H).json()["id"]
        for title, owned in series:
            assert context.request.post("/api/local/series/create", headers={**H, HEADER: made}, data={
                "title": title, "publisher": "Studio Démo", "released": 4, "total": 4, "owned": owned, "status": "terminee"}).ok
        return made

    def setUp(self):
        self.context, self.page, _, self.errors = self.open(1440, 900)
        self.page.set_default_timeout(8000)
        self.addCleanup(self.context.close)
        self.activate("principale")
        self.reload()

    def api(self, method, path, data=None, collection=None):
        response = self.context.request.fetch(path, method=method, data=data, headers={**H, **({HEADER: collection} if collection else {})})
        self.assertTrue(response.ok, f"{method} {path} : {response.status} {response.text()}")
        return response.json() if response.text() else None

    def activate(self, collection):
        self.api("POST", f"/api/collections/{collection}/activer", {})

    def reload(self, route=""):
        self.page.goto(f"/#/{route}")
        self.page.evaluate("sessionStorage.removeItem('mt4:ensemble')")
        self.page.reload()
        self.settle(self.page)

    def go(self, route):
        self.page.goto(f"/#/{route}")
        self.settle(self.page)

    def chip(self, name):
        return self.page.get_by_role("group", name="Changer de collection").get_by_role("button", name=name, exact=True)

    def shown(self, name):
        self.page.locator(".collection-row .chip[aria-pressed=true]", has_text=name).wait_for()
        self.settle(self.page)

    def ids(self, collection):
        return sorted((v for v in self.api("GET", "/api/data", collection=collection)["volumes"]), key=lambda v: (v["series"], v["number"]))


class SwitchTests(CollectionsBase):
    def test_one_click_there_and_back_without_reload(self):
        page = self.page
        self.go("collection")
        page.evaluate("window.jamaisRecharge = true")
        self.chip("Bis").click()
        self.shown("Bis")
        page.get_by_text("Conte du Lac").first.wait_for()
        self.assertEqual(page.get_by_text("Brume Céleste").count(), 0)
        self.assertTrue(page.url.endswith("#/collection"))
        self.assertEqual(page.evaluate("document.activeElement.dataset.open"), self.second)  # le focus reste sur la puce
        self.assertEqual(page.locator(".collection-row [role=status]").inner_text(), "Collection affichée : Bis.")
        page.locator(".chip[aria-pressed=false]", has_text="Ma collection").first.focus()
        page.keyboard.press("Enter")
        page.get_by_text("Brume Céleste").first.wait_for()
        self.assertTrue(page.evaluate("window.jamaisRecharge"))
        self.assertEqual(self.errors, [])

    def test_the_last_click_wins_whatever_the_order_of_answers(self):
        page = self.page
        self.go("collection")
        held = []

        def late(route):
            if route.request.headers.get(HEADER.lower()) == self.second and "/api/data" in route.request.url:
                held.append(route)
            else:
                route.continue_()
        page.route("**/api/data", late)
        self.chip("Bis").click()
        page.wait_for_timeout(300)
        self.assertEqual(self.chip("Bis").get_attribute("aria-busy"), "true")
        self.assertEqual(page.get_by_text("Brume Céleste").count() > 0, True)  # l'ancienne reste, sous son nom
        self.assertEqual(page.locator(".chip[aria-pressed=true]").first.locator(".truncate").inner_text(), "Ma collection")
        self.chip("Vide").click()
        self.shown("Vide")
        for route in held:
            route.continue_()
        page.wait_for_timeout(500)
        self.shown("Vide")
        self.assertEqual(page.get_by_text("Conte du Lac").count(), 0)
        self.assertEqual(next(c["id"] for c in self.api("GET", "/api/collections") if c["active"]), self.empty)

    def test_a_late_answer_of_the_old_collection_is_ignored(self):
        page = self.page
        held = []
        page.route("**/api/stats?*", lambda r: held.append(r) if r.request.headers.get(HEADER.lower()) == "principale" else r.continue_())
        page.goto("/#/stats")
        page.wait_for_timeout(400)
        self.assertTrue(held)
        self.chip("Bis").click()
        self.shown("Bis")
        page.locator(".stat-tile").first.wait_for()
        before = page.locator("#view").inner_text()
        for route in held:
            route.continue_()
        page.wait_for_timeout(500)
        self.assertEqual(page.locator("#view").inner_text(), before)
        self.assertEqual(self.errors, [])

    def test_a_failure_leaves_the_old_collection_in_place(self):
        page = self.page
        self.go("collection")
        page.route("**/activer", lambda r: r.fulfill(status=500, json={"detail": "Panne fictive"}))
        self.chip("Bis").click()
        page.locator(".toast--error", has_text="Panne fictive").wait_for()
        self.shown("Ma collection")
        self.assertGreater(page.get_by_text("Brume Céleste").count(), 0)
        self.assertEqual(page.evaluate("import('/assets/v4/core/api.js').then((m) => m.collectionId())"), "principale")

    def test_a_series_missing_elsewhere_gives_its_list_and_says_why(self):
        page = self.page
        series = self.api("GET", "/api/data", collection="principale")["editions"][0]["series_id"]
        self.go(f"serie/{series}")
        self.chip("Bis").click()
        page.get_by_text("Cette série n'y figure pas").wait_for()
        self.assertTrue(page.url.endswith("#/collection"))
        page.get_by_text("Conte du Lac").first.wait_for()

    def test_undo_stays_with_the_collection_where_it_was_born(self):
        page = self.page
        target = self.ids("principale")[0]
        before = {v["id"]: v["read"] for v in self.ids(self.second)}
        page.evaluate("""async (id) => { const { toast } = await import('/assets/v4/core/ui.js'); const { send } = await import('/assets/v4/core/api.js');
            await send(`/api/volumes/${id}/read`, 'POST', { read: true });
            toast('Marqué lu.', { duration: 20000, action: { label: 'Annuler', onClick: () => send(`/api/volumes/${id}/read`, 'POST', { read: false }) } }); }""", target["id"])
        self.chip("Bis").click()
        self.shown("Bis")
        page.locator(".toast", has_text="(Ma collection)").wait_for()
        with page.expect_response(lambda r: r.url.endswith("/read") and r.request.method == "POST") as done:
            page.get_by_role("button", name="Annuler").click()
        self.assertEqual(done.value.request.headers[HEADER.lower()], "principale")
        self.shown("Ma collection")
        self.assertFalse(next(v for v in self.ids("principale") if v["id"] == target["id"])["read"])
        self.assertEqual({v["id"]: v["read"] for v in self.ids(self.second)}, before)

    def test_a_write_in_flight_ends_in_its_own_collection(self):
        page = self.page
        target = self.ids("principale")[0]["id"]
        page.route("**/read", lambda r: (page.wait_for_timeout(600), r.continue_()))
        page.evaluate("(id) => { window.ecrit = import('/assets/v4/core/api.js').then((m) => m.send(`/api/volumes/${id}/read`, 'POST', { read: true })); }", target)
        with page.expect_request("**/activer"):
            self.chip("Bis").click()
        self.shown("Bis")
        self.assertTrue(next(v for v in self.ids("principale") if v["id"] == target)["read"])
        self.api("POST", f"/api/volumes/{target}/read", {"read": False}, "principale")

    def test_a_window_opened_while_waiting_cannot_write_elsewhere(self):
        page = self.page
        held = []
        page.route("**/api/data", lambda r: held.append(r) if r.request.headers.get(HEADER.lower()) == self.second else r.continue_())
        self.chip("Bis").click()
        page.wait_for_timeout(300)
        self.assertTrue(held)
        page.evaluate("""() => { import('/assets/v4/core/ui.js').then(async (m) => { window.reponse = 'attente';
            window.reponse = await m.confirmDialog({ title: 'Supprimer ?', confirmLabel: 'Supprimer' }); }); }""")
        page.get_by_role("dialog").wait_for()
        held[0].continue_()
        self.shown("Bis")
        self.assertEqual(page.get_by_role("dialog").count(), 0)
        self.assertFalse(page.evaluate("window.reponse"))
        self.assertFalse(page.evaluate("document.querySelector('#view').inert"))

    def test_a_long_batch_ends_in_its_own_collection(self):
        page = self.page
        target = self.ids("principale")[0]["id"]
        sent = []
        page.route("**/read", lambda r: (sent.append(r.request.headers[HEADER.lower()]), page.wait_for_timeout(700), r.continue_()))
        page.evaluate("""(id) => { Promise.all([import('/assets/v4/core/ui.js'), import('/assets/v4/core/api.js')]).then(([ui, api]) => ui.guard(null, async () => {
            for (let i = 0; i < 5; i += 1) { await api.send(`/api/volumes/${id}/read`, 'POST', { read: i % 2 === 0 }); await new Promise((r) => setTimeout(r, 50)); } })); }""", target)
        page.wait_for_timeout(100)
        self.chip("Bis").click()  # plus long que l'attente accordée à une simple lecture
        self.shown("Bis")
        self.assertEqual(sent, ["principale"] * 5)
        self.api("POST", f"/api/volumes/{target}/read", {"read": False}, "principale")

    def test_preferences_offline_stay_in_their_collection(self):
        page = self.page
        read = "import('/assets/v4/pages/accueil-prefs.js').then((m) => m.getPref('essai'))"
        self.assertEqual(page.evaluate("import('/assets/v4/pages/accueil-prefs.js').then((m) => m.setPref('essai', 'A'))"), "serveur")
        self.chip("Bis").click()
        self.shown("Bis")
        self.assertIsNone(page.evaluate(read))
        self.chip("Ma collection").click()
        self.shown("Ma collection")
        self.assertEqual(page.evaluate(read), "A")
        page.route("**/api/**", lambda r: r.abort())
        self.chip("Bis").click()
        self.shown("Bis")
        self.assertIsNone(page.evaluate(read))

    def test_a_list_without_the_open_collection_is_enough(self):
        """Accès retiré appris par la liste : ni l'ancien contenu sous un autre nom, ni copie gardée hors ligne."""
        page = self.page
        gone = self.make(self.context, "Prêtée", ("Récit prêté", "1-2"))
        self.activate(gone)
        self.reload("collection")
        page.get_by_text("Récit prêté").first.wait_for()
        page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.keep('ensemble', { essai: true }))")
        self.api("POST", f"/api/collections/{gone}/archiver", {})
        self.api("DELETE", f"/api/collections/{gone}", {"name": "Prêtée"})
        page.evaluate("window.dispatchEvent(new Event('mt4:collections'))")
        self.shown("Ma collection")
        page.get_by_text("Vous n'avez plus accès à").wait_for()
        self.assertEqual(page.get_by_text("Récit prêté").count(), 0)
        self.assertEqual(page.evaluate("(id) => import('/assets/v4/core/offline.js').then(async (m) => [await m.peekSnapshot(id), await m.kept('ensemble')])", gone), [None, None])

    def test_an_unsaved_form_is_not_lost(self):
        page = self.page
        page.evaluate("""async () => { const { Modal, h, input } = await import('/assets/v4/core/ui.js');
            Modal({ title: 'Fiche', content: h('form', {}, input({ name: 'note', 'aria-label': 'Note' })) }); }""")
        page.get_by_label("Note").fill("brouillon")
        page.evaluate("(id) => { import('/assets/v4/core/ui.js').then((m) => m.switchCollection(id)); }", self.second)
        page.get_by_role("button", name="Continuer la saisie").click()
        self.assertEqual(page.get_by_label("Note").input_value(), "brouillon")
        page.wait_for_timeout(200)
        self.assertEqual(page.evaluate("import('/assets/v4/core/api.js').then((m) => m.collectionId())"), "principale")

    def test_homonyms_and_long_names_stay_apart(self):
        page = self.page
        twin = self.make(self.context, "Bis")
        long = self.make(self.context, "Une collection au nom vraiment très long pour un téléphone")
        self.reload()
        try:
            self.assertEqual([self.chip(f"Bis ({n})").count() for n in (1, 2)], [1, 1])
            page.set_viewport_size({"width": 390, "height": 844})
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            for box in (c.bounding_box() for c in page.locator(".collection-row .chip").all()):
                self.assertGreaterEqual(box["height"], 43.5)
            self.chip("Une collection au nom vraiment très long pour un téléphone").click()
            self.shown("Une collection")
        finally:
            self.activate("principale")
            for made, name in ((twin, "Bis"), (long, "Une collection au nom vraiment très long pour un téléphone")):
                self.api("POST", f"/api/collections/{made}/archiver", {})
                self.api("DELETE", f"/api/collections/{made}", {"name": name})

    def test_withdrawn_access_opens_another_collection(self):
        page = self.page
        gone = self.make(self.context, "Prêtée", ("Récit prêté", "1-2"))
        self.activate(gone)
        self.reload("collection")
        page.get_by_text("Récit prêté").first.wait_for()
        self.api("POST", f"/api/collections/{gone}/archiver", {})
        self.api("DELETE", f"/api/collections/{gone}", {"name": "Prêtée"})
        page.evaluate("import('/assets/v4/core/store.js').then((m) => m.load({ force: true })).catch(() => {})")
        page.get_by_text("Vous n'avez plus accès à").wait_for()
        self.shown("Ma collection")
        self.assertEqual(page.get_by_text("Récit prêté").count(), 0)

    def test_offline_opens_a_kept_copy_and_refuses_the_others(self):
        page = self.page
        self.chip("Bis").click()
        self.shown("Bis")
        self.chip("Ma collection").click()
        self.shown("Ma collection")
        page.wait_for_timeout(500)
        page.route("**/api/**", lambda r: r.abort())
        self.go("collection")
        self.chip("Bis").click()
        self.shown("Bis")
        page.get_by_text("Conte du Lac").first.wait_for()
        page.locator("#offline-banner", has_text="Hors ligne").wait_for()
        self.chip("Vide").click()
        page.get_by_text("n'a pas encore de copie sur cet appareil").wait_for()
        self.shown("Bis")


class AccessTests(CollectionsBase):
    def test_read_only_link_and_logout(self):
        page = self.page
        self.api("POST", "/api/comptes", {"username": "invite", "password": "motdepasse-fictif", "role": "viewer", "collections": [self.second, self.empty]})
        self.api("POST", "/api/logout", {})
        page.goto("/#/stats")
        page.wait_for_url("**/login*")  # session fermée : rien de la collection à l'écran
        self.assertEqual(page.locator(".collection-row").count(), 0)
        self.api("POST", "/api/login", {"username": "invite", "password": "motdepasse-fictif"})
        self.reload("stats")
        names = page.locator(".collection-row .chip").all_inner_texts()
        self.assertEqual(len(names), 2, names)  # les siennes, et pas de vue réunie : elle donnerait des chiffres
        self.assertNotIn("Ma collection", " ".join(names))
        page.locator(".collection-row .chip", has_text="Bis").click()
        self.shown("Bis")
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('is-readonly')"))
        self.assertTrue(page.url.endswith("#/stats"))
        refused = self.context.request.get("/api/ensemble/series?collection=principale", headers=H)
        self.assertEqual(refused.status, 404)
        series = next(s for s in self.api("GET", "/api/vitrine", collection=self.second)["series"] if s["title"] == "Conte du Lac")
        self.go(f"serie/{series['id']}")  # lien direct : la collection affichée ne change pas
        page.get_by_role("heading", name="Conte du Lac", level=1).wait_for()
        self.shown("Bis")


class LateWriteTests(CollectionsBase):
    """Envoi différé : rien ne part après une annulation, rien ne se trompe de collection."""
    OWN = """async ([id, owned, collection]) => { const { send } = await import('/assets/v4/core/api.js');
        const r = await send(`/api/volumes/${id}/owned`, 'PUT', { owned }, collection ? { headers: { 'X-ManaKura-Collection': collection } } : {});
        (window.recus ??= {})[id] = r; return Boolean(r.queued); }"""
    UNDO = "async ([id, collection]) => { const { undoOwned } = await import('/assets/v4/core/undo.js'); await undoOwned([window.recus[id]], collection); }"
    EMPTY = "async () => (await (await import('/assets/v4/core/offline.js')).pending()).waiting === 0"

    def owned(self, volume, collection="principale"):
        return next(v for v in self.ids(collection) if v["id"] == volume)

    def missing(self, count=2):
        return [v["id"] for v in self.ids("principale") if v["state"] == "manquant"][:count]

    def test_an_undone_write_never_leaves(self):
        page = self.page
        first, second = self.missing()
        held, sent = [], []
        page.on("request", lambda r: sent.append(r.url) if r.url.endswith("/owned") else None)
        page.route("**/owned", lambda r: held.append(r) if first in r.request.url else r.continue_())
        self.assertTrue(page.evaluate(self.OWN, [first, True, None]))
        self.assertTrue(page.evaluate(self.OWN, [second, True, None]))
        page.evaluate(self.UNDO, [second, "principale"])  # la première est encore en route
        held[0].continue_()
        base.until(page, self.EMPTY)
        self.assertEqual([u for u in sent if second in u], [])
        self.assertEqual((self.owned(first)["state"], self.owned(second)["state"]), ("possede", "manquant"))
        page.evaluate(self.UNDO, [first, "principale"])
        self.assertEqual(self.owned(first)["state"], "manquant")

    def test_a_lost_answer_can_still_be_undone(self):
        page = self.page
        volume = next(v for v in self.ids("principale") if v["state"] == "possede")
        lost = []

        def lose(route):
            if lost:
                return route.continue_()
            lost.append(route.fetch())  # le serveur l'a faite, la page n'en sait rien
            return route.abort()
        page.route("**/owned", lose)
        self.assertTrue(page.evaluate(self.OWN, [volume["id"], False, None]))
        page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.replay())")
        base.until(page, self.EMPTY)
        self.assertNotEqual(self.owned(volume["id"])["state"], "possede")
        page.evaluate(self.UNDO, [volume["id"], "principale"])
        self.assertEqual((self.owned(volume["id"])["state"], self.owned(volume["id"])["acquired_at"]), ("possede", volume["acquired_at"]))

    def test_undo_stays_in_its_collection(self):
        page = self.page
        volume = self.missing(1)[0]
        self.assertFalse(page.evaluate(self.OWN, [volume, True, None]))
        self.chip("Bis").click()
        self.shown("Bis")
        with page.expect_request("**/api/owned/undo") as sent:
            page.evaluate(self.UNDO, [volume, "principale"])
        self.assertEqual(sent.value.headers[HEADER.lower()], "principale")
        self.assertEqual(self.owned(volume)["state"], "manquant")

    def test_one_broken_collection_does_not_hold_the_others(self):
        page = self.page
        mine, other = self.missing(1)[0], next(v["id"] for v in self.ids(self.second) if v["state"] == "manquant")
        broken = [True]
        page.route("**/owned", lambda r: r.fulfill(status=503, json={"detail": "Collection indisponible."}) if broken and other in r.request.url else r.continue_())
        self.assertTrue(page.evaluate(self.OWN, [other, True, self.second]))
        page.evaluate(self.OWN, [mine, True, None])
        page.wait_for_timeout(500)
        self.assertEqual((self.owned(mine)["state"], self.owned(other, self.second)["state"]), ("possede", "manquant"))
        broken.clear()
        page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.replay())")
        base.until(page, self.EMPTY)
        self.assertEqual(self.owned(other, self.second)["state"], "possede")
        self.api("PUT", f"/api/volumes/{mine}/owned", {"owned": False}, "principale")
        self.api("PUT", f"/api/volumes/{other}/owned", {"owned": False}, self.second)

    def test_the_sheet_works_without_network(self):
        page = self.page
        volume = next(v for v in self.ids("principale") if v["state"] == "manquant")
        series = next(e["series_id"] for e in self.api("GET", "/api/data", collection="principale")["editions"] if e["id"] == volume["edition_id"])
        self.go(f"serie/{series}/tome/{volume['id']}")
        button = page.get_by_role("button", name="Marquer possédé").first
        button.wait_for()
        self.context.set_offline(True)
        button.click()
        undo = page.locator(".toast").get_by_role("button", name="Annuler")
        undo.wait_for()  # réussite et « Annuler », pas une erreur
        undo.click()
        page.get_by_text("Action annulée").wait_for()
        self.assertEqual(page.evaluate("(id) => import('/assets/v4/core/store.js').then((m) => m.volume(id).state)", volume["id"]), "manquant")
        self.assertTrue(page.evaluate(self.EMPTY))
        self.context.set_offline(False)


class ClassInHeaderTests(CollectionsBase):
    def test_class_is_shown_discreetly(self):
        page = self.page
        page.locator(".chip-class").first.wait_for()
        name = page.locator(".chip-class").inner_text()
        for width, scheme in ((390, "light"), (768, "light"), (1440, "light"), (1440, "dark"), (1920, "light")):
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme=scheme)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            page.screenshot(path=str(base.SHOTS / f"classe-entete-{width}-{scheme}.png"))
        self.chip("Bis").click()
        self.shown("Bis")
        self.assertEqual(page.locator(".chip-class").count(), 1)  # la classe suit la collection ouverte
        self.chip("Toutes les collections").click()
        self.shown("Toutes les collections")
        self.assertEqual(page.locator(".chip-class").count(), 0)  # vue réunie : pas de personnage
        self.assertTrue(name)
        self.assertEqual(self.errors, [])

    def test_a_single_collection_gets_a_badge(self):
        page = self.page
        page.route("**/api/collections", lambda r: r.fulfill(json=[c for c in r.fetch().json() if c["id"] == "principale"]) if r.request.method == "GET" else r.continue_())
        self.reload()
        page.locator(".class-badge").wait_for()
        self.assertTrue(page.locator(".class-badge").inner_text().strip())
        self.assertEqual(page.locator(".class-badge").evaluate("(el) => getComputedStyle(el).textDecorationLine"), "none")
        page.screenshot(path=str(base.SHOTS / "classe-seule-1440.png"))
        page.set_viewport_size({"width": 390, "height": 844})  # téléphone : la place revient à la recherche, la classe est dans le menu
        self.assertFalse(page.locator(".class-badge").is_visible())


class LocalFirstTests(CollectionsBase):
    """Une écriture simple est enregistrée sur l'appareil, puis envoyée."""
    def test_nothing_new_is_not_a_failure(self):
        # Le serveur répond 304 : l'application se croyait hors ligne.
        page = self.page
        self.assertTrue(page.evaluate("import('/assets/v4/core/store.js').then((m) => m.load({ force: true })).then(() => true)"))
        page.wait_for_timeout(300)
        self.assertEqual(page.get_by_text("Hors ligne").count(), 0)

    WRITE = """([id, read]) => { const start = performance.now(); return import('/assets/v4/core/api.js').then((m) => m.send(`/api/volumes/${id}/read`, 'POST', { read }))
        .then((r) => [Boolean(r.queued), performance.now() - start]); }"""

    def state(self, volume, collection="principale"):
        return next(v for v in self.ids(collection) if v["id"] == volume)["read"]

    def test_a_slow_server_never_holds_the_screen(self):
        page, volume = self.page, self.ids("principale")[0]["id"]
        held = []
        page.route("**/read", lambda r: held.append(r))
        queued, spent = page.evaluate(self.WRITE, [volume, True])
        self.assertTrue(queued)
        self.assertLess(spent, 2500)
        self.assertTrue(page.evaluate("(id) => import('/assets/v4/core/store.js').then((m) => m.volume(id).read)", volume))
        page.evaluate("import('/assets/v4/core/store.js').then((m) => m.load({ force: true }))")  # le serveur ne l'a pas encore : l'écran garde le choix
        self.assertTrue(page.evaluate("(id) => import('/assets/v4/core/store.js').then((m) => m.volume(id).read)", volume))
        self.chip("Bis").click()  # le changement n'attend pas
        self.shown("Bis")
        held[0].continue_()
        page.wait_for_timeout(500)
        self.assertTrue(self.state(volume))
        self.api("POST", f"/api/volumes/{volume}/read", {"read": False}, "principale")

    def test_a_closed_tab_loses_nothing(self):
        page, volume = self.page, self.ids("principale")[0]["id"]
        page.route("**/read", lambda r: None)
        page.evaluate(self.WRITE, [volume, True])
        page.goto("about:blank")
        self.assertFalse(self.state(volume))
        page.unroute("**/read")
        page.goto("/")
        self.settle(page)
        base.until(page, "async () => (await (await import('/assets/v4/core/offline.js')).pending()).waiting === 0")
        self.assertTrue(self.state(volume))
        self.api("POST", f"/api/volumes/{volume}/read", {"read": False}, "principale")

    def test_a_refusal_puts_the_screen_back(self):
        page, volume = self.page, self.ids("principale")[0]["id"]
        page.route("**/read", lambda r: r.fulfill(status=422, json={"detail": "Refus fictif"}))
        said = page.evaluate("(id) => import('/assets/v4/core/api.js').then((m) => m.send(`/api/volumes/${id}/read`, 'POST', { read: true })).then(() => null, (e) => e.message)", volume)
        self.assertEqual(said, "Refus fictif")
        base.until(page, "(id) => import('/assets/v4/core/store.js').then((m) => !m.volume(id).read)", volume)
        self.assertEqual(page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.pending())"), {"waiting": 0, "refused": 0})

    def test_undo_before_and_after_sending(self):
        page = self.page
        volume = next(v for v in self.ids("principale") if v["state"] == "possede")["id"]
        own = """(id) => import('/assets/v4/core/api.js').then((m) => m.send(`/api/volumes/${id}/owned`, 'PUT', { owned: false }))
            .then((r) => { window.recu = r; return r.queued; })"""
        undo = "import('/assets/v4/core/undo.js').then((m) => m.undoOwned([window.recu]))"
        owned = lambda: next(v for v in self.ids("principale") if v["id"] == volume)  # noqa: E731
        before = owned()
        held = []
        page.route("**/owned", lambda r: held.append(r))
        self.assertTrue(page.evaluate(own, volume))
        held[0].continue_()  # envoyée après coup : la réponse du serveur sert encore à annuler
        base.until(page, "async () => (await (await import('/assets/v4/core/offline.js')).pending()).waiting === 0")
        self.assertNotEqual(owned()["state"], "possede")
        page.evaluate(undo)
        self.assertEqual((owned()["state"], owned()["acquired_at"]), ("possede", before["acquired_at"]))
        page.evaluate("import('/assets/v4/core/store.js').then((m) => m.refresh())")
        page.unroute("**/owned")
        self.context.set_offline(True)
        self.assertTrue(page.evaluate(own, volume))
        page.evaluate(undo)  # jamais partie : retirée de la file
        self.assertEqual(page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.pending())")["waiting"], 0)
        self.assertEqual(page.evaluate("(id) => import('/assets/v4/core/store.js').then((m) => m.volume(id).state)", volume), "possede")
        self.context.set_offline(False)


class TogetherTests(CollectionsBase):
    def test_write_from_the_overview_names_its_collection(self):
        page = self.page
        self.together()
        series = next(i for i in self.api("GET", "/api/ensemble/series")["items"] if [c["id"] for c in i["collections"]] == [self.second])
        self.go(f"serie/{series['id']}")
        first = page.get_by_role("button", name="Tome 1 : marquer lu dans Bis")
        self.assertEqual(first.inner_text(), "Marquer lu")  # une seule collection : rien à préciser
        with page.expect_request(lambda r: r.url.endswith("/read") and r.method == "POST") as sent:
            first.click()
        self.assertEqual(sent.value.headers[HEADER.lower()], self.second)
        page.locator(".toast", has_text="dans « Bis »").wait_for()
        self.assertTrue(self.ids(self.second)[0]["read"])
        page.get_by_role("button", name="Annuler").click()
        page.get_by_text("Action annulée").wait_for()
        self.assertFalse(self.ids(self.second)[0]["read"])

    def test_twins_and_double_purchases_are_asked(self):
        page = self.page
        twin = self.make(self.context, "Double", ("Conte du Lac", "1-3"))
        try:
            for c in (twin, self.second):
                self.api("PUT", f"/api/volumes/{self.ids(c)[0]['id']}/personal", {"paid_price": 7.5, "purchase_date": "2026-05-02"}, c)
            self.reload()  # la page apprend la nouvelle collection
            self.together()
            self.go("")
            card = page.get_by_test_id("rapprochements")
            card.get_by_role("heading", name="À vérifier (2)").wait_for()
            for width in (390, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                page.screenshot(path=str(base.SHOTS / f"rapprochements-{width}.png"), full_page=True)
            card.get_by_role("button", name="Réunir").click()
            card.get_by_role("heading", name="À vérifier (1)").wait_for()
            self.go("collection")
            page.get_by_role("link", name="Conte du Lac").last.click()
            page.get_by_role("button", name="Tome 1 : marquer lu dans Double").wait_for()
            self.assertEqual(page.get_by_role("button", name="Tome 1 : marquer lu dans Bis").inner_text(), "Marquer lu dans Bis")  # deux cibles : chacune nommée
            page.screenshot(path=str(base.SHOTS / "rapprochements-serie-1440.png"), full_page=True)
            self.go("")
            card.get_by_role("button", name="Retirer de Double").click()
            page.get_by_role("dialog").get_by_role("button", name="Retirer l'achat").click()
            card.get_by_text("Déjà décidé (1)").wait_for()
            self.assertEqual([self.api("GET", "/api/ledger", collection=c)["totals"]["paid"] for c in (twin, self.second)], [0, 7.5])
            card.get_by_text("Déjà décidé (1)").click()
            card.get_by_role("button", name="Revoir").click()
            card.get_by_role("heading", name="À vérifier (1)").wait_for()
        finally:
            self.activate("principale")
            self.api("PUT", f"/api/volumes/{self.ids(self.second)[0]['id']}/personal", {"paid_price": None}, self.second)
            self.api("POST", f"/api/collections/{twin}/archiver", {})
            self.api("DELETE", f"/api/collections/{twin}", {"name": "Double"})
        self.assertEqual(self.errors, [])

    def together(self, route=""):
        self.go(route)
        self.chip("Toutes les collections").click()
        self.shown("Toutes les collections")
        self.page.get_by_test_id("ensemble").wait_for()

    def test_summary_lists_and_one_click_back(self):
        page = self.page
        sent = []
        page.on("request", lambda r: sent.append((r.method, r.url, r.headers.get(HEADER.lower()))))
        self.together()
        metric = lambda key: page.locator(f"[data-metric={key}] .stat-value").inner_text()
        owned = len([v for v in self.ids("principale") if v["state"] == "possede"])
        self.assertEqual(metric("possessions"), str(owned + 2))
        page.get_by_label("Compter aussi").check(force=True)
        page.locator("[data-metric=possessions] .stat-value", has_text=str(owned + 5)).wait_for()
        page.get_by_label("Compter aussi").uncheck(force=True)
        self.go("collection")
        page.get_by_text("Conte du Lac").first.wait_for()
        page.get_by_text("Brume Céleste").first.wait_for()
        page.get_by_label("Collection", exact=True).select_option(self.second)
        page.get_by_text("1 série au total").wait_for()
        self.assertIn("dans=", page.url)
        page.get_by_role("button", name=re.compile("^Ouvrir Bis")).click()
        self.shown("Bis")
        self.assertIn("#/serie/", page.url)
        page.get_by_role("heading", name="Conte du Lac").first.wait_for()
        self.assertEqual([s for s in sent if s[0] != "GET" and not s[1].endswith("/activer")], [])
        self.assertFalse([s for s in sent if "tout" in (s[2] or "").lower() or "ensemble" in (s[2] or "")])
        self.assertEqual(self.errors, [])

    def test_no_write_can_leave_the_overview(self):
        page = self.page
        self.together("achats/budget")
        page.get_by_text("Cette page concerne une seule collection").wait_for()
        message = page.evaluate("""async (id) => { const { send } = await import('/assets/v4/core/api.js');
            try { await send(`/api/volumes/${id}/read`, 'POST', { read: true }); return 'parti'; } catch (e) { return e.message; } }""", self.ids("principale")[0]["id"])
        self.assertIn("Choisissez d'abord une collection", message)
        self.assertEqual(page.locator('#view [data-write=""]').count(), 0)
        page.locator("#view").get_by_role("button", name="Bis").click()  # la page demandée, dans la collection choisie
        self.shown("Bis")
        self.assertTrue(page.url.endswith("#/achats/budget"))

    def test_refresh_back_and_account_pages(self):
        page = self.page
        self.together()
        self.go("stats")
        page.locator("[data-metric=depenses]").wait_for()
        page.reload()
        page.locator("[data-metric=depenses]").wait_for()
        self.shown("Toutes les collections")
        self.go("profil")
        page.get_by_role("heading", name="Collections").first.wait_for()
        self.assertEqual(page.get_by_test_id("ensemble").count(), 0)
        page.go_back()
        page.locator("[data-metric=depenses]").wait_for()

    def test_offline_shows_the_last_figures_with_their_date(self):
        page = self.page
        self.together()
        page.locator("[data-metric=possessions]").wait_for()
        page.wait_for_timeout(300)
        page.route("**/api/**", lambda r: r.abort())
        self.go("collection")
        page.get_by_text("Vue d'ensemble indisponible").wait_for()
        self.go("")
        page.get_by_text("Hors ligne : chiffres du".replace(" :", "\u00a0:")).wait_for()
        page.locator("[data-metric=possessions]").wait_for()

    def test_every_section_fits_every_width(self):
        page = self.page
        series = self.api("GET", "/api/ensemble/series")["items"][0]["id"]
        self.together()
        for width in (390, 768, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                for route, name in (("", "accueil"), ("collection", "series"), (f"serie/{series}", "serie"), ("stats", "stats"), ("lecture", "lecture"), ("achats", "achats"), ("lecture/parcours", "choix")):
                    with self.subTest(width=width, route=name, scheme=scheme):
                        self.go(route)
                        page.locator("#view .skeleton").first.wait_for(state="detached")
                        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                        page.screenshot(path=str(base.SHOTS / f"ensemble-{name}-{width}-{scheme}.png"), full_page=True)
        self.assertEqual(self.errors, [])


class ClassTests(CollectionsBase):
    def test_reference_cases(self):
        cases = json.loads(REFERENCE.read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 139)
        found = self.page.evaluate(RULES + """ const rules = prepare(raw); if (rules.problems.length) throw new Error(rules.problems.join());
            return (cases) => cases; }""".replace("return (cases) => cases;", "window.regles = { rules, classify };") )
        self.assertIsNone(found)
        results = self.page.evaluate("""(cases) => cases.map(({ series }) => { const r = window.regles.classify(
            series.map((s) => ({ id: s.id, demographic: s.demographie, genres: s.genres.map((label) => ({ label })) })), window.regles.rules);
            return { base: r.base, archetype: r.archetype?.label ?? null, titre: r.title, bonus: r.bonus[0]?.title ?? null }; })""", cases)
        for case, result in zip(cases, results):
            wanted = {**case["attendu"]}
            if wanted["archetype"] in ("Égalité", "—"):  # repères du simulateur, pas des archétypes
                wanted["archetype"] = None
            with self.subTest(cas=case["cas"]):
                self.assertEqual(result, wanted)

    def test_matrices_can_fail_one_by_one(self):
        found = self.page.evaluate(RULES + """
            const action = raw.genres.genres.find((g) => g.genre === 'Action');
            const three = ['x', 'y', 'z'].map((id) => ({ id, demographic: 'shonen', genres: [{ id: action.id, label: 'libellé corrigé' }] }));
            const title = (patch, list = three) => { const r = classify(list, prepare({ ...raw, ...patch })); return r.available ? r.title : 'indisponible'; };
            const copy = (o) => structuredClone(o);
            const renamed = copy(raw.titles); renamed.classes.find((c) => c.id === action.archetype).titres.shonen = 'Autre titre';
            const heavy = copy(raw.genres); heavy.genres[0].poids = -1;
            const lost = copy(raw.genres); lost.genres[0].archetype = 'a99';
            const twice = copy(raw.genres); twice.genres.push(twice.genres[0]);
            const old = { ...raw.titles, version: 1 };
            const cats = raw.bonus.bonus[0].series.slice(0, 3).map((s) => ({ id: s.id, demographic: null, genres: [] }));
            const bonus = (list, patch = {}) => classify(list, prepare({ ...raw, ...patch })).bonus.length;
            return { normal: title({}), titre: title({ titles: renamed }), sansTitres: title({ titles: null }), sansGenres: title({ genres: null }), poids: title({ genres: heavy }),
                lien: title({ genres: lost }), double: title({ genres: twice }), version: title({ titles: old }), sansBases: title({ bases: null }), basesFausses: title({ bases: { version: 2, seuil: 0, bases: [] } }),
                sansBonus: title({ bonus: null }), manuelles: title({}, ['l1', 'l2', 'l3'].map((id) => ({ id: 'local-' + id, demographic: null, genres: [] }))),
                generique: title({}, three.map((s) => ({ ...s, demographic: 'autre' }))),
                chats: [bonus(cats), bonus([...cats, ...three.slice(0, 2)]), bonus([...cats, ...three]), bonus(cats.slice(0, 2)), bonus(cats, { bonus: null })] }; }""")
        self.assertEqual(found, {"normal": "Lame de l’aube", "titre": "Autre titre", "sansTitres": "Guerrier", "sansGenres": "Guerrier", "poids": "Guerrier", "lien": "Guerrier", "double": "Guerrier",
                                 "version": "Guerrier", "sansBases": "indisponible", "basesFausses": "indisponible", "sansBonus": "Lame de l’aube", "manuelles": "Aventurier", "generique": "Guerrier",
                                 "chats": [1, 1, 0, 0, 0]})  # 3/3, 3/5 = 60 %, 3/6, 2 séries, matrice absente

    def test_a_weight_changes_only_the_archetype(self):
        found = self.page.evaluate(RULES + """
            const a = raw.genres.genres.find((g) => g.poids > 0);
            const other = raw.genres.genres.find((g) => g.poids > 0 && g.archetype !== a.archetype);
            const list = ['x', 'y', 'z'].map((id) => ({ id, demographic: 'shonen', genres: [{ id: a.id }, { id: other.id }] }));
            const weigh = (first, second) => { const genres = structuredClone(raw.genres);
                genres.genres.find((g) => g.id === a.id).poids = first; genres.genres.find((g) => g.id === other.id).poids = second;
                const r = classify(list, prepare({ ...raw, genres })); return [r.base, r.archetype?.id ?? null, r.bonus.length]; };
            return { ids: [a.archetype, other.archetype], first: weigh(3, 1), second: weigh(1, 3), equal: weigh(1, 1) }; }""")
        first, second = found["ids"]
        self.assertEqual([found["first"], found["second"], found["equal"]], [["Guerrier", first, 0], ["Guerrier", second, 0], ["Guerrier", None, 0]])

    def test_classes_figures_and_navigation_ignore_each_other(self):
        """Une règle change, puis les statistiques tombent : chaque module garde ses résultats."""
        page = self.page
        for item in {e["series_id"] for e in self.api("GET", "/api/data")["editions"]}:
            self.api("PUT", f"/api/catalog/series/{item}", {"field": "demographic", "value": "shonen"})
        facts = """async () => { const at = (n) => import(`/assets/v4/core/${n}.js`);
            const [chars, mana, cols] = [await at('characters'), await at('mana'), await at('collections')];
            const { characters } = await chars.loadCharacters();
            return { classes: characters.map((c) => [c.id, c.class.title]), mana: mana.totals(), open: cols.currentCollection().id, roles: cols.collections().map((c) => [c.id, c.role]) }; }"""
        rename = """const real = window.fetch; window.fetch = async (url, ...rest) => { const answer = await real(url, ...rest);
            if (!String(url).endsWith('01-bases.json')) return answer;
            const raw = await answer.json(); raw.bases.find((b) => b.code === 'shonen').classe = 'Nom fictif'; return Response.json(raw); };"""
        broken = """const real = window.fetch; window.fetch = (url, ...rest) => (/\\/api\\/(ensemble|stats)/.test(String(url)) ? Promise.resolve(Response.json({ detail: 'Panne fictive' }, { status: 500 })) : real(url, ...rest));"""
        self.reload()
        before, figures = page.evaluate(facts), self.api("GET", "/api/ensemble")
        self.assertIn(["principale", "Guerrier"], before["classes"])

        page.add_init_script(f"if (sessionStorage.getItem('essai')) {{ {rename} }}")  # avant le démarrage : les règles y sont lues
        page.evaluate("sessionStorage.setItem('essai', '1')")
        page.reload()
        self.settle(page)
        changed = page.evaluate(facts)
        self.assertIn(["principale", "Nom fictif"], changed["classes"])
        self.assertEqual({k: v for k, v in changed.items() if k != "classes"}, {k: v for k, v in before.items() if k != "classes"})
        self.assertEqual(self.api("GET", "/api/ensemble"), figures)

        page.evaluate("sessionStorage.removeItem('essai')")
        page.reload()
        self.settle(page)
        page.evaluate(f"() => {{ {broken} }}")
        page.evaluate("location.hash = '#/stats'")
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate(facts), before)
        self.chip("Bis").click()
        self.shown("Bis")

    def test_a_card_for_each_collection(self):
        page = self.page
        for width in (390, 768, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                self.go("personnage")
                page.locator("#view [data-character]").first.wait_for()
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                page.screenshot(path=str(base.SHOTS / f"personnages-{width}-{scheme}.png"), full_page=True)
        cards = page.locator("#view [data-character]")
        self.assertEqual(cards.count(), 4)
        self.assertEqual(page.locator("#view [data-character=principale]").get_attribute("aria-current"), "true")
        self.assertIn("Aventurier", page.locator("#view [data-character=principale]").inner_text())  # trois séries manuelles sans genre ni démographie
        self.assertIn("Apprenti", page.locator(f"#view [data-character='{self.empty}']").inner_text())
        page.get_by_text("3 séries possédées, un vote chacune.").wait_for()
        page.locator(f"#view [data-character='{self.second}']").focus()
        page.keyboard.press("Enter")
        self.shown("Bis")
        page.locator(f"#view [data-character='{self.second}'][aria-current=true]").wait_for()
        self.assertTrue(page.url.endswith("#/personnage"))
        self.assertEqual(self.errors, [])

    def test_the_home_page_follows_the_collection(self):
        """Accueil : le personnage est celui de la collection affichée ; la rangée en change, et Paramètres ne la montre pas."""
        page = self.page
        for width in (360, 390, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.go("")
            widget = page.locator("[data-widget=mana]")
            widget.locator(".home-char[data-character=principale]").wait_for()
            self.assertLess(widget.bounding_box()["height"], 180 if width < 768 else 130)  # une bande, pas un panneau
            self.chip("Bis").click()
            self.shown("Bis")
            widget.locator(f".home-char[data-character='{self.second}']").wait_for()
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            self.chip("Ma collection").click()
            widget.locator(".home-char[data-character=principale]").wait_for()
            for route in ("parametres", "parametres/profil", "parametres/connecteurs"):
                self.go(route)
                page.locator("h1").wait_for()
                self.assertFalse(page.locator(".collection-row").is_visible(), route)
            page.locator(".collection-target", has_text="Ma collection").wait_for()  # la page dit laquelle elle règle
            self.go("collection")
            page.locator(".collection-row").wait_for()
        self.assertEqual(self.errors, [])

    def test_header_and_navigation_lead_to_the_character(self):
        page = self.page
        for width in (360, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.go("lecture/parcours")
            self.assertTrue(page.url.endswith("#/personnage/parcours"))  # ancienne adresse
            phone = width < 768
            self.assertEqual(page.locator("#character-link").is_visible(), phone)
            self.assertEqual(page.locator("header a[href='#/profil']").count(), 0)
            self.assertEqual(page.locator(".app-nav").get_by_role("link", name="Personnage").count(), 0 if phone else 1)
            for button in page.locator(".header-actions > :is(a, button)").filter(visible=True).all():
                self.assertGreaterEqual(min(button.bounding_box()[side] for side in ("width", "height")), 44 if phone else 40)
            search = page.locator("#global-search")
            self.assertGreaterEqual(search.bounding_box()["width"], 140)
            if phone:  # la saisie prend la largeur ; les icônes restent au bout de la touche Tab
                search.fill("lame")
                self.assertGreater(search.bounding_box()["width"], width - 100)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
                page.locator("#character-link").focus()
                self.assertGreaterEqual(page.locator("#character-link").bounding_box()["width"], 44)
                search.fill("")
                self.assertTrue(page.locator("#theme-btn").is_visible())
                self.assertLess(search.bounding_box()["width"], width - 100)

    def test_character_opens_even_without_figures_or_rules(self):
        page = self.page
        # Le service worker répond avant les routes simulées : la panne est posée dans la page.
        page.add_init_script("""if (!sessionStorage.getItem('gueri')) { const real = window.fetch; window.fetch = (url, ...rest) => (String(url).endsWith('01-bases.json') ? Promise.resolve(new Response('{}', { status: 500 })) : real(url, ...rest)); }""")
        self.go("personnage")
        page.reload()
        page.get_by_text("Classe indisponible").first.wait_for()
        self.assertEqual(page.locator(".chip-class").count(), 0)  # l'en-tête n'invente rien
        self.go("")
        page.locator("[data-widget=mana] [data-metric=home-level]").wait_for()  # sans titre, mais avec son niveau
        self.assertEqual(page.locator("[data-widget=mana] .home-char-title").count(), 0)
        page.evaluate("sessionStorage.setItem('gueri', '1')")
        page.reload()
        page.route("**/api/personnages", lambda r: r.fulfill(status=500, json={"detail": "Panne fictive"}))
        self.go("lecture")
        self.go("personnage")
        page.get_by_text("Personnage indisponible").wait_for()
        self.chip("Bis").click()
        self.shown("Bis")

    def test_offline_class_is_the_same(self):
        page = self.page
        self.go("personnage")
        card = page.locator("#view p.persona-title").first
        card.wait_for()
        title = card.inner_text()
        page.wait_for_timeout(300)
        page.route("**/api/**", lambda r: r.abort())
        self.go("")
        found = page.evaluate("import('/assets/v4/core/characters.js').then((m) => m.loadCharacters()).then(({ characters, at }) => [characters.find((c) => c.id === 'principale').class.title, characters.length, at > 0])")
        self.assertEqual(found, [title, 4, True])


if __name__ == "__main__":
    unittest.main()
