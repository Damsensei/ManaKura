"""Collection consultée par un Viewer, ou archivée, navigateur réel : aucune action refusée par le serveur n'est proposée, tout le
reste demeure (fiches, exports, aide, préférences, créateurs suivis). Serveur et données de tests/e2e/test_e2e.py.
Lancement : E2E=1 python -m unittest tests.e2e.test_v4_lecture_seule -v
"""
from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
HEADER = "X-ManaKura-Collection"
ARCHIVED = "Collection archivée : lecture seule. Restaurez-la pour la modifier."
BUTTONS = "#view button:not([disabled], [data-character]), #view [role=switch]"  # sans les boutons qui changent de collection


class ReadOnlyBrowserTests(base.BrowserTests):
    def api(self, context, method, path, data=None, collection=None):
        response = context.request.fetch(path, method=method, data=data, headers={**H, **({HEADER: collection} if collection else {})})
        self.assertTrue(response.ok, f"{method} {path} : {response.status} {response.text()}")
        return response.json() if response.text() else None

    def go(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)
        page.wait_for_timeout(300)

    def filled(self, context, name):
        """Collection avec deux séries, un achat à faire, une commande, un prêt et un double. → (collection, série, tomes)."""
        made = self.api(context, "POST", "/api/collections", {"name": name})["id"]
        for title, owned in ((f"Série {name}", "1-2"), (f"Suivie {name}", "")):
            self.api(context, "POST", "/api/local/series/create", {"title": title, "publisher": "Éditeur fictif", "authors": "Autrice Fictive",
                                                                   "released": 4, "total": 6, "owned": owned, "status": "en_cours"}, made)
        volumes = sorted((v for v in self.api(context, "GET", "/api/data", collection=made)["volumes"] if v["series"] == f"Série {name}"), key=lambda v: v["number"])
        series = next(e["series_id"] for e in self.api(context, "GET", "/api/data", collection=made)["editions"] if e["series"] == f"Série {name}")
        ids = [v["id"] for v in volumes]
        for number in (2, 3):
            self.api(context, "POST", "/api/todos", {"kind": "volume", "ref_id": ids[number], "label": f"Tome {number + 1}"}, made)
        todo = self.api(context, "GET", "/api/todos", collection=made)[0]
        self.api(context, "POST", f"/api/todos/{todo['id']}/order", {"price": 7, "shop": "Boutique fictive"}, made)
        self.api(context, "POST", "/api/loans", {"volume_ids": [ids[0]], "borrower": "Camille"}, made)
        self.api(context, "POST", "/api/copies", {"volume_id": ids[1], "condition": "bon"}, made)
        self.api(context, "PUT", "/api/catalog/volume/" + ids[0], {"field": "isbn", "value": "9782505000013"}, made)
        return made, series, ids

    def sweep(self, page, series, ids):
        """Ouvre les écrans, clique chaque bouton visible : aucun refus, aucune écriture proposée."""
        refused = []
        page.on("response", lambda r: refused.append(f"{r.status} {r.request.method} {r.url}")
                if r.status in (403, 423) and (r.request.method != "GET" or "/info" in r.url) else None)
        for route in ("", "collection", "lecture", "lecture/a-commencer", "lecture/historique", "lecture/parcours", "personnage", "collection/prets", "collection/doublons", "achats", "achats/envies", "achats/budget", "achats/plan",
                      f"serie/{series}", f"serie/{series}/infos", f"serie/{series}/tome/{ids[0]}", f"serie/{series}/tome/{ids[2]}", "magasin?q=9782505000013", "ajout",
                      "stats/lecture", "parametres/synchro", "parametres/apparence", "parametres/prix"):
            with self.subTest(route=route):
                self.go(page, route)
                here = page.url
                page.evaluate("document.querySelectorAll('#view details').forEach((d) => { d.open = true; })")
                self.assertEqual(page.locator('[data-write=""]').filter(visible=True).all_inner_texts(), [])
                buttons = page.locator(BUTTONS).filter(visible=True)
                for index in range(min(buttons.count(), 25)):
                    # Clic par le DOM : l'écran se redessine entre deux boutons, leur place compte moins que leur effet.
                    buttons.evaluate_all("(list, i) => { if (list[i] && !/Télécharger|Exporter/.test(list[i].textContent)) list[i].click(); }", index)
                    page.wait_for_timeout(80)
                    if page.locator("dialog[open], .menu").count():
                        self.assertEqual(page.locator('dialog [data-write=""], .menu [data-write=""]').filter(visible=True).count(), 0)
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(80)
                    if page.url != here:
                        self.go(page, route)
                self.assertEqual(refused, [])

    def test_a_viewer_sees_the_collection_and_nothing_else(self):
        """Partout la vitrine : ni prix, ni prêt, ni note, ni écran fermé, ni appel refusé par le serveur."""
        context, page, external, errors = self.open(1280, 900)
        page.set_default_timeout(8000)
        refused = []
        page.on("response", lambda r: refused.append(f"{r.status} {r.request.method} {r.url}") if r.status in (403, 404, 423) else None)
        try:
            shared, series, ids = self.filled(context, "partagée")
            self.api(context, "POST", "/api/comptes", {"username": "lectrice", "password": base.PASSWORD, "role": "viewer", "collections": [shared, "principale"]})
            self.assertTrue(context.request.post("/api/login", data={"username": "lectrice", "password": base.PASSWORD}, headers=H).ok)
            self.api(context, "POST", f"/api/collections/{shared}/activer", {})
            for width in (390, 768, 1440, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto("about:blank")
                for route in ("", "collection", "lecture", "achats/budget", "stats/finances", "magasin", "ajout", "createur/local:x", "collection/prets", "personnage", "personnage/parcours", "parametres", "parametres/prix", "profil"):
                    with self.subTest(width=width, route=route):
                        self.go(page, route)
                        text = page.locator("body").inner_text()
                        for forbidden in ("€", "XP", "Niveau", "Mana ", "Camille", "Boutique fictive", "Budget", "Prêté", "Ajouter"):
                            self.assertNotIn(forbidden, text)
                        self.assert_no_overflow(page, f"viewer {route} {width}")
                self.go(page, "collection")
                page.screenshot(path=str(base.SHOTS / f"vitrine-{width}.png"))
                page.locator(".vitrine-row", has_text="Série partagée").click()
                page.get_by_role("heading", name="Série partagée", level=1).wait_for()
                page.get_by_text("Manquants : 3, 4").wait_for()
                page.get_by_role("img", name="Tome 1 : possédé").wait_for()
                page.screenshot(path=str(base.SHOTS / f"vitrine-serie-{width}.png"), full_page=True)
            self.go(page, "collection")
            page.locator("#global-search").fill("suivie")
            base.until(page, "() => document.querySelectorAll('.vitrine-row').length === 1")
            self.assertEqual(page.locator("#search-results:visible").count(), 0)
            page.locator("#global-search").fill("9782505000013")  # code-barres saisi
            page.locator(".vitrine-row", has_text="Série partagée").wait_for()
            page.locator("#global-search").fill("")
            page.get_by_role("button", name="Avec des manquants").click()
            self.assertIn("manquants=1", page.url)
            page.locator(".collection-row").get_by_role("button", name="Ma collection").click()
            page.get_by_role("heading", name="Ma collection", level=1).wait_for()
            self.assertEqual((refused, external, errors), ([], [], []))
        finally:
            context.close()

    def test_an_archived_collection_is_read_until_restored(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            for name in ("Étagère du grand salon", "Étagère de la mezzanine"):  # la puce archivée commence hors de l'écran
                self.api(context, "POST", "/api/collections", {"name": name})
            old, series, ids = self.filled(context, "archivée")
            self.api(context, "POST", f"/api/collections/{old}/archiver", {})
            self.api(context, "POST", f"/api/collections/{old}/activer", {})
            page.goto("about:blank")
            self.go(page, "")
            self.assertEqual(page.locator(".readonly-banner").inner_text().replace("\u00a0", " "), ARCHIVED)
            for width in (360, 390):
                page.set_viewport_size({"width": width, "height": 844})
                for route in ("", "collection", "personnage"):
                    self.go(page, route)
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, f"{route} {width}")
            self.sweep(page, series, ids)
            self.api(context, "POST", f"/api/collections/{old}/restaurer", {})
            page.reload()
            self.go(page, f"serie/{series}")
            page.get_by_role("button", name="Favori").wait_for()
            self.assertFalse(page.locator(".readonly-banner").is_visible())
        finally:
            self.api(context, "POST", "/api/collections/principale/activer", {})
            context.close()

    def test_offline_banner_keeps_the_page_in_sight(self):
        context, page, _, _ = self.open(1440, 900)
        try:
            page.wait_for_timeout(1500)  # copie hors ligne enregistrée après le premier chargement
            context.set_offline(True)
            page.evaluate("async () => { await (await import('/assets/v4/core/store.js')).load({ force: true }).catch(() => {}); }")
            page.locator("#offline-banner").wait_for()
            self.assertLess(page.locator("#offline-banner").bounding_box()["height"], 80)
        finally:
            context.close()


def load_tests(loader, _tests, _pattern):
    names = [n for n in ReadOnlyBrowserTests.__dict__ if n.startswith("test_")]
    return loader.suiteClass(ReadOnlyBrowserTests(n) for n in names)


if __name__ == "__main__":
    base.unittest.main()
