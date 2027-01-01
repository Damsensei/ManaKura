"""Personnage › Parcours : les étapes (core/journey.js, évalué dans la page), puis l'écran et sa fiche.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_parcours -v
"""
import unittest

from tests.e2e import test_e2e as base
from tests.e2e.test_v4_mana import H, MISSING, TODAY, ManaPage, edition, tome

HEADER = "X-ManaKura-Collection"
JOURNEY = """async ([list, today]) => {
  const main = new URL(document.querySelector('script[type=module][src*="v4/main.js"]').src);
  const { journey, way, began } = await import(new URL("core/journey.js", main));
  const editions = list.map(([e]) => e);
  const from = { editions, volumesOf: (id) => list.find(([e]) => e.id === id)[1] };
  return { lines: journey({ ...from, today, who: 'Kaede' }).map((l) => [l.day, l.text]), way: way(from), began: began(from) };
}"""


def series(name, volumes, status="terminee", last=3, **more):
    return [edition(status, len(volumes), last, series=name, **{"id": name, **more}), volumes]


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class JourneyTests(ManaPage):
    def test_steps(self):
        context, page, _, _ = self.open(390, 844)
        lines = lambda *found: [tuple(line) for line in page.evaluate(JOURNEY, [list(found), TODAY])["lines"]]
        no = {"read": False}
        try:
            whole = [tome(1, got="2025-01-01", read_at="2025-01-05"), tome(2, got="2025-02-01", read_at="2025-02-05"), tome(3, got="2025-03-01", read_at="2025-04-02")]
            texts = lambda *found: [t for _, t in lines(*found)]
            with self.subTest("terminée : expert"):
                self.assertEqual(lines(series("Akira", whole)), [
                    ("2025-04-02", "✦ Kaede est expert de la compétence Akira"), ("2025-03-01", "Kaede réunit tous les tomes parus d'Akira, jusqu'au tome 3"),
                    ("2025-02-05", "Akira passe au rang C"), ("2025-01-05", "Kaede lit son premier tome d'Akira"), ("2025-01-01", "Kaede emprunte la voie d'Akira")])
            with self.subTest("tout lu, série en cours : apprentissage"):
                self.assertEqual(lines(series("Lame", whole, "en_cours"))[0], ("2025-04-02", "Kaede est en apprentissage de la compétence Lame"))
            with self.subTest("nouveau tome paru : l'apprentissage reste à sa date"):
                more = series("Lame", [*whole, tome(4, out="2026-06-01", **MISSING)], "en_cours")
                self.assertEqual(lines(more)[0], ("2025-04-02", "Kaede est en apprentissage de la compétence Lame"))
                self.assertFalse([t for t in texts(more) if "réunit" in t])
            with self.subTest("apprentissage, puis expert quand le dernier tome est lu"):
                end = series("Lame", [*whole, tome(4, out="2026-06-01", got="2026-06-02", read_at="2026-06-09")], last=4)
                self.assertEqual([line for line in lines(end) if "compétence" in line[1]],
                                 [("2026-06-09", "✦ Kaede est expert de la compétence Lame"), ("2025-04-02", "Kaede est en apprentissage de la compétence Lame")])
            with self.subTest("lue avant d'être possédée : datée du dernier geste"):
                late = [*whole[:2], tome(3, got="2025-06-01", read_at="2025-04-02")]
                self.assertEqual(lines(series("Lame", late))[0], ("2025-06-01", "✦ Kaede est expert de la compétence Lame"))
            with self.subTest("date de lecture ancienne saisie aujourd'hui : le jour du geste, pas de rétrodatage"):
                old = [tome(n, got="2025-01-01", read_at="2019-08-01", noted=TODAY) for n in (1, 2, 3)]
                self.assertEqual([day for day, _ in lines(series("Lame", old))], [TODAY, "2025-01-01"])
            with self.subTest("retrait d'un tome"):
                self.assertEqual(texts(series("Lame", [*whole[:2], tome(3, state="manquant")])), ["Lame passe au rang C", "Kaede lit son premier tome de Lame", "Kaede emprunte la voie de Lame"])
            with self.subTest("édition courte"):
                short = [tome(1, got="2025-01-01", read_at="2025-02-01"), tome(2, got="2025-01-02", read=False)]
                self.assertEqual(texts(series("Duo", short, last=2)), ["Kaede lit son premier tome de Duo", "Kaede réunit tous les tomes parus de Duo, jusqu'au tome 2", "Kaede emprunte la voie de Duo"])
            with self.subTest("même jour : la plus importante seulement"):
                day = {"got": TODAY, "read_at": TODAY}
                self.assertEqual(lines(series("Lame", [tome(n, **day) for n in (1, 2, 3)])), [(TODAY, "✦ Kaede est expert de la compétence Lame")])
            with self.subTest("dates absentes : en bas, jamais inventées"):
                undated = series("Ancienne", [tome(n, got=None, read_at=None) for n in (1, 2, 3)])
                self.assertEqual(lines(undated), [("", "✦ Kaede est expert de la compétence Ancienne")])
                self.assertEqual(lines(undated, series("Akira", whole))[-1][0], "")
            with self.subTest("import massif : une seule ligne"):
                many = [series(f"Série {i}", [tome(1, got="2025-05-01T10:00:00", **no), tome(2, **MISSING), tome(3, **MISSING)]) for i in range(300)]
                many += [series("Lue", [tome(n, got="2025-05-01", read_at="2025-05-01") for n in (1, 2, 3)])]
                self.assertEqual(lines(*many), [("2025-05-01", "Kaede emprunte 301 nouvelles voies, dont 1 avec tous les tomes parus · ✦ expert de 1 compétence")])
            with self.subTest("lectures cochées en lot"):
                pair = [series(name, [tome(n, got=f"2025-01-0{i}", read_at="2025-07-01") for n in (1, 2, 3)]) for i, name in enumerate(("A", "B"), 1)]
                self.assertEqual(lines(*pair)[0], ("2025-07-01", "✦ Kaede est expert de 2 compétences"))
            with self.subTest("vide"):
                self.assertEqual(page.evaluate(JOURNEY, [[series("Rien", [tome(1, **MISSING)])], TODAY]), {"lines": [], "way": None, "began": None})
        finally:
            context.close()

    def test_way(self):
        context, page, _, _ = self.open(390, 844)
        found = lambda *list_: page.evaluate(JOURNEY, [list(list_), TODAY])
        try:
            read = lambda n: [tome(i + 1) for i in range(n)]
            unread = [tome(i + 1, read=False) for i in range(50)]
            for name, expected, *list_ in (
                ("plus de la moitié", "shonen", series("A", read(6), demographic="shonen"), series("B", read(5), demographic="seinen")),
                ("la moitié juste", None, series("A", read(6), demographic="shonen"), series("B", read(6), demographic="seinen")),
                ("moins de 10 lus", None, series("A", read(9), demographic="shonen")),
                ("autre", None, series("A", read(12), demographic="autre")),
                ("inconnue", None, series("A", read(12), demographic=None)),
                ("seuls les tomes lus comptent", "josei", series("A", read(10), demographic="josei"), series("B", unread, demographic="shonen")),
            ):
                with self.subTest(name):
                    self.assertEqual(found(*list_)["way"], expected)
            self.assertEqual(found(series("A", [tome(1, got=None), tome(2, got="2024-03-09"), tome(3, got="2025-01-01")]))["began"], "2024-03-09")
        finally:
            context.close()

    def test_screen(self):
        context, page, _, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        try:
            self.go(page, "personnage")
            page.get_by_test_id("apercu-parcours").locator(".journey-line").first.wait_for()
            page.get_by_role("link", name="Tout le parcours").click()
            self.settle(page)
            sheet = page.get_by_test_id("fiche-parcours")
            sheet.get_by_text("Voie libre").wait_for()
            stats = context.request.get("/api/reading").json()["stats"]
            self.assertIn(f"{stats['read_owned']} XP · Butin {stats['owned_volumes']} tomes", sheet.inner_text())
            self.assertIn("L'aventure a commencé en", sheet.inner_text())
            page.get_by_text("Le parcours est recalculé à chaque visite").wait_for()
            page.locator(".journey-line").first.wait_for()
            folded = page.locator(".journey-line details").first
            folded.locator("summary").click()
            folded.locator(".journey-names a").first.wait_for()
            for box in page.locator(".journey-line a, .journey-line summary").filter(visible=True).all():
                self.assertGreaterEqual(box.bounding_box()["height"], 44)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
            page.screenshot(path=str(base.SHOTS / "parcours-390.png"), full_page=True)

            # Partagée, puis archivée : la collection seule est nommée, et tout reste consultable.
            here = context.request.get("/api/collections").json()[0]
            self.assertFalse(here["shared"])
            made = context.request.post("/api/collections", headers=H, data={"name": "Salon"}).json()["id"]
            for title in ("Forge", "Brume"):
                context.request.post("/api/local/series/create", headers={**H, HEADER: made}, data={"title": title, "publisher": "Éditeur fictif", "released": 3, "total": 3, "owned": "1-3" if title == "Forge" else "", "status": "terminee"})
            self.assertTrue(context.request.post("/api/comptes", headers=H, data={"username": "invitee", "password": base.PASSWORD, "role": "viewer", "collections": [made]}).ok)
            for act in ("archiver", "activer"):
                done = context.request.post(f"/api/collections/{made}/{act}", headers=H, data={})
                self.assertTrue(done.ok, done.text())
            page.goto("about:blank")
            self.go(page, "lecture/parcours")  # ancienne adresse
            page.wait_for_url("**/#/personnage/parcours")
            sheet.get_by_text("Parcours de la collection").wait_for()
            sheet.get_by_text("Salon").wait_for()
            sheet.get_by_text("Au repos").wait_for()
            sheet.get_by_text("0 invocation · 1 chemin ouvert").wait_for()
            page.get_by_text("Le personnage réunit tous les tomes parus de Forge, jusqu'au tome 3").wait_for()
            self.assertNotIn("vous", page.locator("#view").inner_text().lower())
            page.screenshot(path=str(base.SHOTS / "parcours-partage-390.png"), full_page=True)
            self.assertEqual(errors, [])
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
