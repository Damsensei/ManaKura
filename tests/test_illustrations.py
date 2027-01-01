"""Un dessin et un auteur pour chaque pouvoir, chaque caractéristique et chaque mot du lexique (tools/illustrations.py)."""
import json
import re
import unittest
from pathlib import Path

from tools import illustrations as tool

V4 = Path(__file__).resolve().parents[1] / "app" / "static" / "v4"


def read(path):
    return json.loads((V4 / path).read_text(encoding="utf-8"))


class IllustrationTests(unittest.TestCase):
    def setUp(self):
        self.powers, self.lexicon = read("glyphs/pouvoirs.json"), read("glyphs/lexique.json")

    def test_every_technique_has_its_drawing(self):
        techniques = {c["archetype"]: set(c["techniques"]) for c in read("classes/06-competences.json")["competences"]}
        self.assertEqual({k: set(v) for k, v in self.powers.items()}, techniques)

    def test_every_trait_and_word_has_its_drawing(self):
        self.assertEqual(set(self.lexicon["caracteristiques"]), {c["id"] for c in read("classes/05-caracteristiques.json")["caracteristiques"]})
        words = re.findall(r'^    \["([a-z-]+)", "', (V4 / "pages" / "parametres-lexique.js").read_text(encoding="utf-8"), re.M)
        self.assertEqual(len(words), len(set(words)))
        self.assertEqual(set(self.lexicon["mots"]), set(words))

    def test_the_files_follow_the_tool_and_name_each_author(self):
        drawings = {**{f"{a}-{r}": d for a, ranks in self.powers.items() for r, d in ranks.items()}, **self.lexicon["mots"], **self.lexicon["caracteristiques"]}
        chosen = {**{f"{a}-{r}": n for a, names in tool.POWERS.items() for r, n in zip(tool.RANKS, names.split())}, **tool.WORDS, **tool.TRAITS}
        self.assertEqual({k: d["nom"] for k, d in drawings.items()}, chosen, "Relancer tools/illustrations.py")
        for key, drawing in drawings.items():
            self.assertIn(drawing["auteur"], tool.AUTHORS.values(), key)
            self.assertRegex(drawing["d"], r"^[MmZzLlHhVvCcSsQqTtAa0-9eE., -]+$", key)


if __name__ == "__main__":
    unittest.main()
