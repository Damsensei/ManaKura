"""Connecteurs (toutes les sources, retrait) et import d'un fichier d'après un format décrit, navigateur réel, sans réseau.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_connecteurs -v
"""
import unittest

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}
FILE = "Titre;EAN;Couleur\nÉpée Fictive - Tome 1;9782000000013;bleu\nSans numéro;;\n".encode()


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ConnectorsBrowserTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def test_every_source_by_category_and_removal(self):
        for width in (390, 768, 1440, 1920):
            context, page, external, errors = self.open(width, 900)
            page.set_default_timeout(8000)
            try:
                for scheme in ("light", "dark"):
                    page.emulate_media(color_scheme=scheme)
                    page.goto("about:blank")
                    page.goto("/#/parametres/connecteurs")
                    self.settle(page)
                    listed = context.request.get("/api/connectors").json()
                    for c in listed:
                        row = page.locator(f"[data-category={c['category']['id']}] [data-connector={c['id']}]")
                        self.assertIn(c["gets"].split(" :")[0], row.inner_text().replace("\u00a0", " "))
                        self.assertEqual(row.get_by_role("switch").count() + row.locator("input[type=checkbox]:not([role=switch])").count(), 0 if c["always_on"] else 1, c["id"])
                    self.assertEqual(page.locator("[data-category=import] [data-file]").count(), 2)
                    self.assert_no_overflow(page, f"connecteurs {width} {scheme}")
                    self.assertEqual(page.evaluate("[...document.querySelectorAll('.connector-row .tag, .connector-row .btn')].filter((n) => n.offsetParent && n.scrollWidth > n.clientWidth + 1).map((n) => n.innerText)"), [])
                # Clé enregistrée : « Retirer » l'oublie et coupe le connecteur.
                self.assertTrue(context.request.put("/api/account/integrations", headers=H, data={"google_books_api_key": "AIzaFictive"}).ok)
                page.goto("about:blank")
                page.goto("/#/parametres/connecteurs?service=googlebooks")
                row = page.locator("[data-connector=googlebooks]")
                row.get_by_role("button", name="Retirer ce connecteur").click()  # déjà déplié par l'adresse
                page.get_by_role("dialog").get_by_role("button", name="Retirer", exact=True).click()
                row.get_by_text("Clé enregistrée").wait_for(state="detached")
                self.assertFalse(next(c for c in context.request.get("/api/connectors").json() if c["id"] == "googlebooks")["enabled"])
                self.assertEqual((external, errors), ([], []))
            finally:
                context.close()

    def test_a_described_format_reads_the_file(self):
        for width in (390, 1440):
            context, page, external, errors = self.open(width, 900)
            page.set_default_timeout(8000)
            try:
                page.goto("/#/parametres/transfert")
                page.get_by_role("button", name="Décrire un format…").click()
                dialog = page.get_by_role("dialog", name="Décrire un format")
                dialog.get_by_label("Nom du format").fill("Essai")
                dialog.get_by_label("Description", exact=True).fill("Titre = {série} - Tome {tome}\nEAN = Code")
                dialog.get_by_role("button", name="Enregistrer").click()
                dialog.get_by_text("Ligne 2 : champ inconnu « Code ».").wait_for()
                dialog.locator("#format-file").set_input_files({"name": "essai.txt", "mimeType": "text/plain", "buffer": "Titre = {série} - Tome {tome}\nEAN = ISBN".encode()})
                base.until(page, "() => document.querySelector('dialog textarea').value.endsWith('ISBN')")
                self.assert_no_overflow(page, f"format {width}")
                dialog.get_by_role("button", name="Enregistrer").click()
                base.until(page, "() => document.querySelector('#transfer-format')?.value === 'Essai'")
                page.locator("#transfer-file").set_input_files({"name": "export.csv", "mimeType": "text/csv", "buffer": FILE})
                seen = page.get_by_test_id("transfert-apercu")
                seen.get_by_text("« Sans numéro » ne suit pas la forme").wait_for()
                seen.get_by_text("Colonnes non importées : Couleur.").wait_for()
                page.get_by_role("group", name="Premières lignes lues").get_by_text("Épée Fictive").wait_for()
                self.assert_no_overflow(page, f"aperçu {width}")
                seen.get_by_role("button", name="Importer dans").or_(seen.get_by_role("button", name="Rien à importer")).first.wait_for()
                seen.get_by_role("button", name="Abandonner").click()
                page.get_by_role("button", name="Supprimer ce format").click()
                page.get_by_role("dialog").get_by_role("button", name="Supprimer", exact=True).click()
                page.get_by_role("button", name="Décrire un format…").wait_for()
                self.assertEqual(context.request.get("/api/transfert").json()["formats"], [])
                self.assertEqual((external, [e for e in errors if "422" not in e]), ([], []))  # 422 : la description fautive, voulue
            finally:
                context.close()


if __name__ == "__main__":
    unittest.main()
