"""Collections réelles et vente des doubles, dans le navigateur : partage, changement de collection, file hors
ligne rendue à sa collection d'origine, second scan, vente et annulation. Serveur et données de tests/e2e/test_e2e.py.
Lancement : E2E=1 python -m unittest tests.e2e.test_v4_ventes -v
"""
from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
HEADER = "X-ManaKura-Collection"


class SalesBrowserTests(base.BrowserTests):
    def go(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def api(self, context, method, path, data=None, collection=None):
        response = context.request.fetch(path, method=method, data=data, headers={**H, **({HEADER: collection} if collection else {})})
        self.assertTrue(response.ok, f"{method} {path} : {response.status} {response.text()}")
        return response.json()

    def series(self, context, title, collection=None, isbn=None):
        """Série de deux tomes possédés. → identifiants des tomes."""
        made = self.api(context, "POST", "/api/local/series/create", {"title": title, "publisher": "Éditeur fictif", "released": 2, "total": 2,
                                                                     "owned": "1-2", "status": "terminee"}, collection)
        volumes = [v for v in self.api(context, "GET", "/api/data", collection=collection)["volumes"] if v["series"] == title]
        if isbn:
            self.api(context, "PUT", f"/api/catalog/volume/{volumes[0]['id']}", {"field": "isbn", "value": isbn}, collection)
        self.assertTrue(made)
        return [v["id"] for v in sorted(volumes, key=lambda v: v["number"])]

    def collection(self, context, name):
        return self.api(context, "POST", "/api/collections", {"name": name})["id"]

    def leave_only_first(self, context):
        """Revenir à la première collection : les tests partagent le serveur."""
        self.api(context, "POST", "/api/collections/principale/activer", {})

    def act(self, page, row, action=None):
        """Ligne de Profil (collection, compte, profil) : ouvre ses réglages, puis l'action demandée. Renvoie le panneau."""
        page.locator(f"{row} .settings-open, {row} button.settings-link").first.click()
        sheet = page.locator("dialog.sheet")
        sheet.wait_for()
        if action:
            sheet.get_by_role("button", name=action).click()
        return sheet

    # ------------------------------------------------------------------ ventes
    def test_sell_a_double_then_cancel(self):
        for width, scheme in ((390, "light"), (1440, "dark")):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                page.emulate_media(color_scheme=scheme)
                try:
                    volume = self.series(context, f"Doubles {width}")[0]
                    for _ in range(2):
                        self.api(context, "POST", "/api/copies", {"volume_id": volume, "paid_price": 6, "condition": "bon"})
                    self.go(page, "collection/ventes?liste=doubles")
                    page.get_by_role("searchbox", name="Filtrer les exemplaires").fill(f"Doubles {width}")
                    rows = page.locator(".sale-row")
                    self.assertEqual(rows.count(), 2)
                    for box in rows.locator("input[type=checkbox]").all():
                        box.check()
                    page.get_by_role("group", name="Exemplaires sélectionnés").get_by_role("button", name="Mettre en vente…").click()
                    dialog = page.get_by_role("dialog", name="Mettre en vente")
                    dialog.get_by_label("Prix souhaité par exemplaire (€)").fill("5,50")
                    dialog.get_by_label("Canal").fill("Bourse")
                    dialog.get_by_role("button", name="Mettre en vente").click()
                    page.get_by_text("2 exemplaires en vente.").wait_for()
                    self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 3)  # toujours en stock
                    page.locator(".sale-row").first.get_by_role("button", name="Vendu…").click()
                    dialog = page.get_by_role("dialog", name="Exemplaire vendu")
                    dialog.get_by_text("2 exemplaires en stock après la vente").wait_for()
                    self.assertEqual(dialog.get_by_label("Prix de vente (€)").input_value(), "5,5")
                    dialog.get_by_label("Frais (€)").fill("1")
                    self.assert_no_overflow(page, "fenêtre de vente")
                    page.screenshot(path=str(base.SHOTS / f"ventes-{width}-fenetre.png"))
                    dialog.get_by_role("button", name="Enregistrer la vente").click()
                    page.get_by_text("Vente enregistrée").wait_for()
                    self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 2)
                    page.get_by_role("button", name="Vendus (").click()
                    self.settle(page)
                    self.assert_clean_view(page, f"ventes {width}")
                    page.screenshot(path=str(base.SHOTS / f"ventes-{width}-{scheme}.png"), full_page=True)
                    page.locator(".sale-row", has_text=f"Doubles {width}").get_by_role("button", name="Annuler la vente").click()
                    page.get_by_role("dialog", name="Annuler cette vente ?").get_by_role("button", name="Annuler la vente").click()
                    page.get_by_text("Vente annulée : 3 exemplaires en stock.").wait_for()
                    self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 3)
                finally:
                    context.close()
                self.assertEqual((external, errors), ([], []))

    def test_change_a_sale(self):
        for width, scheme in ((390, "dark"), (1440, "light")):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                page.emulate_media(color_scheme=scheme)
                try:
                    volume = self.series(context, f"Correction {width}")[0]
                    self.api(context, "POST", "/api/copies", {"volume_id": volume, "paid_price": 6})
                    uid = self.api(context, "GET", f"/api/volumes/{volume}/copies")["extra"][0]["uid"]
                    sale = self.api(context, "POST", "/api/ventes", {"request_id": f"correction-{width}", "items": [
                        {"copy": uid, "price": 10, "fees": 2, "sold_at": "2025-12-31", "channel": "Bourse"}]})["sales"][0]
                    self.go(page, "collection/ventes?liste=vendus")
                    row = page.locator(f"[data-sale='{sale['uid']}']")
                    row.get_by_role("button", name="Modifier la vente").click()
                    dialog = page.get_by_role("dialog", name="Modifier la vente")
                    dialog.get_by_text("Reste vendu").wait_for()
                    self.assertEqual([dialog.get_by_label(n).input_value() for n in ("Prix de vente (€)", "Frais (€)", "Date de vente", "Canal")],
                                     ["10", "2", "2025-12-31", "Bourse"])
                    dialog.get_by_label("Prix de vente (€)").fill("7,50")
                    dialog.get_by_label("Date de vente").fill("2026-02-03")
                    self.assert_no_overflow(page, "modifier la vente")
                    page.screenshot(path=str(base.SHOTS / f"vente-modifier-{width}-{scheme}.png"))
                    dialog.get_by_role("button", name="Enregistrer").click()
                    page.get_by_text("Vente modifiée").wait_for()
                    row.get_by_text("7,50").wait_for()
                    self.assert_clean_view(page, f"ventes modifiées {width}")
                    page.screenshot(path=str(base.SHOTS / f"vente-modifiee-{width}-{scheme}.png"), full_page=True)
                    # Changée ailleurs pendant la saisie : refus, puis la liste montre l'état actuel.
                    row.get_by_role("button", name="Modifier la vente").click()
                    now = {"price": 7.5, "fees": 2, "sold_at": "2026-02-03", "channel": "Bourse"}
                    self.api(context, "PATCH", f"/api/ventes/{sale['uid']}", {**now, "price": 4, "seen": now})
                    dialog.get_by_label("Prix de vente (€)").fill("9")
                    dialog.get_by_role("button", name="Enregistrer").click()
                    page.get_by_text("vient d'être modifiée ailleurs").first.wait_for()
                    dialog.get_by_role("button", name="Annuler").click()
                    row.get_by_text("4,00").wait_for()
                finally:
                    context.close()
                self.assertEqual((external, [e for e in errors if "409" not in str(e)]), ([], []))

    def test_delete_an_archived_collection(self):
        for width, scheme in ((390, "light"), (1440, "dark")):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                page.emulate_media(color_scheme=scheme)
                try:
                    name = f"À jeter {width}"
                    old = self.collection(context, name)
                    self.series(context, "Tome perdu", old)
                    zoe = self.member(context, "zoe")
                    self.api(context, "PUT", f"/api/collections/{old}/membres/{zoe}", {"role": "lecteur"})
                    self.api(context, "POST", f"/api/collections/{old}/activer", {})
                    page.goto("about:blank")
                    self.go(page, "profil")
                    line = f"[data-collection='{old}']"
                    sheet = self.act(page, line)
                    self.assertEqual(sheet.get_by_role("button", name="Supprimer").count(), 0)  # pas archivée
                    sheet.get_by_role("button", name="Archiver").click()
                    page.get_by_role("dialog").get_by_role("button", name="Archiver").click()
                    page.locator(line, has_text="Archivée").wait_for()
                    self.settle(page)
                    sheet = self.act(page, "[data-collection=principale]")
                    self.assertEqual(sheet.get_by_role("button", name="Supprimer").count(), 0)
                    page.keyboard.press("Escape")
                    sheet = self.act(page, line)
                    sheet.get_by_role("button", name="Restaurer").wait_for()
                    sheet.get_by_role("button", name="Supprimer").click()
                    dialog = page.get_by_role("dialog", name=f"Supprimer « {name} » ?")
                    dialog.get_by_text("2 tomes possédés").wait_for()
                    dialog.get_by_text("zoe (viewer)").wait_for()
                    self.assert_no_overflow(page, "supprimer une collection")
                    page.screenshot(path=str(base.SHOTS / f"collection-supprimer-{width}-{scheme}.png"))
                    with page.expect_download() as saved:
                        dialog.get_by_role("button", name="Télécharger d'abord une sauvegarde").click()
                    self.assertIn("manakura-collection-", saved.value.suggested_filename)
                    field = dialog.get_by_label("Nom de la collection, pour confirmer")
                    field.fill("autre")
                    dialog.get_by_role("button", name="Supprimer définitivement").click()
                    page.get_by_text("Le nom saisi n'est pas celui de la collection.").first.wait_for()
                    field.fill(name)
                    dialog.get_by_role("button", name="Supprimer définitivement").click()
                    dialog.wait_for(state="hidden")
                    self.settle(page)
                    self.assertNotIn(name, [c["name"] for c in self.api(context, "GET", "/api/collections")])
                    page.locator("[data-collection=principale]").wait_for()
                    self.assertEqual(page.locator(line).count(), 0)
                    self.assert_clean_view(page, f"collections {width}")
                finally:
                    self.leave_only_first(context)
                    context.close()
                self.assertEqual((external, [e for e in errors if "409" not in str(e)]), ([], []))

    def test_refused_sale_names_the_copy_and_keeps_the_dialog(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Refus Test")[0]
            self.api(context, "POST", "/api/copies", {"volume_id": volume})
            uid = self.api(context, "GET", f"/api/volumes/{volume}/copies")["extra"][0]["uid"]
            self.go(page, "collection/ventes?liste=doubles")
            page.locator(".sale-row", has_text="Refus Test").get_by_role("button", name="Mettre en vente…").wait_for()
            # Vendu entre-temps depuis un autre appareil.
            self.api(context, "POST", "/api/ventes", {"request_id": "autre-appareil", "items": [{"copy": uid, "price": 3}]})
            page.locator(".sale-row", has_text="Refus Test").get_by_role("button", name="Mettre en vente…").click()
            dialog = page.get_by_role("dialog", name="Mettre en vente")
            dialog.get_by_role("button", name="Mettre en vente").click()
            dialog.get_by_text("Refus Test t.1 — Exemplaire déjà vendu.").wait_for()
        finally:
            context.close()

    def test_unknown_price_and_repeated_request_say_what_happened(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Rejeu Test")[0]
            self.api(context, "POST", "/api/copies", {"volume_id": volume})
            self.go(page, "collection/ventes?liste=doubles")
            page.locator(".sale-row", has_text="Rejeu Test").get_by_role("button", name="Mettre en vente…").click()
            page.get_by_role("dialog", name="Mettre en vente").get_by_role("button", name="Mettre en vente").click()
            page.get_by_role("button", name="En vente (").click()
            page.locator(".sale-row", has_text="Rejeu Test").get_by_role("button", name="Vendu…").click()
            dialog = page.get_by_role("dialog", name="Exemplaire vendu")
            dialog.get_by_label("Prix de vente (€)").fill("")
            dialog.get_by_label("Frais (€)").fill("3")
            confirm = dialog.get_by_role("button", name="Enregistrer la vente")

            def lost(route):  # le serveur enregistre, la réponse n'arrive pas
                if route.request.method == "POST":
                    route.fetch()
                    route.abort()
                else:
                    route.continue_()
            page.route("**/api/ventes", lost)
            confirm.click()
            page.locator(".toast--error").first.wait_for()
            page.unroute("**/api/ventes")
            sale = next(s for s in self.api(context, "GET", "/api/ventes")["sales"] if s["series"] == "Rejeu Test")
            dialog.get_by_label("Prix de vente (€)").fill("8")  # contenu changé : refusé, la fenêtre reste
            confirm.click()
            page.get_by_text("Cette vente est déjà enregistrée avec un autre prix").first.wait_for()
            self.api(context, "POST", f"/api/ventes/{sale['uid']}/annuler", {})
            dialog.get_by_label("Prix de vente (€)").fill("")
            confirm.click()
            page.get_by_text("puis annulée : rien n'a été vendu de nouveau").wait_for()
            self.assertEqual(page.get_by_text("Vente enregistrée").count(), 0)
            page.locator(".sale-row", has_text="Rejeu Test").get_by_role("button", name="Vendu…").click()
            dialog.get_by_label("Prix de vente (€)").fill("")
            dialog.get_by_label("Frais (€)").fill("3")
            confirm.click()
            page.get_by_text("prix inconnu : aucune recette n'est comptée").wait_for()
            page.get_by_role("button", name="Vendus (").click()
            page.locator(".sale-row", has_text="Rejeu Test").get_by_text("prix inconnu · 3,00\u00a0€ de frais en dépense").first.wait_for()
            page.screenshot(path=str(base.SHOTS / "ventes-prix-inconnu-390.png"), full_page=True)
        finally:
            context.close()

    # ------------------------------------------------------------------ doublon au scan
    def test_owned_volume_offers_three_choices(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Scan Test", isbn="9782505000013")[0]
            self.go(page, "magasin?isbn=9782505000013")
            page.locator("[data-testid=deja-possede]", has_text="1 exemplaire").wait_for()
            answer = page.locator(".shop-answer")
            self.assertEqual([b.inner_text() for b in answer.locator(".btn-row .btn").all()], ["Voir le tome", "Ajouter un exemplaire", "Annuler"])
            self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 1)  # le scan n'ajoute rien
            answer.get_by_role("button", name="Ajouter un exemplaire").click()
            dialog = page.get_by_role("dialog", name="Exemplaire en plus — Scan Test t.1")
            dialog.get_by_text("Vous en avez déjà 1 exemplaire").wait_for()
            dialog.get_by_label("Prix payé (€)").fill("4")
            dialog.get_by_text("Acheté par erreur").click()
            dialog.get_by_role("button", name="Enregistrer l'achat").click()
            page.locator("[data-testid=deja-possede]", has_text="2 exemplaires").wait_for()
            copies = self.api(context, "GET", f"/api/volumes/{volume}/copies")
            self.assertEqual([(c["status"], c["paid_price"]) for c in copies["extra"]], [("a_vendre", 4)])
            page.get_by_role("searchbox", name="ISBN ou titre").fill("9782505000013")
            page.get_by_role("button", name="Chercher").click()
            answer.get_by_text("Second scan").wait_for()
            self.assert_clean_view(page, "doublon")
            page.screenshot(path=str(base.SHOTS / "doublon-390.png"), full_page=True)
            answer.get_by_role("button", name="Annuler").click()
            self.assertEqual(answer.inner_text(), "")
        finally:
            context.close()
        self.assertEqual((external, errors), ([], []))

    def test_inventory_second_scan_adds_nothing(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Inventaire Test", isbn="9782505000020")[0]
            self.go(page, "magasin")
            page.get_by_text("Inventaire", exact=True).click()
            field = page.get_by_role("searchbox", name="ISBN ou titre")
            for text in ("déjà possédé.", "second scan, rien d'ajouté."):
                field.fill("9782505000020")
                field.press("Enter")
                page.get_by_text(f"Inventaire Test — t. 1 : {text}").wait_for()
            self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 1)
            page.get_by_role("button", name="Ajouter un exemplaire de Inventaire Test — t. 1").click()
            page.get_by_text("exemplaire ajouté.").wait_for()
            self.assertEqual(self.api(context, "GET", f"/api/volumes/{volume}/copies")["count"], 2)
        finally:
            context.close()
        self.assertEqual(errors, [])

    # ------------------------------------------------------------------ collections
    def test_create_open_and_use_a_second_collection(self):
        for width in (390, 768, 1440):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                name = f"Collectors {width}"
                try:
                    self.go(page, "profil")
                    page.get_by_role("button", name="Nouvelle collection").click()
                    page.get_by_label("Nom de la collection").fill(name)
                    page.get_by_role("button", name="Créer la collection").click()
                    page.locator("[data-collection]", has_text=name).wait_for()
                    page.locator("[data-collection]", has_text=name).get_by_text("Affichée").wait_for()  # s'ouvre sans recharger la page
                    self.assertTrue(page.locator(".collection-row").is_hidden())  # jamais dans Paramètres
                    self.assert_clean_view(page, f"collections {width}")
                    page.screenshot(path=str(base.SHOTS / f"collections-{width}.png"), full_page=True)
                    self.settle(page)
                    self.go(page, "collection")
                    page.locator(".collection-row [aria-pressed=true]", has_text=name).wait_for()
                    self.assertEqual(page.get_by_text("Lame d'Encre").count(), 0)  # vide, et utilisable sans connecteur
                    self.go(page, "ajout")
                    self.assert_clean_view(page, f"ajout dans une collection vide {width}")
                    self.go(page, "magasin")
                    page.locator(".collection-target", has_text=name).first.wait_for()
                    made = next(c for c in self.api(context, "GET", "/api/collections") if c["name"] == name)
                    self.assertTrue(made["active"])
                    self.series(context, "Seulement ici", made["id"])
                    self.assertNotIn("Seulement ici", [v["series"] for v in self.api(context, "GET", "/api/data", collection="principale")["volumes"]])
                    self.go(page, "profil")
                    self.act(page, f"[data-collection='{made['id']}']", "Archiver")
                    page.get_by_role("dialog").get_by_role("button", name="Archiver").click()
                    page.locator("[data-collection=principale]", has_text="Affichée").wait_for()
                    page.locator("[data-collection]", has_text=name).get_by_text("Archivée").wait_for()
                finally:
                    self.leave_only_first(context)
                    context.close()
                self.assertEqual((external, errors), ([], []))

    def test_page_keeps_its_collection_when_another_tab_switches(self):
        context, page, _, errors = self.open(1440, 900)
        page.set_default_timeout(8000)
        try:
            other = self.collection(context, "Autre onglet")
            volume = self.series(context, "Onglet Test")[0]
            self.go(page, "stats")
            self.api(context, "POST", f"/api/collections/{other}/activer", {})
            page.evaluate("async (id) => { const api = await import('/assets/v4/core/api.js'); await api.send(`/api/volumes/${id}/read`, 'POST', { read: true }); }", volume)
            data = self.api(context, "GET", "/api/data", collection="principale")
            self.assertTrue(next(v for v in data["volumes"] if v["id"] == volume)["read"])
        finally:
            self.leave_only_first(context)
            context.close()
        self.assertEqual(errors, [])

    def test_offline_write_goes_back_to_its_collection(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(10000)
        try:
            other = self.collection(context, "File ailleurs")
            volume = self.series(context, "File Test")[0]
            page.reload()
            self.settle(page)
            page.evaluate("async () => { await navigator.serviceWorker.ready; }")
            page.reload()
            self.settle(page)
            page.wait_for_timeout(800)
            context.set_offline(True)
            page.evaluate("async (id) => { const api = await import('/assets/v4/core/api.js'); await api.send(`/api/volumes/${id}/read`, 'POST', { read: true }); }", volume)
            page.locator("#offline-banner", has_text="1 modification").wait_for()
            page.goto("about:blank")  # page fermée avant le retour du réseau : rien n'est encore parti
            context.set_offline(False)
            self.api(context, "POST", f"/api/collections/{other}/activer", {})
            page.goto("/")  # ouvre maintenant l'autre collection ; la modification attend toujours
            page.locator(".toast", has_text="hors ligne envoyée").wait_for()  # repart seule, vers sa collection
            data = self.api(context, "GET", "/api/data", collection="principale")
            self.assertTrue(next(v for v in data["volumes"] if v["id"] == volume)["read"])
            self.assertEqual(self.api(context, "GET", "/api/data", collection=other)["volumes"], [])
        finally:
            context.set_offline(False)
            self.leave_only_first(context)
            context.close()

    def test_password_reset_offers_to_revoke_other_accesses(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            made = self.api(context, "POST", "/api/comptes", {"username": "tom", "password": base.PASSWORD, "collections": ["principale"]})
            self.go(page, "profil")
            self.act(page, "[data-account=tom]", "Nouveau mot de passe")
            dialog = page.get_by_role("dialog", name="Mot de passe de tom")
            dialog.get_by_text("Sans cette case, ils restent ouverts").wait_for()
            self.assertFalse(dialog.get_by_label("Révoquer aussi ces accès").is_checked())
            dialog.get_by_label("Nouveau mot de passe").fill("un-autre-mot-de-passe")
            dialog.get_by_label("Révoquer aussi ces accès").check()
            self.assert_no_overflow(page, "mot de passe")
            page.screenshot(path=str(base.SHOTS / "revoquer-390.png"))
            dialog.get_by_role("button", name="Remplacer").click()
            page.get_by_text("Mot de passe remplacé. Aucun autre accès n'était ouvert.").wait_for()
            self.api(context, "PATCH", f"/api/comptes/{made['id']}", {"disabled": True})
        finally:
            context.close()
        self.assertEqual((external, errors), ([], []))

    def test_unavailable_collection_is_shown_and_left(self):
        """Collection affichée illisible (réponses simulées) : la liste reste ouverte et mène à une autre."""
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            other = self.collection(context, "Abîmée")
            found = [{**c, **({"unavailable": True, "volumes": None, "active": True} if c["id"] == other else {"active": False})}
                     for c in self.api(context, "GET", "/api/collections")]
            page.route("**/api/collections", lambda r: r.fulfill(json=found))
            first = [True]  # rien n'est lisible, puis la collection principale le redevient
            for path in ("status", "data", "todos"):
                page.route(f"**/api/{path}", lambda r: r.continue_() if r.request.headers.get("x-manakura-collection") == "principale" and not first
                           else r.fulfill(status=503, json={"detail": "Cette collection est illisible pour le moment."}))
            page.goto("/#/profil")
            page.reload()
            row = page.locator(f'[data-collection="{other}"]')
            row.get_by_text("Indisponible").wait_for()
            self.assertEqual(row.get_by_role("button", name="Ouvrir").count(), 0)
            page.screenshot(path=str(base.SHOTS / "indisponible-390.png"))
            # À l'écran, la dernière copie de l'appareil : elle porte son propre nom, pas celui de la collection illisible.
            page.locator("[data-collection=principale]").get_by_text("Affichée").wait_for()
            self.assertEqual(row.get_by_text("Affichée").count(), 0)
            # Sans copie : écran d'erreur, et la rangée, seule sortie même dans Paramètres, mène à une collection lisible.
            page.evaluate("import('/assets/v4/core/offline.js').then((m) => m.forgetSnapshot('principale'))")
            page.reload()
            page.get_by_text("Impossible de charger votre collection").wait_for()
            first.clear()
            page.locator(".collection-row .chip", has_text="Ma collection").click()
            page.locator("[data-collection=principale]").get_by_text("Affichée").wait_for()
        finally:
            page.unroute_all(behavior="ignoreErrors")
            self.api(context, "POST", f"/api/collections/{other}/archiver", {})
            self.leave_only_first(context)
            context.close()

    # ------------------------------------------------------------------ écritures en attente et changement de compte
    COUNT = """async (id) => new Promise((resolve) => { const o = indexedDB.open('manga-offline-' + id);
        o.onsuccess = () => { const t = o.result.transaction(['kv', 'queue', 'conflicts']); const out = {};
          for (const s of ['kv', 'queue', 'conflicts']) t.objectStore(s).count().onsuccess = (e) => { out[s] = e.target.result; };
          t.oncomplete = () => { o.result.close(); resolve(out); }; }; })"""

    def member(self, context, name):
        """Compte membre, avec le droit de modifier la collection principale. → identifiant."""
        found = next((a for a in self.api(context, "GET", "/api/comptes") if a["username"] == name), None)
        made = found or self.api(context, "POST", "/api/comptes", {"username": name, "password": base.PASSWORD, "collections": ["principale"]})
        self.api(context, "PUT", f"/api/collections/principale/membres/{made['id']}", {"role": "contributeur"})
        return made["id"]

    def sign_in(self, page, name):
        page.goto("/login")
        page.fill("input[name=username]", name)
        page.fill("input[name=password]", base.PASSWORD)
        page.click("button[type=submit]")
        page.wait_for_url("**/")
        self.settle(page)

    def show(self, page, collection):
        """Ouvre une collection dans cette page, comme le sélecteur."""
        page.evaluate("async (id) => { await (await import('/assets/v4/core/collections.js')).openCollection(id); }", collection)
        page.wait_for_timeout(300)
        self.settle(page)

    def write_offline(self, page, volume):
        page.context.set_offline(True)
        answer = page.evaluate("""async (id) => (await import('/assets/v4/core/api.js')).send(`/api/volumes/${id}/read`, 'POST', { read: true })""", volume)
        self.assertTrue(answer["queued"])  # la page reste hors ligne : la moindre réponse du serveur ferait partir la file

    def is_read(self, context, volume, collection="principale"):
        return next(v for v in self.api(context, "GET", "/api/data", collection=collection)["volumes"] if v["id"] == volume)["read"]

    def test_pending_writes_wait_for_their_author(self):
        """Deux comptes, hors ligne, changement sans déconnexion, retour."""
        context, page, external, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        sent = []
        page.on("request", lambda r: sent.append(r.url) if "/read" in r.url and r.method == "POST" else None)
        try:
            volume = self.series(context, "Attente Test")[0]
            self.member(context, "zoe")
            page.reload()
            self.settle(page)
            self.write_offline(page, volume)
            sent.clear()
            page.goto("about:blank")
            context.set_offline(False)
            self.assertTrue(context.request.post("/api/logout", headers=H).ok)  # session fermée ailleurs
            self.sign_in(page, "zoe")
            self.assertEqual(page.locator("#offline-banner:visible").count(), 0)  # rien d'admin n'est montré
            page.evaluate("async () => { await (await import('/assets/v4/core/offline.js')).replay(); }")
            self.assertEqual(sent, [])
            self.assertFalse(self.is_read(context, volume))
            self.assertEqual(page.evaluate(self.COUNT, "proprietaire"), {"kv": 0, "queue": 1, "conflicts": 0})  # lectures effacées, écriture gardée
            # Zoé se déconnecte : l'écriture d'admin reste.
            page.goto("/#/parametres/compte")
            page.get_by_role("button", name="Se déconnecter").click()
            page.wait_for_url("**/login")
            self.assertEqual(page.evaluate(self.COUNT, "proprietaire")["queue"], 1)
            self.sign_in(page, "admin")
            page.locator(".toast", has_text="hors ligne envoyée").wait_for()
            self.assertEqual(len(sent), 1)
            self.assertTrue(self.is_read(context, volume))
            self.assertEqual(page.evaluate(self.COUNT, "proprietaire")["queue"], 0)
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_open_tab_never_sends_under_another_account(self):
        """L'onglet d'admin est resté ouvert ; Zoé s'est connectée dans un autre. Même cookie, mauvais compte."""
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Onglet Test")[0]
            self.member(context, "zoe")
            page.reload()
            self.settle(page)
            self.write_offline(page, volume)
            self.assertTrue(context.request.post("/api/login", data={"username": "zoe", "password": base.PASSWORD}, headers=H).ok)
            context.set_offline(False)  # le retour du réseau relance l'envoi
            page.locator(".toast", has_text="restent en attente").first.wait_for()
            self.assertFalse(self.is_read(context, volume))
            self.assertEqual(page.evaluate(self.COUNT, "proprietaire")["queue"], 1)
        finally:
            context.close()

    def test_withdrawn_share_refuses_the_write_once(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        admin = self.browser.new_context(base_url=self.base)
        sent = []
        page.on("request", lambda r: sent.append(r.url) if "/read" in r.url and r.method == "POST" else None)
        try:
            self.assertTrue(admin.request.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H).ok)
            volume = self.series(admin, "Retrait Test")[0]
            zoe = self.member(admin, "zoe")
            self.sign_in(page, "zoe")
            self.show(page, "principale")
            self.write_offline(page, volume)
            sent.clear()
            spare = self.collection(admin, "Repli")
            self.api(admin, "PATCH", f"/api/comptes/{zoe}", {"collections": [spare]})  # il lui en reste une autre
            page.goto("about:blank")
            context.set_offline(False)
            page.goto("/")
            page.locator("#offline-banner", has_text="1 modification(s) refusée(s)").wait_for()
            shown = []
            page.once("dialog", lambda d: (shown.append(d.message), d.dismiss()))
            page.locator("#offline-banner").get_by_role("button", name="Voir le détail").click()
            self.assertIn("Lecture, le ", shown[0])
            self.assertIn("vous n'avez plus accès à cette collection", shown[0])
            page.reload()
            self.settle(page)
            page.wait_for_timeout(800)
            self.assertEqual(len(sent), 1)  # refusée une fois, jamais renvoyée
            self.assertEqual(page.evaluate(self.COUNT, zoe)["queue"], 0)
            self.assertFalse(self.is_read(admin, volume))
            self.api(admin, "DELETE", f"/api/collections/{spare}/membres/{zoe}")  # plus aucune : ni copie lisible, ni impasse
            page.reload()
            page.get_by_text("Aucune collection pour le moment").wait_for()
            self.assertNotIn("Retrait Test", page.locator("body").inner_text())
            page.get_by_role("button", name="Se déconnecter").click()
            page.get_by_role("dialog").get_by_role("button", name="Effacer").click()  # l'écriture refusée, gardée jusque-là
            page.locator("input[name=password]").wait_for()
        finally:
            admin.close()
            context.close()

    def test_logout_with_pending_writes_asks_first(self):
        for choice, label in (("keep", "Garder"), ("drop", "Effacer"), ("send", "Envoyer")):
            with self.subTest(choice):
                context, page, _, _ = self.open(390, 844)
                page.set_default_timeout(8000)
                try:
                    volume = self.series(context, f"Sortie {choice}")[0]
                    page.goto("/#/parametres/compte")
                    page.reload()
                    self.settle(page)
                    self.write_offline(page, volume)
                    page.get_by_role("button", name="Se déconnecter").click()
                    dialog = page.get_by_role("dialog", name="Modifications non enregistrées")
                    dialog.get_by_text("1 en attente d'envoi").wait_for()
                    self.assert_no_overflow(page, "déconnexion")
                    page.screenshot(path=str(base.SHOTS / "deconnexion-attente-390.png"))
                    if choice == "keep":  # fermer la fenêtre ne déconnecte pas
                        dialog.get_by_role("button", name="Fermer").click()
                        page.wait_for_timeout(300)
                        self.assertTrue(context.request.get("/api/status").ok)
                        page.get_by_role("button", name="Se déconnecter").click()
                    if choice != "send":  # sinon la file part dès le retour du réseau, avant le choix
                        page.route("**/api/volumes/*/read", lambda r: r.abort())
                    context.set_offline(False)
                    dialog.get_by_role("button", name=label, exact=True).click()
                    # Pas wait_for_url : une lecture en cours reçoit 401 et redemande la même page, ce qui annule la première navigation.
                    # Formulaire précisé : la rubrique quittée contient elle aussi un champ « password » (nouveau compte).
                    page.locator("#login-form input[name=password]").wait_for()
                    names = page.evaluate("async () => (await indexedDB.databases()).map((d) => d.name)")
                    self.assertEqual("manga-offline-proprietaire" in names, choice == "keep")
                    page.unroute("**/api/volumes/*/read")
                    self.sign_in(page, "admin")
                    if choice == "keep":
                        page.locator(".toast", has_text="hors ligne envoyée").wait_for()
                    self.assertEqual(self.is_read(context, volume), choice != "drop")
                finally:
                    context.close()

    def test_base_named_after_the_account_is_taken_over(self):
        """Version précédente : base au nom du compte, avec une écriture en attente."""
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            volume = self.series(context, "Reprise Test")[0]
            page.goto("/login")
            page.evaluate("""(path) => new Promise((resolve) => { const o = indexedDB.open('manga-offline-admin', 1);
                o.onupgradeneeded = () => { o.result.createObjectStore('kv');
                  for (const s of ['queue', 'conflicts']) o.result.createObjectStore(s, { keyPath: 'id', autoIncrement: true }); };
                o.onsuccess = () => { const t = o.result.transaction('queue', 'readwrite');
                  t.objectStore('queue').add({ path, method: 'POST', body: { read: true }, at: Date.now() });
                  t.oncomplete = () => { o.result.close(); localStorage.setItem('manga-offline-user', 'admin'); resolve(); }; }; })""",
                          f"/api/volumes/{volume}/read")
            page.goto("/")
            page.locator(".toast", has_text="hors ligne envoyée").wait_for()
            self.assertTrue(self.is_read(context, volume))
            self.assertNotIn("manga-offline-admin", page.evaluate("async () => (await indexedDB.databases()).map((d) => d.name)"))
        finally:
            context.close()

    def test_another_account_leaves_no_trace(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.go(page, "profil")
            page.get_by_role("button", name="Ajouter un compte").click()
            page.get_by_label("Nom de connexion").fill("lea")
            page.get_by_label("Mot de passe provisoire").fill(base.PASSWORD)
            page.get_by_label("Rôle").select_option("viewer")
            page.get_by_test_id("collections-du-compte").get_by_label("Ma collection").check()
            page.get_by_role("button", name="Créer le compte").click()
            page.locator("[data-account=lea]").wait_for()
            self.assert_no_overflow(page, "comptes")
            base.until(page, "async () => (await indexedDB.databases()).some((d) => d.name === 'manga-offline-proprietaire')")
            # Session remplacée dans le même navigateur, sans déconnexion.
            assert context.request.post("/api/login", data={"username": "lea", "password": base.PASSWORD}, headers=H).ok
            page.goto("about:blank")
            page.goto("/")
            self.settle(page)
            names = page.evaluate("async () => (await indexedDB.databases()).map((d) => d.name)")
            self.assertNotIn("manga-offline-proprietaire", names)  # rien en attente : la base entière disparaît
            self.assertEqual(len([n for n in names if n.startswith("manga-offline-")]), 1)
            base.until(page, "async () => (await import('/assets/v4/core/store.js')).status()?.collection?.id === 'principale'")
            self.go(page, "collection/ventes?liste=doubles")
            page.locator(".vitrine-list").wait_for()  # un Viewer n'atteint pas les ventes
            self.assertEqual(page.get_by_role("button", name="Vendu…").count(), 0)
            self.go(page, "profil")
            self.assertEqual(page.get_by_role("heading", name="Accès et partage").count(), 0)
        finally:
            context.close()
        self.assertEqual((external, errors), ([], []))


def load_tests(loader, tests, pattern):
    """Seulement les parcours d'ici : ceux de la classe de base ont leur propre module."""
    suite = base.unittest.TestSuite()
    for name in loader.getTestCaseNames(SalesBrowserTests):
        if name in SalesBrowserTests.__dict__:
            suite.addTest(SalesBrowserTests(name))
    return suite


if __name__ == "__main__":
    base.unittest.main()
