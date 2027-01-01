"""Personnage : niveau, caractéristiques et statut du mana (évalués dans la page), puis la fiche dans tous ses états.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_personnage -v
"""
import json
import unittest

from tests.e2e import test_e2e as base
from tests.e2e.test_v4_mana import H, ManaPage

HEADER = "X-ManaKura-Collection"
TRAITS = """async (series) => {
  const { classRules } = await import('/assets/v4/core/class-rules.js');
  const { prepareTraits, traits } = await import('/assets/v4/core/traits.js');
  const rules = await classRules();
  const raw = await (await fetch('/assets/v4/classes/05-caracteristiques.json')).json();
  const twice = structuredClone(raw); twice.caracteristiques[0].familles.push('Magie');
  const unknown = structuredClone(raw); unknown.caracteristiques[0].familles = ['Inconnue'];
  return { found: Object.fromEntries(traits(series, rules).map((t) => [t.id, t.value])), hint: traits(series, rules)[0].hint,
    refused: [null, { ...raw, version: 1 }, twice, unknown].map((m) => prepareTraits(m, rules)), none: traits(series, { ...rules, traits: null }) };
}"""


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class CharacterTests(ManaPage):
    def collection(self, context, name, *titles):
        made = context.request.post("/api/collections", headers=H, data={"name": name}).json()["id"]
        for title in titles:
            added = context.request.post("/api/local/series/create", headers={**H, HEADER: made}, data={"title": title, "publisher": "Éditeur fictif", "released": 3, "total": 3, "owned": "1-3", "status": "terminee"})
            self.assertTrue(added.ok, added.text())
        return made

    def test_rules(self):
        context, page, _, _ = self.open(390, 844)
        try:
            for xp, level, start, end in ((0, 1, 0, 5), (4, 1, 0, 5), (5, 2, 5, 15), (15, 3, 15, 30), (50, 5, 50, 75), (224, 9, 180, 225), (225, 10, 225, 275)):
                with self.subTest(xp=xp):
                    self.assertEqual(self.call(page, "level.levelOf", xp), {"level": level, "xp": xp, "from": start, "to": end, "left": end - xp})
            genre = lambda *labels: [{"label": label} for label in labels]
            # Combat (poids 2) et Comédie (poids 1) se partagent 9 tomes ; Magie en prend 4 ; rien de lu, rien de gagné.
            result = page.evaluate(TRAITS, [{"id": "a", "genres": genre("Combat", "Comédie"), "owned": 12, "read": 9}, {"id": "b", "genres": genre("Magie"), "owned": 4, "read": 4},
                                            {"id": "c", "genres": genre("Policier"), "owned": 7, "read": 0}, {"id": "d", "genres": genre("Aventure"), "owned": 5, "read": None}])
            self.assertEqual(result["found"], {"force": 6, "defense": 0, "coeur": 3, "magie": 4, "agilite": 5, "savoir": 0})
            self.assertEqual(result["hint"], "Combat")
            self.assertEqual(result["refused"], [None] * 4)
            self.assertEqual(result["none"], [])
            status = lambda **mana: self.call(page, "mana-status.manaStatus", mana)
            self.assertIsNone(self.call(page, "mana-status.manaStatus", None))
            free = status(spent=90, month=12, budget=None, left=None, unknown=0)
            self.assertEqual([free["title"], free["value"], free["max"]], ["Mana consommé", None, None])
            self.assertEqual(status(spent=0, month=0, budget=None, left=None, unknown=0)["text"], "Rien ce mois-ci")
            self.assertEqual([(s["title"], s["value"], s["max"], s["tone"]) for s in (status(month=0, budget=80, left=80), status(month=20, budget=80, left=60), status(month=70, budget=80, left=10), status(month=90, budget=80, left=-10))],
                             [("Mana plein", 80, 80, None), ("Mana disponible", 60, 80, None), ("Mana bas", 10, 80, None), ("Mana épuisé", 0, 80, "danger")])
        finally:
            context.close()

    def test_sheet_name_and_switch(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            here = context.request.get("/api/collections").json()[0]
            self.collection(context, "Salon", "Forge", "Brume")
            self.collection(context, "Étagère vide")
            _, volumes = self.make(context, "Lame de Givre", "1-3")
            self.read(context, volumes[0])
            page.reload()
            self.go(page, "personnage")
            sheet = page.get_by_test_id("fiche-personnage")
            sheet.get_by_role("heading", level=1, name=here["name"]).wait_for()
            read = context.request.get("/api/reading").json()["stats"]["read_owned"]
            page.get_by_test_id("xp").get_by_text(f"{read} XP", exact=True).wait_for()
            page.get_by_test_id("mana").wait_for()
            page.get_by_test_id("quetes").locator(".quest[data-state=a-portee]", has_text="Lame de Givre").get_by_text("Encore 2 tomes à lire").wait_for()
            page.get_by_test_id("pourquoi").get_by_text("un vote chacune").wait_for()

            # Le nom : au clavier, Échap renonce, Entrée enregistre ; un nom trop long ne se saisit pas.
            pencil = sheet.get_by_role("button", name="Donner un nom au personnage")
            pencil.click()
            field = sheet.get_by_label("Nom du personnage")
            field.fill("x" * 60)
            page.keyboard.press("Escape")
            self.assertTrue(pencil.evaluate("(el) => el === document.activeElement"))
            pencil.click()
            self.assertEqual(field.get_attribute("maxlength"), "40")
            field.fill("Kaede")
            page.keyboard.press("Enter")
            sheet.get_by_role("heading", level=1, name="Kaede").wait_for()
            sheet.locator(".persona-home", has_text=here["name"]).wait_for()
            self.assertEqual(context.request.get("/api/personnages").json()[0]["character"], "Kaede")
            sheet.get_by_role("button", name="Changer le nom du personnage").click()
            field.fill(" ")
            page.keyboard.press("Enter")
            sheet.get_by_role("heading", level=1, name=here["name"]).wait_for()

            for box in page.locator("#view button, #view .quest, #view .journey-line a").filter(visible=True).all():
                self.assertGreaterEqual(box.bounding_box()["height"], 44)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)

            # Un clic change de personnage ; le focus reste sur la rangée.
            page.locator(".roster-item", has_text="Salon").click()
            sheet.get_by_role("heading", level=1, name="Salon").wait_for()
            page.wait_for_function("document.activeElement?.matches('.roster-item[aria-current]')")
            self.assertEqual(page.locator(".roster-item[aria-current]").count(), 1)
            sheet.get_by_text("Apprenti", exact=True).wait_for()
            page.locator(".roster-item", has_text="Étagère vide").click()
            sheet.get_by_role("link", name="Ajouter une série").wait_for()
            self.assertEqual(page.get_by_test_id("xp").count(), 0)

            # Toutes les collections : la galerie, puis celui que l'on choisit.
            page.get_by_role("button", name="Toutes les collections").click()
            page.get_by_role("heading", level=1, name="Personnages").wait_for()
            self.assertEqual(sheet.count(), 0)
            page.locator(".persona-card", has_text="Salon").click()
            sheet.get_by_role("heading", level=1, name="Salon").wait_for()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_offline_rules_lost_and_server_error(self):
        context, page, _, _ = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.go(page, "personnage")
            sheet = page.get_by_test_id("fiche-personnage")
            mana = page.get_by_test_id("mana").inner_text()
            self.go(page, "lecture")
            page.route("**/api/personnages", lambda route: route.abort())
            self.go(page, "personnage")
            page.get_by_text("Hors ligne : mana et autres personnages").wait_for()
            self.assertEqual(page.get_by_test_id("mana").inner_text(), mana)
            page.unroute("**/api/personnages")
            page.route("**/api/personnages", lambda route: route.fulfill(status=500, body=json.dumps({"detail": "panne"}), content_type="application/json"))
            self.go(page, "lecture")
            self.go(page, "personnage")
            page.get_by_text("Personnage indisponible").wait_for()
            page.unroute("**/api/personnages")
            page.get_by_role("button", name="Réessayer").click()
            sheet.wait_for()
            # Dans la page : le service worker garde les matrices, une route de Playwright ne les verrait pas passer.
            page.add_init_script("const real = window.fetch; window.fetch = (url, ...rest) => (String(url).includes('/classes/') ? Promise.reject(new TypeError('matrice absente')) : real(url, ...rest));")
            page.goto("about:blank")
            self.go(page, "personnage")
            sheet.get_by_text("Classe indisponible").wait_for()
            page.get_by_test_id("xp").wait_for()
        finally:
            context.close()

    def test_viewer_sees_neither_reading_nor_spending(self):
        context, page, _, _ = self.open(390, 844)
        try:
            here = context.request.get("/api/collections").json()[0]["id"]
            made = context.request.post("/api/comptes", headers=H, data={"username": "visite", "password": base.PASSWORD, "role": "viewer", "collections": [here]})
            self.assertTrue(made.ok, made.text())
            context.request.post("/api/logout", headers=H, data={})
            self.assertTrue(context.request.post("/api/login", headers=H, data={"username": "visite", "password": base.PASSWORD}).ok)
            page.goto("about:blank")
            self.go(page, "personnage")
            page.get_by_test_id("fiche-personnage").wait_for()
            text = page.locator("#view").inner_text()
            for word in ("€", "XP", "Niveau", "Mana", "mana", "Quêtes", "Parcours", "Compétences", "tomes lus"):
                self.assertNotIn(word, text)
            self.assertEqual(page.get_by_role("button", name="nom au personnage").filter(visible=True).count(), 0)
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
