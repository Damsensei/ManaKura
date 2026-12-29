"""Lecture › Mon parcours : les étapes (core/journey.js, évalué dans la page), puis l'écran et sa fiche.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_parcours -v
"""
import unittest

from tests.e2e import test_e2e as base
from tests.e2e.test_v4_mana import H, MISSING, TODAY, ManaPage, edition, tome

HEADER = "X-MangaTrack-Collection"
JOURNEY = """async ([list, today, shared]) => {
  const main = new URL(document.querySelector('script[type=module][src*="v4/main.js"]').src);
  const { journey, way, began } = await import(new URL("core/journey.js", main));
  const editions = list.map(([e]) => e);
  const from = { editions, volumesOf: (id) => list.find(([e]) => e.id === id)[1] };
  return { lines: journey({ ...from, today, shared }).map((l) => [l.day, l.text]), way: way(from), began: began(from) };
}"""


def series(name, volumes, status="terminee", last=3, **more):
    return [edition(status, len(volumes), last, series=name, **{"id": name, **more}), volumes]


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class JourneyTests(ManaPage):
    def test_steps(self):
        context, page, _, _ = self.open(390, 844)
        lines = lambda *found, shared=False: [tuple(line) for line in page.evaluate(JOURNEY, [list(found), TODAY, shared])["lines"]]
        no = {"read": False}
        try:
            whole = [tome(1, got="2025-01-01", read_at="2025-01-05"), tome(2, got="2025-02-01", read_at="2025-02-05"), tome(3, got="2025-03-01", read_at="2025-04-02")]
            with self.subTest("terminée"):
                self.assertEqual(lines(series("Akira", whole)), [
                    ("2025-04-02", "✦ Vous avez appris la compétence Akira"), ("2025-03-01", "Le chemin d'Akira est ouvert jusqu'au bout"),
                    ("2025-02-05", "Votre technique s'affirme : Akira"), ("2025-01-05", "Vous débutez l'apprentissage d'Akira"), ("2025-01-01", "Un nouveau chemin s'ouvre : Akira")])
            with self.subTest("partagée : rien n'est attribué à une personne"):
                shared = lines(series("Akira", whole), shared=True)
                self.assertEqual(shared[0][1], "✦ Compétence apprise : Akira")
                self.assertFalse([text for _, text in shared if "ous" in text or "otre" in text])
            with self.subTest("lue avant d'être possédée : datée de la dernière condition"):
                late = [*whole[:2], tome(3, got="2025-06-01", read_at="2025-04-02")]
                self.assertEqual(lines(series("Lame", late))[0], ("2025-06-01", "✦ Vous avez appris la compétence Lame"))
            with self.subTest("en cours"):
                self.assertEqual(lines(series("Lame", whole, "en_cours"))[:2], [
                    ("2025-03-01", "Le chemin de Lame est ouvert jusqu'au tome 3"), ("2025-02-05", "Votre technique s'affirme : Lame")])
            with self.subTest("nouveau tome paru : le chemin n'est plus ouvert en entier"):
                texts = [t for _, t in lines(series("Lame", [*whole, tome(4, **MISSING)], "en_cours"))]
                self.assertFalse([t for t in texts if "est ouvert" in t])
            with self.subTest("vente"):
                sold = [*whole[:2], tome(3, state="manquant")]
                self.assertEqual([t for _, t in lines(series("Lame", sold))],
                                 ["Votre technique s'affirme : Lame", "Vous débutez l'apprentissage de Lame", "Un nouveau chemin s'ouvre : Lame"])
            with self.subTest("édition courte"):
                short = [tome(1, got="2025-01-01", read_at="2025-02-01"), tome(2, got="2025-01-02", read=False)]
                self.assertEqual([t for _, t in lines(series("Duo", short, last=2))],
                                 ["Vous débutez l'apprentissage de Duo", "Le chemin de Duo est ouvert jusqu'au bout", "Un nouveau chemin s'ouvre : Duo"])
            with self.subTest("même jour : la plus importante seulement"):
                day = {"got": TODAY, "read_at": TODAY}
                self.assertEqual(lines(series("Lame", [tome(n, **day) for n in (1, 2, 3)])), [(TODAY, "✦ Vous avez appris la compétence Lame")])
            with self.subTest("dates absentes : en bas, jamais inventées"):
                undated = series("Ancienne", [tome(n, got=None, read_at=None) for n in (1, 2, 3)])
                self.assertEqual(lines(undated), [("", "✦ Vous avez appris la compétence Ancienne")])
                self.assertEqual(lines(undated, series("Akira", whole))[-1][0], "")
                bought = series("Datée", [tome(n, got="2025-05-01", read_at=None) for n in (1, 2, 3)])
                self.assertEqual(lines(bought), [("2025-05-01", "Le chemin de Datée est ouvert jusqu'au bout"), ("", "✦ Vous avez appris la compétence Datée")])
            with self.subTest("import massif : une seule ligne"):
                many = [series(f"Série {i}", [tome(1, got="2025-05-01T10:00:00", **no), tome(2, **MISSING), tome(3, **MISSING)]) for i in range(300)]
                many += [series("Lue", [tome(n, got="2025-05-01", read_at="2025-05-01") for n in (1, 2, 3)])]
                self.assertEqual(lines(*many), [("2025-05-01", "301 nouveaux chemins s'ouvrent, dont 1 jusqu'au dernier tome paru · ✦ 1 compétence apprise")])
            with self.subTest("lectures cochées en lot"):
                pair = [series(name, [tome(n, got=f"2025-01-0{i}", read_at="2025-07-01") for n in (1, 2, 3)]) for i, name in enumerate(("A", "B"), 1)]
                self.assertEqual(lines(*pair)[0], ("2025-07-01", "✦ Vous avez appris 2 compétences"))
            with self.subTest("vide"):
                self.assertEqual(page.evaluate(JOURNEY, [[series("Rien", [tome(1, **MISSING)])], TODAY, False]), {"lines": [], "way": None, "began": None})
        finally:
            context.close()

    def test_way(self):
        context, page, _, _ = self.open(390, 844)
        found = lambda *list_: page.evaluate(JOURNEY, [list(list_), TODAY, False])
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
            self.go(page, "parametres/collections")
            page.locator("#view").get_by_role("link", name="Mon parcours").click()
            self.settle(page)
            sheet = page.get_by_test_id("fiche-parcours")
            sheet.get_by_text("Voie libre").wait_for()
            stats = context.request.get("/api/reading").json()["stats"]
            self.assertIn(f"Mana {stats['read_owned']} / {stats['owned_volumes']}", sheet.inner_text())
            self.assertIn("L'aventure a commencé en", sheet.inner_text())
            self.assertEqual(page.get_by_role("tab", name="Mon parcours").or_(page.get_by_role("link", name="Mon parcours")).count(), 1)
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
            self.assertTrue(context.request.post("/api/comptes", headers=H, data={"username": "invitee", "password": base.PASSWORD, "role": "membre"}).ok)
            shared = context.request.put(f"/api/collections/{made}/membres/invitee", headers=H, data={"role": "lecteur"})
            self.assertTrue(shared.ok, shared.text())
            for act in ("archiver", "activer"):
                done = context.request.post(f"/api/collections/{made}/{act}", headers=H, data={})
                self.assertTrue(done.ok, done.text())
            page.goto("about:blank")
            self.go(page, "lecture/parcours")
            sheet.get_by_text("Parcours de la collection").wait_for()
            sheet.get_by_text("Salon").wait_for()
            sheet.get_by_text("Au repos").wait_for()
            sheet.get_by_text("0 compétence · 1 chemin ouvert").wait_for()
            page.get_by_text("Le chemin de Forge est ouvert jusqu'au bout").wait_for()
            self.assertNotIn("vous", page.locator("#view").inner_text().lower())
            page.screenshot(path=str(base.SHOTS / "parcours-partage-390.png"), full_page=True)
            self.assertEqual(errors, [])
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
