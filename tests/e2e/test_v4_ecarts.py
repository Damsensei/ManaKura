"""Écarts avec MangaCollec : toutes les collections comparées ensemble. Données fictives, aucun accès au site.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_ecarts -v
Captures : tests/e2e/screenshots/apres/ecarts/."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from tests.e2e import test_e2e as base
from tests.e2e.test_v4_collections import HEADER, H, CollectionsBase

SHOTS = base.SHOTS / "apres" / "ecarts"


class DiffTests(CollectionsBase):
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        context = cls.browser.new_context(base_url=cls.base)
        api = context.request
        assert api.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H).ok
        isbns = ["9782505088288", "9782723492607", "9782811650001"]
        lake = sorted(api.get("/api/data", headers={HEADER: cls.second}).json()["volumes"], key=lambda v: v["number"])
        for volume, isbn in zip(lake, isbns):  # « Conte du Lac », saisi à la main dans « Bis », t. 1 et 2 possédés
            assert api.put(f"/api/catalog/volume/{volume['id']}", headers={**H, HEADER: cls.second}, data={"field": "isbn", "value": isbn}).ok
        context.close()
        # « Vide » a été reliée à la source, qui cite la même série, t. 1 à 3.
        with closing(sqlite3.connect(Path(cls.tmp.name) / "collections" / cls.empty / "manakura.db", timeout=30)) as db, db:
            db.execute("INSERT INTO series(id, title) VALUES('s-lac', 'Conte du Lac')")
            db.execute("INSERT INTO editions(id, series_id) VALUES('e-lac', 's-lac')")
            db.executemany("INSERT INTO volumes(id, edition_id, number, isbn, release_date) VALUES(?, 'e-lac', ?, ?, '2020-01-01')", [(f"v-lac{n}", n, i) for n, i in enumerate(isbns, 1)])
            db.executemany("INSERT INTO possessions VALUES(?, '2026-01-01')", [(f"v-lac{n}",) for n in (1, 2, 3)])
            db.execute("INSERT INTO follows VALUES('e-lac', 1)")
            db.execute("INSERT INTO dismissed VALUES('collection_removed', 's-lac')")
            db.executemany("INSERT OR REPLACE INTO meta VALUES(?, ?)", [("mangacollec_user", "lectrice"), ("user", json.dumps({"username": "lectrice"})), ("last_collection_sync", "2026-12-31T08:00:00+01:00")])
            db.execute("INSERT INTO connectors(id, enabled) VALUES('mangacollec', 1) ON CONFLICT(id) DO UPDATE SET enabled=1")

    def test_whole_profile(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        page = self.page
        for width, scheme in ((390, "light"), (390, "dark"), (1440, "light"), (1440, "dark")):
            with self.subTest(width=width, scheme=scheme):
                page.set_viewport_size({"width": width, "height": 900})
                page.emulate_media(color_scheme=scheme)
                self.reload("parametres/ecarts")  # ouvert depuis une collection qui n'est pas reliée
                page.get_by_text("Comparé à l'ensemble de vos collections : Ma collection, Bis, Vide, Grenier (archivée).").wait_for()
                row = page.locator("li.list-row", has_text="Conte du Lac — Édition simple — t. 3")
                self.assertIn("· Bis", row.inner_text())
                self.assertEqual(page.locator("li.list-row", has_text="Conte du Lac").count(), 1)  # t. 1 et 2 : reconnus par leur ISBN
                self.assertEqual(page.get_by_text("Réglages de la collection").count(), 0)
                self.assert_no_overflow(page, f"écarts {width}")
                page.screenshot(path=str(SHOTS / f"ecarts-{width}-{scheme}.png"))
                self.go("parametres/connecteurs?service=mangacollec")
                row = page.locator("[data-connector=mangacollec]")
                row.get_by_text("Relié par la collection « Vide » (lectrice), pour tout votre profil.").wait_for()
                self.assertFalse(row.get_by_label("Pseudo MangaCollec (profil public)").is_visible())
                self.assert_no_overflow(page, f"connecteur {width}")
                page.screenshot(path=str(SHOTS / f"connecteur-{width}-{scheme}.png"))
        self.go("parametres/ecarts")
        page.get_by_role("checkbox", name="Conte du Lac").check()
        page.get_by_role("button", name="Garder ManaKura").click()
        page.get_by_text("Décocher t. 3 : Édition simple").wait_for()
        asked = []
        page.on("request", lambda r: asked.append(r.headers.get(HEADER.lower())) if r.url.endswith("/api/sync") else None)
        page.get_by_role("button", name="Synchroniser pour vérifier").click()
        page.get_by_text("Synchronisation lancée").wait_for()
        self.assertEqual(asked, [self.empty])  # la collection reliée, pas celle qui est ouverte
        page.get_by_role("button", name="Annuler", exact=True).click()
        page.get_by_role("checkbox", name="Conte du Lac").check()
        page.get_by_role("button", name="Reprendre MangaCollec").click()
        page.get_by_role("checkbox", name="Conte du Lac").wait_for(state="detached")
        owned = [v["number"] for v in self.api("GET", "/api/data", collection=self.second)["volumes"] if v["state"] == "possede"]
        self.assertEqual(sorted(owned), [1, 2, 3])
        self.assertEqual([e for e in self.errors if "favicon" not in e], [])
