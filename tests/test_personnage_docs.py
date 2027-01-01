"""Le dossier docs/personnage suit l'application : matrices, tableaux, liens et illustrations."""
import json
import re
import unittest
from pathlib import Path

from tools import personnage as tool

README = tool.OUT / "README.md"


class CharacterFolderTests(unittest.TestCase):
    def test_the_matrices_are_those_of_the_application(self):
        copies = {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in (tool.OUT / "matrices").glob("*.json")}
        self.assertEqual(copies, tool.matrices(), "Lancer : python tools/personnage.py")

    def test_the_tables_are_up_to_date(self):
        self.assertEqual((tool.OUT / "TABLEAUX.md").read_text(encoding="utf-8"), tool.tables(), "Lancer : python tools/personnage.py")

    def test_every_family_has_its_drawing(self):
        families = {c["famille"] for c in json.loads(tool.matrices()["03-titres.json"])["classes"]}
        self.assertLessEqual(families, set(tool.FAMILIES))
        names = {p.stem for p in (tool.OUT / "illustrations").glob("*.svg")}
        self.assertEqual(len(names), len(tool.FAMILIES) + 1)
        self.assertEqual({p.stem for p in (tool.OUT / "illustrations").glob("*.png")}, names | {"planche"})

    def test_the_links_of_the_readme_exist(self):
        for link in re.findall(r"\]\(([^)#]+)[^)]*\)|src=\"([^\"]+)\"", README.read_text(encoding="utf-8")):
            target = next(filter(None, link))
            if not target.startswith("http"):
                self.assertTrue((README.parent / Path(target)).resolve().exists(), target)


if __name__ == "__main__":
    unittest.main()
