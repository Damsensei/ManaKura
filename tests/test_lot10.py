"""Lot 10 (audit 2026-12) : plan unique (B-40), découverte, même tome dans une autre édition (B-41)."""
import json
import unittest

from app import db, notify, same_volume
from tests import fixtures as fx
from tests.test_features import Base, H


class Lot10Base(Base):
    def setUp(self):
        super().setUp()
        self.client.put("/api/settings", headers=H, json={"monthly_budget": 100})

    def sql(self, query, args=()):
        with db.session() as connection:
            connection.execute(query, args)

    def edition(self, eid, title, numbers, series="s-ongoing", last=None, follow=True, owned=(), release=-20, pages=192):
        """Édition supplémentaire d'une série des fixtures, avec ses tomes parus."""
        self.sql("INSERT INTO editions(id, title, series_id, publisher_id, volumes_count, last_volume_number, commercial_stop, not_finished, follow_count) "
                 "VALUES(?,?,?,'p-kana',?,?,0,0,10)", (eid, title, series, len(numbers), last))
        for n in numbers:
            self.sql("INSERT INTO volumes(id, edition_id, number, release_date, nb_pages, not_sold) VALUES(?,?,?,?,?,0)",
                     (f"{eid}-{n}", eid, n, fx.day(release), pages))
            if n in owned:
                self.sql("INSERT INTO local_possessions(volume_id, owned, updated_at) VALUES(?,1,'2026-01-01')", (f"{eid}-{n}",))
        if follow:
            self.sql("INSERT INTO local_follows(edition_id, following, updated_at) VALUES(?,1,'2026-01-01')", (eid,))

    def data(self):
        return self.client.get("/api/data").json()

    def volume(self, vid):
        return next(v for v in self.data()["volumes"] if v["id"] == vid)

    def plan(self, **values):
        response = self.client.post("/api/plan", headers=H, json=values)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def ids(self, **values):
        return {i["id"] for i in self.plan(**values)["plan"]["items"]}


class SameVolumeTests(Lot10Base):
    def test_special_edition_owned_hides_ordinary_volume(self):
        before = self.client.get("/api/budget/overview").json()
        self.assertIn("v-o2", self.ids())
        self.edition("e-spe", "Édition spéciale", [2], owned=[2], follow=False)
        volume = self.volume("v-o2")
        self.assertEqual((volume["state"], volume["owned_elsewhere"]), ("autre_edition", "Édition spéciale"))
        self.assertNotIn("v-o2", self.ids())
        after = self.client.get("/api/budget/overview").json()
        self.assertEqual(after["missing_count"], before["missing_count"] - 1)
        self.assertLess(after["completion_cost"], before["completion_cost"])
        edition = next(e for e in self.data()["editions"] if e["id"] == "e-ongoing")
        self.assertEqual((edition["missing"], edition["missing_cost"], edition["complete"], edition["completion"]), (0, 0, True, 100))
        sheet = self.client.get("/api/series/s-ongoing/sheet").json()
        self.assertEqual((sheet["completion_cost"], sheet["progress"]["completion"]), (0, 100))

    def test_collector_proposed_only_when_wanted(self):
        self.edition("e-col", "Collector", [1])           # t.1 possédé en édition simple
        self.assertEqual(self.volume("e-col-1")["owned_elsewhere"], "Édition simple")
        self.assertNotIn("e-col-1", self.ids())
        # Ajout à la main toujours possible : le tome redevient voulu, donc proposé.
        added = self.client.post("/api/series/s-ongoing/todos", headers=H, json={"numbers": "1", "edition_id": "e-col"})
        self.assertEqual(added.json()["added"], 1)
        self.assertEqual((self.volume("e-col-1")["state"], self.volume("e-col-1")["owned_elsewhere"]), ("manquant", None))
        self.assertIn("e-col-1", self.ids())

    def test_edition_kept_as_an_idea_is_wanted(self):
        self.edition("e-col", "Collector", [1])
        self.client.post("/api/todos", headers=H, json={"kind": "suggestion", "ref_id": "e-col", "label": "Collector"})
        self.assertEqual(self.volume("e-col-1")["state"], "manquant")

    def test_regrouping_editions_are_never_equivalent(self):
        for index, title in enumerate(("Perfect Edition", "Intégrale", "Édition 2 en 1", "Deluxe", "Coffret", "Hors-série", "Full Color")):
            with self.subTest(title=title):
                self.edition(f"e-g{index}", title, [1])
                self.assertEqual(self.volume(f"e-g{index}-1")["state"], "manquant")

    def test_numbering_or_page_count_mismatch_keeps_the_volume(self):
        self.edition("e-gros", "Nouvelle édition", [1], pages=400)
        self.assertEqual(self.volume("e-gros-1")["state"], "manquant")
        # Naruto simple : terminé en 3 tomes ; réédition terminée en 2 tomes = autre découpage.
        self.edition("e-court", "Réédition", [1, 2], series="s-naruto", last=2)
        self.assertEqual(self.volume("e-court-1")["state"], "manquant")
        self.edition("e-long", "Réédition 2", [1, 2, 3], series="s-naruto", last=3)
        self.assertEqual(self.volume("e-long-1")["state"], "autre_edition")

    def test_upcoming_double_is_neither_planned_nor_announced(self):
        releases = lambda: sum(m["count"] for m in self.plan()["forecast"]["months"])  # noqa: E731
        before = releases()
        with db.session() as connection:
            self.assertIn("v-o3", {v["id"] for v, *_ in notify.release_items(connection)})
        self.edition("e-spe", "Édition spéciale", [3], owned=[3], follow=False)
        self.assertEqual(self.volume("v-o3")["state"], "autre_edition")
        self.assertEqual(releases(), before - 1)
        with db.session() as connection:
            self.assertNotIn("v-o3", {v["id"] for v, *_ in notify.release_items(connection)})

    def test_cut(self):
        for title in (None, "", "Édition simple", "Collector", "Édition limitée", "Édition spéciale Leclerc", "Nouvelle édition"):
            self.assertEqual(same_volume.cut(title), "", title)
        self.assertEqual(same_volume.cut("Perfect Edition"), same_volume.cut("Perfect collector"))
        self.assertNotEqual(same_volume.cut("Saison 1"), same_volume.cut("Saison 2"))
        self.assertEqual(same_volume.cut("Saison 2 - Collector"), same_volume.cut("Saison 2"))


class PlanTests(Lot10Base):
    def test_followed_series_without_owned_volume_is_proposed_last(self):
        self.edition("e-bo", None, [1, 2], series="s-boruto", release=-400)
        items = self.plan()["plan"]["items"]
        self.assertEqual([i["id"] for i in items][-2:], ["e-bo-1", "e-bo-2"])
        self.assertIn("Série suivie à commencer", items[-1]["why"])
        self.assertEqual(items[-1]["series_id"], "s-boruto")
        self.assertEqual([i["id"] for i in self.plan(strategy="completer")["plan"]["items"]][-2:], ["e-bo-1", "e-bo-2"])

    def test_forecast_comes_with_the_plan(self):
        forecast = self.plan()["forecast"]
        self.assertEqual((forecast["budget"], forecast["configured"], len(forecast["months"])), (100, True, 12))
        self.assertEqual(forecast["months"], self.client.get("/api/budget/overview").json()["forecast"])

    def recommend(self):
        info = {"anilist_id": 1, "match": 1, "recommendations": [
            {"anilist_id": 2, "rating": 40, "titles": ["Boruto - Naruto Next Generations"], "title": "Boruto", "cover": None},
            {"anilist_id": 3, "rating": 30, "titles": ["Œuvre Inconnue"], "title": "Œuvre Inconnue", "cover": None}]}
        self.sql("INSERT OR REPLACE INTO series_info(series_id, anilist_json) VALUES('s-naruto', ?)", (json.dumps(info),))

    def test_discovery_is_off_by_default_and_uses_recommendations(self):
        self.recommend()
        self.edition("e-bo", None, [1, 2], series="s-boruto", follow=False)
        plan = self.plan()
        self.assertIsNone(plan["discover"])
        self.assertNotIn("e-bo-1", {i["id"] for i in plan["plan"]["items"]})
        found = self.plan(discover=True)
        self.assertEqual([i["series_id"] for i in found["plan"]["items"]], ["s-boruto"])      # premier tome seulement
        self.assertEqual(found["plan"]["items"][0]["number"], 1)
        self.assertIn("Naruto", found["plan"]["items"][0]["why"])
        self.assertEqual([i["title"] for i in found["discover"]["ideas"]], ["Œuvre Inconnue"])
        self.assertEqual(found["alternatives"], {})
        self.assertEqual(self.plan(discover=True, budget=1)["plan"]["count"], 0)               # jamais au-delà du budget
        # Écartée dans Idées, ou déjà dans la liste : plus proposée.
        first = found["plan"]["items"][0]["id"]
        self.client.post("/api/todos", headers=H, json={"kind": "volume", "ref_id": first, "label": "x"})
        self.assertEqual(self.plan(discover=True)["plan"]["count"], 0)

    def test_discovery_without_analysis_is_empty(self):
        found = self.plan(discover=True)
        self.assertEqual((found["plan"]["count"], found["discover"]), (0, {"ideas": [], "found": 0}))


if __name__ == "__main__":
    unittest.main()
