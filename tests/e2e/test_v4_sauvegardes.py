"""Paramètres › Sauvegardes sur un serveur (navigateur réel) : sauvegarde chiffrée, mauvaise phrase, aperçu,
restauration, retour arrière ; « Synchroniser avec ManaKura » inerte ; carte de l'APK servi (Aide).

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_sauvegardes -v
Captures : tests/e2e/screenshots/apres/sauvegardes/ (390 et 1440 px, clair et sombre)."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tests.e2e import test_e2e as base

SHOTS = base.SHOTS / "apres" / "sauvegardes"
PHRASE = "les cerisiers fleurissent en avril"


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class BackupScreenTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    assert_clean_view = base.BrowserTests.assert_clean_view
    STRAY_TEXT = base.BrowserTests.STRAY_TEXT

    def visit(self, page, section):
        page.goto(f"/#/parametres/{section}")
        self.settle(page)

    def test_encrypted_backup_restore_and_return(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(30000)
        try:
            self.visit(page, "sauvegardes")
            page.get_by_text("Chiffrer avec une phrase").click()
            page.get_by_role("button", name="Tout le serveur").click()
            dialog = page.locator("dialog")
            self.assertIn("définitivement illisible", dialog.inner_text())
            dialog.get_by_label("Phrase", exact=True).fill(PHRASE)
            dialog.get_by_label("La même, une seconde fois").fill(PHRASE)
            with page.expect_download() as waiting:
                dialog.get_by_role("button", name="J'ai noté ma phrase").click()
            with tempfile.TemporaryDirectory() as folder:
                kept = Path(folder) / waiting.value.suggested_filename
                waiting.value.save_as(kept)
                self.assertTrue(kept.name.endswith(".zip.chiffre"), kept.name)
                self.assertTrue(kept.read_bytes().startswith(b"MTCOFFR1"))
                page.set_input_files("#vault-file", str(kept))
                dialog.get_by_label("Phrase secrète").fill("une autre phrase que la bonne")
                dialog.get_by_role("button", name="Ouvrir").click()
                page.locator(".toast", has_text="hrase").wait_for()
                dialog.get_by_label("Phrase secrète").fill(PHRASE)
                dialog.get_by_role("button", name="Ouvrir").click()
                page.get_by_text("Contenu de la sauvegarde").wait_for()
                page.screenshot(path=str(SHOTS / "apercu-390.png"))
                dialog.get_by_role("button", name="Restaurer").click()
                page.get_by_text("Points de retour").wait_for()
            page.get_by_role("button", name="Revenir à cet état").first.click()
            page.locator("dialog").get_by_role("button", name="Revenir en arrière").click()
            page.get_by_text("Avant le retour arrière").wait_for()
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_former_formats_are_still_there(self):
        context, page, external, _errors = self.open(1440, 900)
        try:
            self.visit(page, "sauvegardes")
            page.get_by_text("Autres formats").click()
            with page.expect_download() as base_file:
                page.get_by_role("button", name="Base complète (.db)").click()
            self.assertTrue(Path(base_file.value.path()).read_bytes().startswith(b"SQLite format 3"))
            with page.expect_download() as waiting:
                page.get_by_role("button", name="Données personnelles (.json)").click()
            with tempfile.TemporaryDirectory() as folder:
                kept = Path(folder) / "perso.json"
                waiting.value.save_as(kept)
                page.set_input_files("#vault-file", str(kept))
                page.locator("dialog").get_by_role("button", name="Restaurer").click()
                page.locator(".toast", has_text="Sauvegarde personnelle restaurée").wait_for()
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_former_address_and_full_base(self):
        """L'ancienne rubrique « Collection et données » mène ici ; une base .db se restaure depuis l'écran."""
        context, page, external, _errors = self.open(1440, 900)
        try:
            self.visit(page, "donnees")
            page.get_by_role("heading", name="Restaurer").wait_for()
            self.assertEqual(page.locator("h1").inner_text(), "Sauvegardes")
            self.assertEqual(page.get_by_text("Collection et données").count(), 0)
            page.get_by_text("Autres formats").click()
            with page.expect_download() as waiting:
                page.get_by_role("button", name="Base complète (.db)").click()
            with tempfile.TemporaryDirectory() as folder:
                kept = Path(folder) / "base.db"
                waiting.value.save_as(kept)
                page.set_input_files("#vault-file", str(kept))
                page.locator("dialog").get_by_text("sans couvertures").wait_for()
                page.locator("dialog").get_by_role("button", name="Restaurer").click()
                page.locator(".toast", has_text="Sauvegarde restaurée").wait_for()
        finally:
            context.close()
        self.assertEqual(external, [])

    def test_future_service_makes_no_request(self):
        context, page, external, _errors = self.open(1440, 900)
        try:
            self.visit(page, "sauvegardes")
            asked = []
            # Les coffrets se lisent 1,5 s après l'ouverture de l'application (core/search.js) : sans rapport avec ce bouton.
            page.on("request", lambda r: None if r.url.endswith("/api/boxes") else asked.append(r.url))
            button = page.get_by_role("button", name="Activer Synchroniser avec ManaKura")
            self.assertTrue(button.is_disabled())
            button.dispatch_event("click")
            button.evaluate("b => b.click()")
            page.wait_for_timeout(500)
            self.assertEqual(asked, [])
            self.assertIn("Bientôt disponible", page.inner_text("#view"))
        finally:
            context.close()
        self.assertEqual(external, [])

    def phone(self, width=390, scheme="light", copy=None, **own):
        """Écran de l'application Android : pont simulé (Vault.kt), `own` complète son état, `copy` est ce que rend une copie unique."""
        context, page, external, errors = self.open(width, 844)
        page.emulate_media(color_scheme=scheme)
        state = {"folder": None, "provider": None, "local": True, "allowed": True, "hours": 0, "keep": 5, "encrypted": False, "running": False, "copies": 0,
                 "partial": [], "lastOk": None, "lastName": None, "lastSize": 0, "lastTry": None, "error": None, "single": None, "singleFull": None, **own}
        page.add_init_script("""{ const state = %s, copy = %s;
            window.ManaKuraApp = { postMessage(m) { if (typeof m !== 'string') return;
                const { t, id } = JSON.parse(m); let value = null;
                if (t === 'vault') value = state;
                if (t === 'vault-copy' && copy) { state.single = copy; if (!copy.missing.length) state.singleFull = copy; value = copy; }
                setTimeout(() => this.onmessage({ data: JSON.stringify({ id, value }) })); } }; }""" % (json.dumps(state), json.dumps(copy)))
        for path in ("liaison", "versions/application"):  # routes du téléphone, absentes d'un serveur
            page.route(f"**/api/{path}", lambda r: r.fulfill(json={"linked": False}))
        page.goto("/#/parametres/sauvegardes")
        page.reload()
        page.get_by_role("heading", name="Sauvegarder", exact=True).wait_for()
        self.settle(page)
        return context, page, external, errors

    @staticmethod
    def single(days=0, missing=(), name="ma-copie.zip", provider="Ce téléphone"):
        at = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        return {"name": name, "size": 27665, "encrypted": False, "missing": list(missing), "provider": provider, "local": provider == "Ce téléphone", "at": at}

    ALONE, NO_AUTO = "n'existe que sur ce téléphone", "Aucune copie automatique n'est réglée"

    def text(self, page):
        return page.locator("#view").inner_text().replace("\u00a0", " ").replace("\u202f", " ")

    def test_phone_single_copy_is_remembered(self):
        """« Enregistrer une copie ailleurs… » réussi : l'écran ne dit plus « Aucune copie »."""
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width, scheme in ((390, "light"), (390, "dark"), (1440, "light")):
            with self.subTest(width=width, scheme=scheme):
                context, page, external, errors = self.phone(width, scheme, copy=self.single())
                try:
                    self.assertIn(self.ALONE, self.text(page))
                    self.assertIn("Aucune copie", self.text(page))
                    page.get_by_role("button", name="Enregistrer une copie ailleurs").click()
                    page.get_by_role("heading", name="Dernière copie unique").wait_for()
                    text = self.text(page)
                    self.assertNotIn(self.ALONE, text)
                    self.assertNotIn("Aucune copie\n", text)
                    for part in (self.NO_AUTO, "Copie unique", "ma-copie.zip", "Ce téléphone", "Complet", "Non réglée", "ne peut pas vérifier que le fichier existe toujours"):
                        self.assertIn(part, text)
                    self.assert_no_overflow(page, f"copie unique {width}")
                    self.assert_clean_view(page, f"copie unique {width}")
                    page.screenshot(path=str(SHOTS / f"copie-unique-{width}-{scheme}.png"), full_page=True)
                finally:
                    context.close()
                self.assertEqual(external, [])
                self.assertEqual([e for e in errors if "favicon" not in e], [])

    def test_phone_copy_states(self):
        old, recent = self.single(days=40), self.single(days=2)
        partial = self.single(missing=["Collection abîmée"], name="partielle.zip")
        folder = {"folder": "Sauvegardes", "provider": "Ce téléphone", "copies": 1, "lastSize": 1000}
        warning = "Votre dernière copie complète date du"
        # nom : (état, présents, absents)
        cases = {
            "partielle seule": ({"single": partial}, [self.ALONE, "Partielle", "Partiel, sans « Collection abîmée »"], [self.NO_AUTO, "Complète avant"]),
            "partielle après une complète": ({"single": partial, "singleFull": recent}, ["Partielle", "Complète avant", "ma-copie.zip"], [self.ALONE, warning]),
            "ancienne": ({"single": old, "singleFull": old}, ["Copie ancienne", warning, self.NO_AUTO], [self.ALONE]),
            "dossier récent, unique ancienne": ({**folder, "hours": 24, "lastOk": recent["at"], "single": old, "singleFull": old}, ["À jour", "Chaque jour"], [warning, self.NO_AUTO, self.ALONE]),
            "dossier sans programmation": ({**folder, "lastOk": recent["at"]}, ["À jour", self.NO_AUTO], ["Dernière copie unique", self.ALONE]),
            "mensuelle, 40 jours": ({**folder, "hours": 720, "lastOk": old["at"]}, ["À jour", "Chaque mois"], [warning]),
            "quotidienne arrêtée": ({**folder, "hours": 24, "lastOk": old["at"]}, ["Copie ancienne", warning], [self.NO_AUTO]),
            "échec du dossier": ({**folder, "hours": 24, "error": "Plus assez de place.", "single": recent, "singleFull": recent}, ["Échec", "Plus assez de place.", "Dernière copie unique"], [self.ALONE]),
        }
        for name, (own, present, absent) in cases.items():
            with self.subTest(name):
                context, page, _external, _errors = self.phone(**own)
                try:
                    text = self.text(page)
                    for part in present:
                        self.assertIn(part, text)
                    for part in absent:
                        self.assertNotIn(part, text)
                    self.assert_no_overflow(page, name)
                finally:
                    context.close()

    def test_screens(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for section in ("sauvegardes", "mises-a-jour"):
            for width in (390, 1440):
                for theme in ("light", "dark"):
                    with self.subTest(section=section, width=width, theme=theme):
                        context, page, external, errors = self.open(width, 900)
                        try:
                            page.emulate_media(color_scheme=theme)
                            self.visit(page, section)
                            page.get_by_role("heading", name="Version du site" if section == "mises-a-jour" else "Restaurer").wait_for()
                            self.assert_clean_view(page, f"{section} {width}")
                            self.assert_no_overflow(page, f"{section} {width}")
                            page.screenshot(path=str(SHOTS / f"{section}-{width}-{theme}.png"), full_page=True)
                        finally:
                            context.close()
                        self.assertEqual(external, [])
                        self.assertEqual([e for e in errors if "favicon" not in e], [])


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class NightScreenTests(unittest.TestCase):
    """Sauvegarde de nuit : avertissement sans phrase, définition, archive chiffrée, vérification, échec signalé."""
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow
    visit = BackupScreenTests.visit

    @classmethod
    def setUpClass(cls):
        nas = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(nas.cleanup)
        cls.nas = Path(nas.name)
        with mock.patch.dict(base.os.environ, BACKUP_DIR=nas.name):
            base.BrowserTests.setUpClass.__func__(cls)

    def night(self, folder=None):
        """Ce que fait le planificateur, coupé dans ces tests : même code, mêmes données."""
        env = {**base.os.environ, "DATA_DIR": self.tmp.name, "BACKUP_DIR": str(folder or self.nas), "SCHEDULER_ENABLED": "false"}
        base.subprocess.run([base.sys.executable, "-c", "from app import backup; backup.run_scheduled()"], cwd=base.ROOT, env=env, check=True, capture_output=True)

    def shoot(self, page, name):
        SHOTS.mkdir(parents=True, exist_ok=True)
        for width, height in ((390, 844), (1440, 900)):
            page.set_viewport_size({"width": width, "height": height})
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                self.assert_no_overflow(page, f"{name} {width} {scheme}")
                self.card(page).screenshot(path=str(SHOTS / f"{name}-{width}-{scheme}.png"))

    @staticmethod
    def card(page):
        return page.locator(".card", has=page.get_by_role("heading", name="Sauvegarde de nuit"))

    def test_from_clear_to_encrypted(self):
        self.night()
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(30000)
        try:
            self.visit(page, "sauvegardes")
            card, dialog = self.card(page), page.locator("dialog")
            self.assertIn("ne sont pas chiffrées", card.inner_text())
            self.shoot(page, "nuit-claire")
            card.get_by_role("button", name="Choisir une phrase").click()
            self.assertIn("définitivement illisible", dialog.inner_text())
            self.assertIn("ce serveur", dialog.inner_text())
            dialog.get_by_label("Phrase", exact=True).fill(PHRASE)
            dialog.get_by_label("La même, une seconde fois").fill(PHRASE + " non")
            dialog.get_by_role("button", name="J'ai noté ma phrase").click()
            page.locator(".toast", has_text="différentes").wait_for()
            dialog.get_by_label("La même, une seconde fois").fill(PHRASE)
            dialog.get_by_role("button", name="J'ai noté ma phrase").click()
            card.get_by_text("Phrase définie").wait_for()
            self.assertIn("3 anciennes copies", card.inner_text())
            self.assertEqual(card.get_by_role("button", name="Vérifier ma phrase").count(), 0)
            self.night()
            self.assertEqual(len(list(self.nas.glob("*.zip.chiffre"))), 1)
            page.reload()
            self.settle(page)
            self.shoot(page, "nuit-chiffree")
            card.get_by_role("button", name="Vérifier ma phrase").click()
            dialog.get_by_label("Phrase secrète").fill("une autre phrase que la bonne")
            dialog.get_by_role("button", name="Vérifier").click()
            page.locator(".toast", has_text="n'ouvre pas").wait_for()
            dialog.get_by_label("Phrase secrète").fill(PHRASE)
            dialog.get_by_role("button", name="Vérifier").click()
            page.locator(".toast", has_text="ouvre bien").wait_for()
            page.set_input_files("#vault-file", str(next(self.nas.glob("*.zip.chiffre"))))
            dialog.get_by_label("Phrase secrète").fill(PHRASE)
            dialog.get_by_role("button", name="Ouvrir").click()
            page.get_by_text("Contenu de la sauvegarde").wait_for()
            dialog.get_by_role("button", name="Restaurer").click()
            page.get_by_text("Points de retour").wait_for()
            self.assertIn("Phrase définie", card.inner_text())  # la phrase de ce serveur survit à la restauration
            self.night(self.nas / "absent")
            page.reload()
            self.settle(page)
            self.assertIn("a échoué", card.inner_text())
            self.shoot(page, "nuit-echec")
        finally:
            context.close()
        self.assertEqual(external, [])
        self.assertEqual([e for e in errors if "422" not in e], [])


if __name__ == "__main__":
    unittest.main()
