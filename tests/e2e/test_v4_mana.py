"""Mana, compétences, chemins : la règle (core/mana.js, évaluée dans la page), puis le widget, les messages et la fiche série.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_mana -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
TODAY = "2026-12-30"
CALL = """async ([name, ...args]) => {
  const main = new URL(document.querySelector('script[type=module][src*="v4/main.js"]').src);
  const module = await import(new URL(`core/${name.split('.')[0]}.js`, main));
  return module[name.split('.')[1]](...args) ?? null;
}"""


def edition(status="terminee", total=3, last=3, **more):
    return {"id": "e", "series_id": "s", "series": "Lame", "edition": "Édition simple", "status": status, "total": total, "last_number": last if status == "terminee" else None, **more}


def tome(number, state="possede", read=True, out="2024-01-01", got="2025-01-01", read_at="2025-02-01", **more):
    """Tome fictif : possédé et lu, sauf indication contraire."""
    return {"id": f"v{number}", "edition_id": "e", "number": number, "state": state, "read": read, "release_date": out, "release_known": True,
            "acquired_at": got if state == "possede" else None, "read_at": read_at if read else None, **more}


MISSING = {"state": "manquant", "read": False}


class ManaPage(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    def call(self, page, name, *args):
        return page.evaluate(CALL, [name, *args])

    def go(self, page, route):
        page.goto(f"/#/{route}")
        self.settle(page)

    def make(self, context, title, owned="", released=3, total=3, status="terminee"):
        """Série fictive. → (série, tomes triés)."""
        made = context.request.post("/api/local/series/create", headers=H, data={"title": title, "publisher": "Éditeur fictif", "released": released,
                                                                                "total": total, "owned": owned, "status": status})
        self.assertTrue(made.ok, made.text())
        volumes = [v for v in context.request.get("/api/data").json()["volumes"] if v["series"] == title]
        return made.json()["series_id"], sorted(volumes, key=lambda v: v["number"])

    def read(self, context, *volumes, value=True):
        for v in volumes:
            self.assertTrue(context.request.post(f"/api/volumes/{v['id']}/read", headers=H, data={"read": value}).ok)

    def said(self, page):
        toast = page.locator(".toast").last
        toast.wait_for()
        return toast.locator(".toast-msg").inner_text()


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ManaTests(ManaPage):
    def test_skill_states(self):
        context, page, _, _ = self.open(390, 844)
        try:
            full = [tome(1), tome(2), tome(3)]
            soon = tome(4, state="a_paraitre", read=False, out="2027-03-01")
            cases = {
                "aucun tome": (edition(), [], None),
                "rien de lu": (edition(), [tome(n, read=False) for n in (1, 2, 3)], None),
                "emprunté lu": (edition(), [tome(1, state="manquant"), tome(2, **MISSING)], None),
                "terminée, tout lu": (edition(), full, "acquise"),
                "en cours, tout lu": (edition("en_cours"), full, "a-jour"),
                "arrêtée": (edition("arret"), full, "a-jour"),
                "inachevée": (edition("inachevee"), full, "a-jour"),
                "terminée, un tome annoncé": (edition(total=4, last=4), [*full, soon], "a-jour"),
                "terminée, tomes inconnus": (edition(total=5, last=5), full, "a-jour"),
                "terminée, dernier numéro inconnu": (edition(last=None), full, "a-jour"),
                "tome pas à vendre": (edition(), [*full, tome(0, not_sold=True, **MISSING)], "acquise"),
                "tout possédé": (edition(), [tome(1), tome(2, read=False), tome(3, read=False)], "a-portee"),
                "il en manque": (edition(), [tome(1), tome(2, **MISSING), tome(3, **MISSING)], "apprentissage"),
                "tome paru depuis": (edition("en_cours"), [*full, tome(4, out="2026-06-01", **MISSING)], "amelioration"),
                "tome paru depuis, date de lecture inconnue": (edition("en_cours"), [*full[:2], tome(3, read_at=None), tome(4, out="2026-06-01", **MISSING)], "apprentissage"),
                "date de sortie inconnue": (edition("en_cours"), [*full, tome(4, out=None, state="manquant", read=False, release_known=False)], "apprentissage"),
            }
            for name, (e, volumes, expected) in cases.items():
                with self.subTest(name):
                    found = self.call(page, "mana.skill", e, volumes, TODAY)
                    self.assertEqual(found and found["state"], expected)
            self.assertEqual(self.call(page, "mana.skill", *cases["tout possédé"][:2], TODAY)["label"], "Compétence à portée · encore 2 tomes à lire")
            self.assertEqual(self.call(page, "mana.skill", *cases["il en manque"][:2], TODAY)["label"], "Compétence en apprentissage · 1 / 3")
            self.assertEqual(self.call(page, "mana.skill", *cases["tome paru depuis"][:2], TODAY)["label"], "Amélioration disponible · t. 4")
        finally:
            context.close()

    def test_what_a_gesture_brings(self):
        context, page, _, _ = self.open(390, 844)
        try:
            e = edition()
            unread = {"read": False}
            cases = {
                "un tome lu": ([tome(1, **unread), tome(2, **unread), tome(3, **unread)], [tome(1), tome(2, **unread), tome(3, **unread)], "✦ +1 mana"),
                "deux tomes lus": ([tome(1, **unread), tome(2, **unread), tome(3, **unread)], [tome(1), tome(2), tome(3, **unread)], "✦ +2 mana"),
                "relecture": ([tome(1), tome(2, **unread)], [tome(1, read_at=TODAY), tome(2, **unread)], ""),
                "emprunté lu": ([tome(1, **MISSING)], [tome(1, state="manquant")], ""),
                "dernier tome lu": ([tome(1), tome(2), tome(3, **unread)], [tome(1), tome(2), tome(3)], "✦ Compétence acquise : Lame"),
                "tome acheté": ([tome(1, **MISSING), tome(2, **MISSING)], [tome(1, **unread), tome(2, **MISSING)], "✦ Réserve de mana +1"),
                "déjà lu, puis possédé": ([tome(1), tome(2), tome(3, state="manquant")], [tome(1), tome(2), tome(3)], "✦ +1 mana"),
                "chemin ouvert": ([tome(1), tome(2), tome(3, **MISSING)], [tome(1), tome(2), tome(3, **unread)], "Le chemin de Lame est ouvert jusqu'au bout"),
                "vente d'un tome lu": ([tome(1), tome(2)], [tome(1), tome(2, state="manquant")], ""),
                "coffret, un tome déjà lu": ([tome(1, state="manquant"), tome(2, **MISSING), tome(3, **MISSING), tome(4, **MISSING)],
                                             [tome(1), tome(2, **unread), tome(3, **unread), tome(4, **MISSING)], "✦ Réserve de mana +2 · ✦ +1 mana"),
            }
            for name, (before, after, expected) in cases.items():
                with self.subTest(name):
                    self.assertEqual(self.call(page, "mana.gainText", [{"edition": e, "before": before, "after": after}], TODAY), expected)
            going = [{"edition": edition("en_cours", series="Akira"), "before": [tome(1), tome(2, **MISSING)], "after": [tome(1), tome(2, **unread)]}]
            self.assertEqual(self.call(page, "mana.gainText", going, TODAY), "Le chemin d'Akira est ouvert jusqu'au tome 2")
        finally:
            context.close()

    def test_widget_messages_and_badge(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            series, volumes = self.make(context, "Forge Lame", "1-2")
            self.read(context, next(v for v in context.request.get("/api/data").json()["volumes"] if v["series"] == "Brume Céleste" and v["number"] == 1))
            page.reload()
            self.go(page, "")
            page.get_by_role("button", name="Ajouter un widget").click()
            for name in ("Mana", "Continuer ma lecture"):
                page.get_by_role("button", name=f"Ajouter « {name} »").click()
            page.get_by_role("button", name="Terminé").click()
            widget = page.locator("[data-widget=mana]")
            figure = lambda: [int(n) for n in widget.locator("[data-metric=home-mana]").inner_text().split(" / ")]
            read, owned = figure()
            stats = context.request.get("/api/reading").json()["stats"]
            self.assertEqual((read, owned), (stats["read_owned"], stats["owned_volumes"]))
            self.assertNotIn("%", widget.inner_text())
            self.assertEqual(widget.locator(".mana-spark").get_attribute("aria-hidden"), "true")
            self.assertEqual(widget.get_by_role("meter").get_attribute("aria-label"), f"Mana : {read} sur {owned}")

            # Fiche : lire, posséder, terminer.
            self.go(page, f"serie/{series}/tome/{volumes[0]['id']}")
            self.assertEqual(page.locator(".serie-skill").count(), 0)
            page.get_by_role("button", name="Marquer lu", exact=True).click()
            self.assertEqual(self.said(page), "Tome 1 marqué lu. ✦ +1 mana")
            self.assertEqual(page.locator(".toast .mana-spark").last.get_attribute("aria-hidden"), "true")
            self.go(page, f"serie/{series}")
            page.locator("[data-skill=apprentissage]").get_by_text("Compétence en apprentissage · 1 / 3").wait_for()
            self.go(page, f"serie/{series}/tome/{volumes[2]['id']}")
            page.get_by_role("button", name="Marquer possédé", exact=True).click()
            page.get_by_text("Tome 3 marqué possédé. Le chemin de Forge Lame est ouvert jusqu'au bout").wait_for()
            page.locator(".toast").last.get_by_role("button", name="Annuler").click()
            page.get_by_text("Action annulée.").wait_for()
            context.request.put(f"/api/volumes/{volumes[2]['id']}/owned", headers=H, data={"owned": True})
            page.reload()
            self.go(page, f"serie/{series}/tome/{volumes[2]['id']}")
            page.get_by_role("button", name="Lu jusqu'ici (t.1 → 3)").click()
            page.get_by_text("2 tome(s) marqué(s) lu(s). ✦ Compétence acquise : Forge Lame").wait_for()
            self.go(page, f"serie/{series}")
            page.locator("[data-skill=acquise]").get_by_text("Compétence acquise").wait_for()
            page.screenshot(path=str(base.SHOTS / "mana-fiche-390.png"))

            self.go(page, "")
            widget.get_by_text("1 compétence acquise").wait_for()
            self.assertEqual(figure(), [read + 3, owned + 1])
            page.screenshot(path=str(base.SHOTS / "mana-accueil-390.png"))
            # Accueil : lire puis annuler, la jauge suit.
            page.locator("[data-widget=lecture]").get_by_role("button", name="Marquer").first.wait_for(state="attached")
            page.locator("[data-widget=lecture]").get_by_role("button", name="Marquer").first.click()
            page.get_by_text("✦ +1 mana").last.wait_for(state="attached")
            widget.get_by_text(f"{read + 4} / {owned + 1}").wait_for()
            page.locator(".toast").last.get_by_role("button", name="Annuler").click()
            widget.get_by_text(f"{read + 3} / {owned + 1}").wait_for()
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_buying_and_receiving(self):
        """Achat en mode magasin (panier, tome seul) et réception d'une commande : la réserve monte aussi."""
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            _, volumes = self.make(context, "Vent Écarlate", "", released=6, total=6)
            ids = [v["id"] for v in volumes]
            for v in volumes[:3]:
                body = {"kind": "volume", "ref_id": v["id"], "label": f"Vent Écarlate t.{v['number']}", "price": 7}
                made = context.request.post("/api/todos", headers=H, data=body)
                self.assertTrue(made.ok, made.text())
                rows = context.request.get("/api/todos").json()
                todo = next(r for r in (rows if isinstance(rows, list) else rows["items"]) if r["ref_id"] == v["id"])
                self.assertTrue(context.request.post(f"/api/todos/{todo['id']}/order", headers=H, data={"price": 7}).ok)
            page.reload()
            self.go(page, "achats")
            page.get_by_role("button", name="Reçu : Vent Écarlate t.1").or_(page.locator(".todo-list li", has_text="Vent Écarlate t.1").get_by_role("button", name="Reçu")).first.click()
            page.get_by_role("button", name="Marquer reçu").click()
            page.get_by_text("Reçu : ajouté à la collection. ✦ Réserve de mana +1").wait_for()
            page.get_by_role("button", name="Confirmer la réception").first.click()
            dialog = page.get_by_role("dialog", name="Confirmer la réception")
            for box in dialog.get_by_role("checkbox").all():
                box.set_checked("Vent Écarlate" in box.locator("xpath=ancestor::label").inner_text())
            page.get_by_role("button", name="Marquer reçu").click()
            page.get_by_text("2 articles reçus : ajoutés à la collection. ✦ Réserve de mana +2").wait_for()
            for number, expected in ((4, "✦ Réserve de mana +1"), (5, "✦ Réserve de mana +1"), (6, "Le chemin de Vent Écarlate est ouvert jusqu'au bout")):
                self.go(page, f"magasin?q=Vent Écarlate {number}")
                page.get_by_role("button", name="J'ai acheté", exact=True).click()
                page.get_by_role("button", name="Enregistrer l'achat").click()
                page.locator(".toast", has_text=f"Achat enregistré. {expected}").last.wait_for()
                self.go(page, "achats")
            owned = {v["id"] for v in context.request.get("/api/data").json()["volumes"] if v["state"] == "possede"}
            self.assertLessEqual(set(ids), owned)
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_batch_box_and_offline(self):
        context, page, _, _ = self.open(1280, 900)
        page.set_default_timeout(8000)
        try:
            series, volumes = self.make(context, "Horizon Rônin", "1", released=4, total=6, status="en_cours")
            made = context.request.post("/api/boxes", headers=H, data={"edition_id": volumes[0]["edition_id"], "title": "Coffret fictif", "numbers": "2-3", "owned": False})
            self.assertTrue(made.ok, made.text())
            page.reload()
            self.go(page, f"serie/{series}")
            page.locator(".edition-tools summary").first.click()
            page.get_by_role("button", name="J'ai ce coffret").click()
            page.get_by_text("2 tome(s) marqué(s) possédé(s). ✦ Réserve de mana +2").wait_for()
            page.get_by_label("Tomes (ex. 3-12, 15)").fill("4")
            page.get_by_role("button", name="Je les ai").click()
            page.get_by_text("Le chemin d'Horizon Rônin est ouvert jusqu'au tome 4").or_(page.get_by_text("Le chemin de Horizon Rônin est ouvert jusqu'au tome 4")).wait_for()
            # Hors ligne : même calcul, depuis le store.
            self.go(page, "lecture/a-commencer")
            context.set_offline(True)
            page.get_by_role("button", name="Lu : t.1, Horizon Rônin").click()
            page.get_by_text("tome 1 marqué lu. ✦ +1 mana").wait_for()
            context.set_offline(False)
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
