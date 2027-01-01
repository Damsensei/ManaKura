"""Personnage : niveau, caractéristiques et statut du mana (évalués dans la page), puis la fiche dans tous ses états.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_personnage -v
"""
import json
import re
import unittest
from pathlib import Path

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
    def test_progression_examples(self):
        cases = json.loads((Path(__file__).parents[1] / "fixtures/progression.json").read_text(encoding="utf8"))["cas"]
        context, page, _, _ = self.open(390, 844)
        try:
            results = page.evaluate("""async cases => {
              const core = name => import('/assets/v4/core/' + name + '.js');
              const rules = await (await core('class-rules')).classRules();
              const { evaluate } = await core('progression');
              const { elements } = await core('powers');
              const { experience, levelOf } = await core('level');
              const { reserve } = await core('mana-status');
              const today = "2026-03-02";
              return cases.map(({entree:e}) => {
                const editions = Array.from({length:e.editions}, (_, i) => {
                  const genre = e.genres[i % e.genres.length];
                  return {id:String(i), series_id:String(i), series:String(i), kinds:genre ? [genre] : [], authors:genre ? [genre] : [],
                    total:e.parus_par_edition, last_number:e.statut === "terminée" ? e.parus_par_edition : null,
                    status:({"terminée":"terminee","arrêtée":"arret"})[e.statut] || "en_cours"};
                });
                const volumes = Array.from({length:e.parus_par_edition}, (_, i) => ({
                  number:i+1, state:i < e.possedes_par_edition ? "possede" : "absent", release_date:today,
                  read:i < e.lus_par_edition, read_on:today, read_at:today, imported_read:e.import_historique
                }));
                const known = elements(editions.map(s => ({id:s.id, genres:s.kinds.map(label => ({label}))})), rules);
                const result = evaluate({editions,volumesOf:()=>volumes,today,known}, rules.progress,
                  {awards:Object.fromEntries(e.deja_acquis.map(id => [id,today]))});
                const xp = experience(e.editions*e.possedes_par_edition,e.editions*e.lus_par_edition);
                const l = levelOf(xp,rules.progress);
                return {xp,niveau:l.level,ascendance:l.ascendance || 0,reserve:reserve(l.level),
                  rang:result.all[0]?.rank || null,hauts_faits:result.achievements.filter(a=>a.earned).map(a=>a.id)};
              });
            }""", cases)
            for case, actual in zip(cases, results, strict=True):
                with self.subTest(case["nom"]):
                    self.assertEqual(actual, {k: case["attendu"][k] for k in actual})
        finally:
            context.close()

    def collection(self, context, name, *titles):
        made = context.request.post("/api/collections", headers=H, data={"name": name}).json()["id"]
        for title in titles:
            added = context.request.post("/api/local/series/create", headers={**H, HEADER: made}, data={"title": title, "publisher": "Éditeur fictif", "released": 3, "total": 3, "owned": "1-3", "status": "terminee"})
            self.assertTrue(added.ok, added.text())
        return made

    def money(self, place):
        """Mots d'argent visibles : une fiche de personnage ne parle qu'en mana."""
        text = place.inner_text().lower()
        return [word for word in ("€", "eur", "budget", "prix", "dépens", "achat") if (re.search(r"\beur\b", text) if word == "eur" else word in text)]

    def test_the_exported_drawings_are_those_of_the_application(self):
        from tools import personnage as tool
        context, page, _, _ = self.open(390, 844)
        try:
            base_url = page.evaluate("location.origin")
            page.route("**/v4/**", lambda route: route.continue_(url=route.request.url.replace("/v4/", "/assets/v4/", 1)) if "/assets/" not in route.request.url else route.continue_())
            found = tool.drawings(page, base_url)
            kept = {p.stem: p.read_text(encoding="utf-8") for p in (tool.OUT / "illustrations").glob("*.svg")}
            self.assertEqual(found, kept, "Lancer : python tools/personnage.py --images")
        finally:
            context.close()

    def test_rules(self):
        context, page, _, _ = self.open(390, 844)
        try:
            for xp, level, start, end in ((0, 1, 0, 3), (3, 2, 3, 7), (7, 3, 7, 11), (50, 10, 49, 58), (2999, 99, 2943, 3000)):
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
            shown = lambda mana, level: self.call(page, "mana-status.manaStatus", mana, level)
            for old in (None, {"spent": 12.5, "month": 5, "budget": 80, "left": 75}):  # Viewer ; copie hors ligne de la 0.21.0
                self.assertIsNone(shown(old, 1))
            full = shown({"charge": 100, "gain": 5, "potions": 0}, 1)
            self.assertEqual([full["text"], full["value"], full["max"]], ["100 / 100", 100, 100])
            self.assertIn("Réserve pleine", full["note"])
            self.assertEqual(shown({"charge": 50, "gain": 5, "potions": 0}, 11)["text"], "100 / 200")
            self.assertIn("premier jour du mois", shown({"charge": 50, "gain": 5, "potions": 0}, 11)["note"])
            self.assertIn("2 potions ce mois-ci", shown({"charge": 50, "gain": 5, "potions": 2}, 1)["note"])
            history = {"history": [{"on": "2026-03-01", "potions": 1}, {"on": "2026-03-02", "potions": 2}, {"on": "2026-03-03", "potions": 9}]}
            self.assertEqual([line["text"] for line in self.call(page, "mana-status.potionLines", history, "Kaede")],
                             ["Kaede a pris 1 potion de mana", "Kaede a pris 2 potions de mana", "Kaede a pris Plus de 3 potions de mana"])
            for read, total, rank, coming in ((1, 12, "E", ["D", 1]), (3, 12, "C", ["B", 3]), (6, 12, "B", ["A", 5]), (11, 12, "A", ["S", 1]), (1, 2, "E", ["S", 1])):
                with self.subTest(read=read, total=total):
                    self.assertEqual(self.call(page, "mana.rankOf", read, total), rank)
                    self.assertEqual(list(self.call(page, "mana.nextRank", read, total, "S").values()), coming)
            spirit = lambda family: {"element": family and {"family": family}}
            team = lambda *families: self.call(page, "powers.team", [spirit(f) for f in families])
            self.assertEqual(team("Magie", "Combat", "Magie", None, "Magie", "Magie")["resonance"], {"family": "Magie", "size": 3})
            self.assertEqual(len(team(*["Magie"] * 7)["members"]), 5)
            self.assertIsNone(team("Magie", "Combat", "Magie", None)["resonance"])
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
            stats = context.request.get("/api/reading").json()["stats"]
            page.get_by_test_id("xp").get_by_text(f"{stats['owned_volumes'] + 2 * stats['read_owned']} XP", exact=True).wait_for()
            page.get_by_test_id("mana").wait_for()
            self.assertEqual(self.money(page.locator("#view")), [])
            team = page.get_by_test_id("pouvoirs")
            self.assertLessEqual(team.locator(".power").count(), 5)
            self.assertEqual(team.locator(".power .power-art .power-rank").count(), team.locator(".power").count())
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
            sheet.get_by_label("Style féminin").check()
            field.fill("Kaede")
            page.keyboard.press("Enter")
            sheet.get_by_role("heading", level=1, name="Kaede").wait_for()
            sheet.locator('.portrait--l img[src*="/feminin/"]').wait_for()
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
            page.get_by_test_id("xp").get_by_text("0 XP", exact=True).wait_for()

            # Toutes les collections : la galerie, puis celui que l'on choisit.
            page.get_by_role("button", name="Toutes les collections").click()
            page.get_by_role("heading", level=1, name="Personnages").wait_for()
            self.assertEqual(sheet.count(), 0)
            page.locator(".persona-card", has_text="Salon").click()
            sheet.get_by_role("heading", level=1, name="Salon").wait_for()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_a_potion_enters_the_journey(self):
        context, page, _, errors = self.open(390, 844)
        try:
            budget = context.request.get("/api/data").json()["settings"]["monthly_budget"]
            day = context.request.get("/api/data").json()["today"]
            self.assertTrue(context.request.put("/api/personnage", headers=H, data={"name": "Kaede"}).ok)
            context.request.put("/api/settings", headers=H, data={"monthly_budget": 40})
            self.assertTrue(context.request.post("/api/ledger", headers=H, data={"kind": "achat", "amount": 400, "booked_on": day, "label": "Fictif"}).ok)
            try:
                for path in ("personnage", "personnage/parcours"):
                    self.go(page, path)
                    page.locator(".journey-line[data-kind=potion]").first.get_by_text("Kaede utilise plusieurs potions pour accueillir ses nouveaux tomes.").wait_for()
                    self.assertEqual(self.money(page.locator("#view")), [])
                    page.screenshot(path=str(base.SHOTS / f"potion-{path.replace('/', '-')}-390.png"), full_page=True)
            finally:
                context.request.put("/api/settings", headers=H, data={"monthly_budget": budget})
                context.request.put("/api/personnage", headers=H, data={"name": None})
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
            for word in ("€", "XP", "Niveau", "Mana", "mana", "Quêtes", "Parcours", "Pouvoirs", "Sorts", "Techniques", "Compétences", "Rang", "potion", "tomes lus"):
                self.assertNotIn(word, text)
            self.assertEqual(page.get_by_role("button", name="nom au personnage").filter(visible=True).count(), 0)
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
