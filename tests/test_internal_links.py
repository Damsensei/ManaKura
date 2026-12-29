"""Liens internes du front v4 : chaque rubrique des Paramètres et chaque onglet d'Achats visé par un
lien existe. Sans réseau ni navigateur (lecture des sources). L'audit 2026-12 a trouvé un lien vers
une rubrique inexistante (#/parametres/boutiques) et huit liens vers des adresses périmées."""
import re
import unittest
from pathlib import Path

PAGES = Path(__file__).resolve().parents[1] / "app" / "static" / "v4"


def sources():
    return {p: p.read_text(encoding="utf-8") for p in PAGES.rglob("*.js")}


def ids(path, const):
    text = (PAGES / path).read_text(encoding="utf-8")
    block = re.search(const + r"\s*=\s*\[(.*?)\n\];", text, re.S).group(1)
    return set(re.findall(r'\{\s*id:\s*"([a-z-]+)"', block))


def targets(text, section):
    """Rubriques visées : "#/<section>/<id>" écrit en dur ou href("/<section>", "<id>")."""
    found = set(re.findall(rf'#/{section}/([a-z-]+)', text))
    found |= set(re.findall(rf'href\("/{section}",\s*"([a-z-]+)"', text))
    return found


class InternalLinkTests(unittest.TestCase):
    def test_settings_links_target_existing_sections(self):
        # Rubriques listées, rubriques joignables sans figurer dans la liste et anciennes adresses (alias).
        sections = ids("pages/parametres.js", "const SECTIONS") | ids("pages/parametres.js", "const HIDDEN")
        text = (PAGES / "pages/parametres.js").read_text(encoding="utf-8")
        aliases = re.search(r"const ALIASES = \{(.*?)\};", text).group(1)
        sections |= set(re.findall(r"([a-z-]+):", aliases))
        for path, text in sources().items():
            missing = targets(text, "parametres") - sections
            self.assertFalse(missing, f"{path.name} : rubriques inexistantes {sorted(missing)}")

    def test_purchase_links_target_existing_tabs(self):
        tabs = ids("pages/achats.js", "const TABS")
        for path, text in sources().items():
            missing = targets(text, "achats") - tabs
            self.assertFalse(missing, f"{path.name} : onglets inexistants {sorted(missing)}")

    def test_reading_links_target_existing_tabs(self):
        block = re.search(r"const TABS = \[(.*?)\];", (PAGES / "pages/lecture.js").read_text(encoding="utf-8")).group(1)
        tabs = set(re.findall(r'\["([a-z-]+)"', block))
        for path, text in sources().items():
            missing = targets(text, "lecture") | set(re.findall(r'path: "/lecture/([a-z-]+)"', text))
            self.assertFalse(missing - tabs, f"{path.name} : onglets inexistants")
            self.assertNotIn("collection/lecture", text, path.name)  # ancienne adresse, gardée par une redirection

    def test_no_outdated_addresses(self):
        for path, text in sources().items():
            self.assertNotIn("periode", text, path.name)  # Statistiques lit from/to, pas « periode »


if __name__ == "__main__":
    unittest.main()
