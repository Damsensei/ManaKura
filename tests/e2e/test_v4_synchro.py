"""Paramètres › Synchronisation côté serveur (navigateur réel) : télécharger l'application, associer un
téléphone avec le code affiché, le voir dans la liste, le révoquer.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_synchro -v
Captures : tests/e2e/screenshots/apres/synchro/ (390 et 1440 px)."""
import unittest

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "synchro"
H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ServerSyncScreenTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def test_pair_with_the_displayed_code_then_revoke(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width in (390, 1440):
            with self.subTest(width=width):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                try:
                    page.goto("/#/parametres/synchro")
                    self.settle(page)
                    self.assertIn("Aucun appareil associé", page.inner_text("#view"))
                    self.assertEqual(page.get_by_role("link", name="Télécharger").get_attribute("href"), "/telecharger/ManaKura.apk")
                    page.get_by_role("button", name="Associer un appareil").click()
                    code = page.locator(".pair-code").inner_text()
                    self.assertIn(self.base, page.inner_text("#view"))
                    page.screenshot(path=str(SHOTS / f"code-{width}.png"), full_page=True)
                    answer = context.request.post("/api/appareils/associer", headers=H, data={"code": code, "name": "Téléphone d'essai"})
                    self.assertEqual(answer.status, 201, answer.text())
                    page.reload()
                    self.settle(page)
                    row = page.locator(".list-row", has_text="Téléphone d'essai")
                    row.wait_for()
                    self.assert_clean_view(page, f"synchro {width}")
                    self.assert_no_overflow(page, f"synchro {width}")
                    row.get_by_role("button", name="Révoquer").click()
                    page.locator("dialog").get_by_role("button", name="Révoquer").click()
                    page.get_by_text("Aucun appareil associé").wait_for()
                finally:
                    context.close()
                self.assertEqual(external, [])
                self.assertEqual([e for e in errors if "favicon" not in e], [])

    def test_choose_manakura_fr_or_a_server_then_what_to_synchronise(self):
        """Serveur relié à un autre : réponses de l'autre serveur simulées (l'échange réel : tests/test_link_compte.py)."""
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width, scheme in ((390, "light"), (768, "dark"), (1440, "light"), (1920, "dark")):
            with self.subTest(width=width, scheme=scheme):
                context, page, external, errors = self.open(width, 900)
                page.set_default_timeout(8000)
                sent = {}

                def reply(name, body):
                    def handle(route):
                        sent[name] = route.request.post_data_json
                        route.fulfill(json=body)
                    page.route(f"**/api/liaison/{name}", handle)
                here = next(c for c in context.request.get("/api/collections").json() if c["active"])
                reply("verifier", {"origin": "https://app.manakura.fr", "version": "0.23.0", "fingerprint": None})
                reply("connexion", {"account": "camille", "origin": "https://app.manakura.fr", "can_create": True,
                                    "collections": [{"id": "c1", "name": "Salon", "role": "proprietaire", "here": None}],
                                    "local": {"id": here["id"], "name": here["name"], "linked": False, "empty": False}})
                reply("rattacher", {"collection": here["id"]})
                try:
                    page.emulate_media(color_scheme=scheme)
                    page.goto("/#/parametres/synchro")
                    page.reload()
                    self.settle(page)
                    page.locator("[data-choice=serveur] button").click()
                    page.get_by_label("Adresse du serveur").wait_for()
                    self.assertEqual(sent, {})  # aucune demande avant le choix
                    page.locator("[data-choice=hub] button").click()
                    page.get_by_role("heading", name="Se connecter à ManaKura.fr").wait_for()
                    self.assertEqual(page.get_by_label("Adresse du serveur").count(), 0)
                    self.assertEqual(sent, {"verifier": {"url": "https://app.manakura.fr"}})
                    self.assert_no_overflow(page, f"choix {width}")
                    page.screenshot(path=str(SHOTS / f"choix-{width}-{scheme}.png"), full_page=True)
                    page.get_by_label("Nom de connexion").fill("camille")
                    page.get_by_label("Mot de passe", exact=True).fill("mot-de-passe-fictif")
                    page.get_by_role("button", name="Continuer").click()
                    page.get_by_role("heading", name="Connecté à ManaKura.fr : camille").wait_for()
                    fate = page.locator("select[name=here]")
                    self.assertEqual(fate.input_value(), "creer")
                    fate.select_option("c1")
                    self.assertTrue(page.locator("input[name=receive]").is_disabled())  # réunie : pas reçue une seconde fois
                    self.assert_no_overflow(page, f"collections {width}")
                    self.assert_clean_view(page, f"collections {width}")
                    page.screenshot(path=str(SHOTS / f"collections-{width}-{scheme}.png"), full_page=True)
                    page.get_by_role("button", name="Synchroniser", exact=True).click()
                    page.get_by_text("premier échange en cours").wait_for()
                    self.assertEqual((sent["rattacher"]["here"], sent["rattacher"]["receive"]), ("c1", []))
                    self.assertNotIn("mot-de-passe-fictif", page.content())
                finally:
                    context.close()
                self.assertEqual((external, [e for e in errors if "favicon" not in e]), ([], []))

    def test_manakura_fr_not_open_yet_asks_for_no_password(self):
        context, page, _, _ = self.open(390, 900)
        try:
            page.route("**/api/liaison/verifier", lambda r: r.fulfill(status=409, json={"detail": "ManaKura.fr n'est pas encore ouvert, ou ne répond pas. Rien n'a été envoyé."}))
            page.goto("/#/parametres/synchro")
            page.locator("[data-choice=hub] button").click()
            page.get_by_text("n'est pas encore ouvert").first.wait_for()
            self.assertEqual(page.get_by_label("Mot de passe", exact=True).count(), 0)
        finally:
            context.close()

    def test_on_manakura_fr_the_page_says_so(self):
        context, page, _, _ = self.open(390, 900)
        try:
            state = context.request.get("/api/liaison").json()
            state["hub"]["here"] = True
            page.route("**/api/liaison", lambda r: r.fulfill(json=state))
            page.goto("/#/parametres/synchro")
            page.get_by_role("heading", name="Vous êtes sur ManaKura.fr").wait_for()
            self.assertEqual(page.locator("[data-choice]").count(), 0)
            page.screenshot(path=str(SHOTS / "manakura-fr-390.png"), full_page=True)
        finally:
            context.close()

    def test_administrator_allows_deposits(self):
        context, page, _, _ = self.open(390, 900)
        try:
            page.goto("/#/parametres/profil")
            for before, after in (("Permettre", "Permis"), ("Ne plus permettre", "Non")):
                page.locator("[data-key=depots] button").click()
                page.locator("dialog").get_by_role("button", name=before, exact=True).click()
                page.locator("[data-key=depots]").get_by_text(after, exact=True).wait_for()
        finally:
            context.close()

    def test_sale_doubts_say_what_each_button_does(self):
        """Écran du téléphone : pont Android simulé, écarts produits par un vrai échange (tests/test_sales.py)."""
        conflicts = real_conflicts()
        self.assertEqual(len(conflicts), 3)
        state = {"linked": True, "origin": "https://serveur.example", "server_collection": "Ma collection", "conflicts": 3, "version": "0",
                 "running": False, "error": None, "sent": 0, "received": 0, "blocked": None, "outdated": None, "revision": 1,
                 "last_ok": "2026-12-27T10:00:00+01:00", "update": None}
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width, scheme in ((390, "light"), (1440, "light"), (390, "dark")):
            with self.subTest(width=width, scheme=scheme):
                context, page, _, _ = self.open(width, 900)
                page.set_default_timeout(8000)
                chosen = []
                try:
                    page.emulate_media(color_scheme=scheme)
                    page.add_init_script("""window.ManaKuraApp = { postMessage(m) { if (typeof m !== 'string') return;
                        const { id } = JSON.parse(m); setTimeout(() => this.onmessage({ data: JSON.stringify({ id, value: null }) })); } };""")

                    def answer(route):
                        if route.request.method == "POST":
                            chosen.append(route.request.post_data_json)
                            route.fulfill(json={"resolved": 1})
                        else:
                            route.fulfill(json=conflicts)
                    page.route("**/api/liaison", lambda r: r.fulfill(json=state))
                    page.route("**/api/liaison/conflits", answer)
                    page.goto("/#/parametres/synchro")
                    page.reload()
                    self.settle(page)
                    rows = page.locator(".sync-conflict")
                    self.assertEqual(rows.count(), 3)
                    for row, conflict in zip(rows.all(), conflicts):
                        text = row.inner_text().replace("\u00a0", " ")  # espaces insécables posées à l'affichage
                        for part in (conflict["label"], f"Garder le téléphone : {conflict['effects']['telephone']}", f"Garder le serveur : {conflict['effects']['serveur']}"):
                            self.assertIn(part, text)
                    self.assert_no_overflow(page, f"écarts {width}")
                    self.assert_clean_view(page, f"écarts {width}")
                    page.screenshot(path=str(SHOTS / f"ecarts-ventes-{width}-{scheme}.png"), full_page=True)
                    rows.first.get_by_role("button", name="Garder le serveur").click()
                    page.get_by_text("Choix enregistré").wait_for()
                    self.assertEqual(chosen, [{"choice": "serveur", "table": conflicts[0]["table"], "key": conflicts[0]["key"]}])
                finally:
                    context.close()


def real_conflicts():
    """Un écart de chaque sorte : tome vidé des deux côtés, exemplaire prêté ailleurs, exemplaire supprimé ailleurs."""
    from app import db, link, purchases
    from tests.test_sales import TwoDevicesTests

    def emptied(case):
        with case.server, db.session() as c:
            c.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,0,'2026-05-02')", (case.volume,))

    def lent(case):
        with case.server, db.session() as c:
            c.execute("INSERT INTO loans(volume_id, borrower, lent_at, copy_uid) VALUES(?,'Camille F.','2026-05-01',?)", (case.volume, case.copy))

    def deleted(case):
        with case.server:
            purchases.delete_copy(case.server.sql("SELECT id FROM copies")[0][0])
    found = []
    for there in (emptied, lent, deleted):
        case = TwoDevicesTests("conflict")
        case.setUp()
        try:
            there(case)
            case.sell(case.phone, 5)
            case.settle()
            with case.phone:
                found += link.conflicts()
        finally:
            case.tearDown()
    return found


if __name__ == "__main__":
    unittest.main()
