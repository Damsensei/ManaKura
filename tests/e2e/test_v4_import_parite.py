"""Importer / Exporter reprend ce que faisaient les anciennes cartes de « Collection et données » : liste d'ISBN collée,
TXT, TSV, Excel, ancien export CSV réimporté, classeur Excel téléchargé.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_import_parite -v
"""
import io
import unittest
import zipfile
from pathlib import Path

from tests.e2e import test_e2e as base

H = {"X-Requested-With": "fetch"}


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class ImportParityTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle

    def start(self):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(15000)
        self.addCleanup(context.close)
        self.addCleanup(lambda: (self.assertEqual(external, []), self.assertEqual(errors, [])))
        page.goto("/#/parametres/transfert")
        self.settle(page)
        return context, page

    def edition(self, context, title):
        return next((e for e in context.request.get("/api/data").json()["editions"] if e["series"] == title), None)

    def confirm(self, page):
        report = page.get_by_test_id("transfert-apercu")
        report.get_by_role("button", name="Importer dans").click()
        report.get_by_text("Import terminé").wait_for()

    def test_pasted_isbn_list(self):
        context, page = self.start()
        made = context.request.post("/api/local/series/create", headers=H, data={
            "title": "Collage Fictif", "released": 2, "total": 2, "owned": "", "status": "en_cours", "isbn_first": "9782000000990"}).json()
        volume = next(v for v in context.request.get("/api/data").json()["volumes"] if v["edition_id"] == made["edition_id"] and v["number"] == 1)
        self.assertEqual(volume["isbn"], "9782000000990")
        page.locator("summary", has_text="Coller une liste d'ISBN").click()
        page.get_by_label("ISBN", exact=True).fill("mes tomes : 978-2-00-000099-0\n9789999999991")
        page.get_by_role("button", name="Vérifier la liste").click()
        report = page.get_by_test_id("transfert-apercu")
        report.get_by_text("1 tome ajouté à la collection").wait_for()
        self.assertIn("Lignes non importées (1)", report.inner_text())
        self.assertFalse(self.edition(context, "Collage Fictif")["owned"])  # aperçu : rien d'écrit
        self.confirm(page)
        self.assertEqual(self.edition(context, "Collage Fictif")["owned"], 1)
        page.reload()
        self.settle(page)
        page.locator("summary", has_text="Coller une liste d'ISBN").click()
        page.get_by_label("ISBN", exact=True).fill("aucun code ici, vraiment")
        page.get_by_role("button", name="Vérifier la liste").click()
        page.get_by_text("Aucun ISBN reconnu").first.wait_for()

    def test_text_files(self):
        """TXT à virgules (accents Windows) et TSV : même résultat."""
        for name, sep, encoding in (("liste.txt", ",", "cp1252"), ("liste.tsv", "\t", "utf-8"), ("excel.txt", "\t", "utf-16")):
            with self.subTest(name=name, encoding=encoding):
                context, page = self.start()
                title = f"Épreuve {encoding}"
                text = "\n".join(sep.join(row) for row in (("Série", "Tome", "Possédé", "Lu"), (title, "1", "oui", "oui"), (title, "2", "oui", "non"), (title, "3", "non", "")))
                page.set_input_files("#transfer-file", {"name": name, "mimeType": "text/plain", "buffer": text.encode(encoding)})
                page.get_by_test_id("transfert-apercu").get_by_text("2 tomes ajoutés à la collection").wait_for()
                self.confirm(page)
                edition = self.edition(context, title)
                reads = [v["read"] for v in context.request.get("/api/data").json()["volumes"] if v["edition_id"] == edition["id"]]
                self.assertEqual((edition["owned"], sum(map(bool, reads))), (2, 1))

    def test_unowned_option_and_no_creation(self):
        """Anciennes cases « Créer les séries inconnues » et « Appliquer aussi les non possédé »."""
        context, page = self.start()
        context.request.post("/api/local/series/create", headers=H, data={"title": "Retrait Fictif", "released": 2, "total": 2, "owned": "1-2", "status": "en_cours"})
        page.set_input_files("#transfer-file", {"name": "r.csv", "mimeType": "text/csv", "buffer": "Série;Tome;Possédé\nRetrait Fictif;2;non\nJamais Vue;1;oui\n".encode()})
        report = page.get_by_test_id("transfert-apercu")
        report.get_by_text("1 série créée").wait_for()
        page.get_by_label("Créer les séries, éditions et tomes inconnus").uncheck()
        page.get_by_label("Retirer de la collection les tomes marqués « non possédé »").check()
        page.get_by_role("button", name="Mettre à jour l'aperçu").click()
        report.get_by_text("1 tome retiré de la collection").wait_for()
        self.confirm(page)
        self.assertEqual(self.edition(context, "Retrait Fictif")["owned"], 1)
        self.assertIsNone(self.edition(context, "Jamais Vue"))

    def test_former_export_is_still_accepted(self):
        """Un CSV fait par l'ancien bouton, réimporté sur la même collection, ne change rien."""
        context, page = self.start()
        former = context.request.get("/api/export/collection.csv").body()
        page.set_input_files("#transfer-file", {"name": "ma-collection-manga.csv", "mimeType": "text/csv", "buffer": former})
        report = page.get_by_test_id("transfert-apercu")
        report.get_by_role("button", name="Rien à importer").wait_for()

    def test_workbook_download_and_reimport(self):
        context, page = self.start()
        with page.expect_download() as waiting:
            page.get_by_role("button", name="Classeur Excel").click()
        content = Path(waiting.value.path()).read_bytes()
        self.assertTrue(waiting.value.suggested_filename.endswith(".xlsx"))
        from openpyxl import load_workbook
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(content)))
        self.assertIn("Tomes possédés", load_workbook(io.BytesIO(content)).sheetnames)
        page.set_input_files("#transfer-file", {"name": "collection.xlsx", "mimeType": "application/octet-stream", "buffer": content})
        report = page.get_by_test_id("transfert-apercu")
        report.get_by_role("button", name="Rien à importer").wait_for()  # mêmes tomes : aucun doublon


if __name__ == "__main__":
    unittest.main()
