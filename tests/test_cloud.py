"""« Synchroniser avec MangaTrack » n'existe pas encore : aucune adresse, aucun appel, rien à activer."""
import re
import unittest
from pathlib import Path

from app import access, main

STATIC = Path(main.__file__).parent / "static" / "v4"


class CloudTests(unittest.TestCase):
    def test_module_has_no_address_and_no_way_to_call(self):
        code = re.sub(r"/\*.*?\*/", "", (STATIC / "core" / "cloud.js").read_text(encoding="utf-8"), flags=re.S)
        self.assertIn("available: false", code)
        for forbidden in ("import", "fetch", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "://", "/api"):
            self.assertNotIn(forbidden, code)
        self.assertNotRegex(code, r"[a-z]\.(fr|com|net|org|app|io|eu)\b")

    def test_only_the_backup_screen_uses_it_and_its_button_is_disabled(self):
        users = [p.name for p in STATIC.rglob("*.js") if "core/cloud.js" in p.read_text(encoding="utf-8")]
        self.assertEqual(users, ["parametres-sauvegardes.js"])
        self.assertIn("disabled: !cloud.available", (STATIC / "pages" / users[0]).read_text(encoding="utf-8"))

    def test_server_has_no_route_for_it(self):
        self.assertEqual([route for route in access.ROUTES if "cloud" in route or "mangatrack/" in route.lower()], [])


if __name__ == "__main__":
    unittest.main()
