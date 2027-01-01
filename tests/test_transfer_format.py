"""Format de fichier décrit par l'utilisateur (app/transfer_format.py) : règles, refus, lecture et import."""
import unittest

from app import db, transfer, transfer_format
from tests.test_transfer import TransferCase

TEXT = """# Mon ancienne application
Titre = {série} - Tome {tome}
EAN = ISBN
Acheté le = Date d'achat
Prix = Prix payé
Statut = Possédé
Avancement = Lu
séparateur : barre
encodage : Windows-1252
lignes à ignorer : 2
dates : MM-JJ-AAAA
possédé si : Dans ma collection
lu si : Terminé, x
"""
FILE = """Export du 1er janvier
Ma bibliothèque
Titre|EAN|Acheté le|Prix|Statut|Avancement|Couleur
Épée Fictive - Tome 1|9782000000013|03-25-2025|7,50 €|Dans ma collection|Terminé|bleu
Épée Fictive  -  tome 2||12-01-2025|7,50|Dans ma collection|En cours|
Épée Fictive - Tome 3||||Souhaité||
Hors série spécial|||| Dans ma collection||
Épée Fictive - Tome 4||25-03-2025|6|Dans ma collection||
""".encode("cp1252")


def spec(text):
    return transfer_format.compile(text, transfer.FIELDS)


class RulesTests(unittest.TestCase):
    def test_every_field_answers_to_its_label(self):
        for field, (label, _) in transfer.FIELDS.items():
            for name in (label, label.split("(")[0].strip()):
                other = "ISBN" if field != "isbn" else "Série"
                found = spec(f"A = {name}\nB = {other}")["columns"][0]["fields"]
                self.assertEqual(found, [field], name)

    def test_faulty_line_is_named(self):
        for text, line, said in (
                ("Titre = Série\nPrix = Tarif", 2, "champ inconnu « Tarif »"),
                ("Titre = Série\n\nNom = {série} {tome}", 3, "déjà donné à la ligne 1"),
                ("Titre = {} {}", 1, "aucun champ"),
                ("Titre = {série} {série}", 1, "deux fois"),
                ("Titre =", 1, "Colonne du fichier = Champ"),
                ("Titre = Série\nbonjour", 2, "ni « Colonne = Champ »"),
                ("couleur : bleu", 1, "réglage inconnu"),
                ("séparateur : étoile", 1, "séparateur inconnu"),
                ("dates : JJ/MM", 1, "JJ, MM et AAAA"),
                ("dates : JJ/MM/AAAA %H", 1, "JJ, MM et AAAA"),
                ("en-têtes : peut-être", 1, "oui ou non"),
                ("lignes à ignorer : -1", 1, "nombre de lignes"),
                ("encodage : klingon", 1, "encodage inconnu"),
                ("possédé si : ,", 1, "au moins une valeur")):
            with self.subTest(text=text), self.assertRaises(ValueError) as caught:
                spec(text)
            self.assertIn(f"Ligne {line} :", str(caught.exception))
            self.assertIn(said, str(caught.exception))

    def test_a_series_or_an_isbn_is_needed(self):
        with self.assertRaisesRegex(ValueError, "série ou celle de l'ISBN"):
            spec("Prix = Prix payé")
        with self.assertRaisesRegex(ValueError, "trop longue"):
            spec("#" * 9000)


class ReadTests(TransferCase):
    def open(self, content, text, name="Mon format"):
        transfer.save_format(name, text)
        return transfer.open_file(content, "export.csv", name)

    def test_described_file_is_read_then_imported(self):
        opened = self.open(FILE, TEXT)
        self.assertEqual((opened["format"], opened["rows"]), ("decrit", 4))
        self.assertEqual(opened["sample"][0][:4], ["Épée Fictive", "1", "9782000000013", "2025-03-25"])
        seen = transfer.preview(opened["token"])
        self.assertEqual(seen["ignored_columns"], ["Couleur"])
        self.assertEqual([e["line"] for e in seen["errors"]], [7, 8])
        self.assertIn("ne suit pas la forme {série} - Tome {tome}", seen["errors"][0]["text"])
        self.assertIn("25-03-2025", seen["errors"][1]["text"])
        transfer.confirm(opened["token"])
        with db.session() as connection:
            owned = [r[0] for r in connection.execute("SELECT v.number FROM local_possessions p JOIN volumes v ON v.id=p.volume_id WHERE p.owned=1 ORDER BY 1")]
            read = [r[0] for r in connection.execute("SELECT v.number FROM reads r JOIN volumes v ON v.id=r.volume_id")]
            paid = [tuple(r) for r in connection.execute("SELECT amount, booked_on FROM ledger ORDER BY booked_on")]
        self.assertEqual((owned, read), ([1, 2, 4], [1]))
        self.assertEqual(paid[:1], [(7.5, "2025-03-25")])

    def test_file_without_headers(self):
        opened = self.open("Alpha;1\nAlpha;2\n".encode(), "colonne 1 = Série\ncolonne 2 = Tome\nen-têtes : non\ntous possédés : non")
        self.assertEqual(opened["rows"], 2)
        self.assertEqual(transfer.preview(opened["token"])["counts"].get("owned", 0), 0)
        opened = self.open("Alpha;1\n".encode(), "colonne 1 = Série\ncolonne 2 = Tome\nen-têtes : non", "Autre")
        self.assertEqual(transfer.preview(opened["token"])["counts"]["owned"], 1)

    def test_missing_column_and_wrong_encoding_are_refused(self):
        with self.assertRaisesRegex(ValueError, "« EAN » du format n'est pas dans ce fichier"):
            self.open("Titre;Code\nAlpha;1\n".encode(), "Titre = Série\nEAN = ISBN")
        with self.assertRaisesRegex(ValueError, "encodage annoncé"):
            self.open("Titre\nÉpée\n".encode("cp1252"), "Titre = Série\nencodage : UTF-8")

    def test_accents_and_case_of_a_column_do_not_matter(self):
        self.assertEqual(self.open("TITRE;Numéro\nAlpha;3\n".encode(), "titre = Série\nnumero = Tome")["rows"], 1)

    def test_formats_are_kept_replaced_and_deleted(self):
        transfer.save_format("Un", "Titre = Série")
        transfer.save_format("Un", "Nom = Série")
        self.assertEqual(transfer.overview()["formats"], [{"name": "Un", "text": "Nom = Série"}])
        transfer.delete_format("Un")
        self.assertEqual(transfer.overview()["formats"], [])
        for run in (lambda: transfer.delete_format("Un"), lambda: transfer.open_file(b"Nom\nA\n", "x", "Un")):
            with self.assertRaises(LookupError):
                run()
        with self.assertRaisesRegex(ValueError, "nom"):
            transfer.save_format("  ", "Titre = Série")


if __name__ == "__main__":
    unittest.main()
