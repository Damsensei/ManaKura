"""Personnages : nom, droits, mana sans euro ni budget, échange avec un téléphone et sauvegardes. Données fictives."""
import json
import unittest
from pathlib import Path
from unittest import mock

from app import backup, characters, db, library, link, migrations, purchases, timeutil
from tests.test_access import AccessBase, on
from tests.test_link import LinkBase

URL, SHEETS = "/api/personnage", "/api/personnages"
MONEY_WORDS = ("spent", "charge", "potions", "budget", "left", "unknown", "paid", "price")


class ProgressTests(unittest.TestCase):
    def test_months(self):
        for case in json.loads((Path(__file__).parent / "fixtures/progression.json").read_text(encoding="utf8"))["cas"]:
            with self.subTest(case["nom"]):
                entry, expected = case["entree"], case["attendu"]
                costs = {"2026-03-01": entry["consommation_pct"], "2026-02-01": int(entry["mois_precedent_actif"])}
                result = characters._mana_days("2026-03-02", costs, {})
                self.assertEqual(result["charge"], expected["mana_pct"])
                self.assertEqual(result["potions"], expected["potions"])
                self.assertEqual(any(h["potions"] == 0 for h in result["history"]), expected["repos"])


class CharacterBase(AccessBase):
    def sheet(self, client, collection=db.DEFAULT):
        return next(c for c in client.get(SHEETS).json() if c["id"] == collection)

    def call(self, method, path, body, collection=db.DEFAULT, client=None):
        answer = (client or self.admin).request(method, path, json=body, headers=on(collection))
        self.assertLess(answer.status_code, 300, answer.text)
        return answer.json()

    def paid(self, volume_id, price, day=None, collection=db.DEFAULT):
        self.call("PUT", f"/api/volumes/{volume_id}/personal", {"paid_price": price, "purchase_date": day or timeutil.today()}, collection)


class PathTests(CharacterBase):
    def test_confirm_checks_collection_and_revision(self):
        facts = {"series": {i: {"demographic": None, "genres": [{"label": "Action"}]} for i in range(3)},
                 "editions": {i: {"series_id": i} for i in range(3)},
                 "volumes": [{"edition_id": i % 3, "state": "possede", "read": True} for i in range(1000)]}
        classes = json.loads((characters.MATRICES / "03-titres.json").read_text(encoding="utf8"))["classes"]
        def confirm(item, revision=0):
            return self.admin.post(URL + "/voie", headers=on(db.DEFAULT), json={
                "revision": revision, "archetype": item["id"], "title": item["libelle"], "base": "Aventurier"})
        with mock.patch.object(characters.shelves, "facts", return_value=facts):
            self.assertEqual(confirm(classes[1]).status_code, 409)
            self.assertEqual(confirm(classes[0]).status_code, 200)
            self.assertEqual(confirm(classes[0]).status_code, 409)
            facts["volumes"].pop()
            self.assertEqual(confirm(classes[0], 1).status_code, 422)


class NameTests(CharacterBase):
    def test_a_name_is_cleaned_replaced_and_erased(self):
        self.assertIsNone(self.sheet(self.admin)["character"])
        for typed, kept in (("  Aiko \n la\tLame ", "Aiko la Lame"), ("é" * 40, "é" * 40), (" " * 30 + "Ren" + " " * 30, "Ren"), ("", None), ("Ren", "Ren"), (None, None), ("   ", None)):
            with self.subTest(typed):
                self.assertEqual(self.call("PUT", URL, {"name": typed}), {"character": kept})
                self.assertEqual(self.sheet(self.admin)["character"], kept)

    def test_portrait_style_survives_rename(self):
        self.assertFalse(self.sheet(self.admin)["feminine"])
        self.call("PUT", URL, {"name": None, "feminine": True})
        self.call("PUT", URL, {"name": "Ren"})
        self.assertTrue(self.sheet(self.admin)["feminine"])
        self.call("PUT", URL, {"name": "Ren", "feminine": False})
        self.assertFalse(self.sheet(self.admin)["feminine"])

    def test_refused_names_change_nothing(self):
        self.call("PUT", URL, {"name": "Ren"})
        for body in ({"name": "x" * 41}, {"name": "x" * 500}, {"name": ["Ren"]}, {}):
            answer = self.admin.put(URL, json=body)
            self.assertEqual(answer.status_code, 422, answer.text)
            self.assertIsInstance(answer.json()["detail"], str)
        self.assertEqual(self.sheet(self.admin)["character"], "Ren")

    def test_the_same_request_twice_writes_once(self):
        for name in ("Ren", None):
            self.call("PUT", URL, {"name": name})
            with db.session() as connection:
                before = connection.total_changes
            self.call("PUT", URL, {"name": name})
            with db.session() as connection:
                self.assertEqual(connection.total_changes, before)

    def test_the_name_stays_out_of_the_settings_screen(self):
        self.call("PUT", URL, {"name": "Ren"})
        self.assertNotIn(characters.NAME, self.admin.get("/api/settings").json())
        self.call("PUT", "/api/settings", {"monthly_budget": 30})
        self.assertEqual(self.sheet(self.admin)["character"], "Ren")

    def test_a_database_from_an_older_version(self):
        other = self.new_collection(self.admin, "Ancienne")
        db.close(other)
        with db.use(other):
            path = db.path()
            for extra in ("", "-wal", "-shm"):
                path.with_name(path.name + extra).unlink(missing_ok=True)
            with mock.patch.multiple(migrations, MIGRATIONS=migrations.MIGRATIONS[:20], LATEST=20), mock.patch("app.registry.collection", return_value=None):
                with db.session() as connection:
                    db.set_setting(connection, "monthly_budget", 100)
                    connection.execute("INSERT INTO ledger(kind, amount, booked_on, source, source_id, created_at, updated_at) VALUES('achat', 40, ?, 'manuel', 'x', ?, 'a')", (timeutil.today(), timeutil.now_iso()))
                db.close(other)
        found = self.sheet(self.admin, other)
        self.assertEqual((found["character"], found["mana"]), (None, {"charge": 60, "gain": 0, "potions": 0, "history": []}))
        self.assertEqual(self.call("PUT", URL, {"name": "Ren"}, other), {"character": "Ren"})


class RightsTests(CharacterBase):
    def test_who_may_rename(self):
        shared = self.new_collection(self.admin, "Salon")
        self.fill(shared)
        user, _ = self.linked("lea", "membre", shared)
        viewer, _ = self.linked("camille", "viewer", shared)
        stranger, _ = self.account("tom")
        self.call("PUT", URL, {"name": "Aiko"}, shared, user)
        for client, code in ((viewer, 403), (stranger, 404), (self.connect(), 401)):
            self.assertEqual(client.put(URL, json={"name": "Pirate"}, headers=on(shared)).status_code, code)
        self.assertEqual(self.sheet(viewer, shared)["character"], "Aiko")
        self.assertNotIn(shared, [c["id"] for c in stranger.get(SHEETS).json()])
        self.admin.post(f"/api/collections/{shared}/archiver")
        for client in (self.admin, user):
            self.assertEqual(client.put(URL, json={"name": "Trop tard"}, headers=on(shared)).status_code, 423)
        self.assertEqual((self.sheet(self.admin, shared)["character"], self.sheet(self.admin, shared)["archived"]), ("Aiko", True))

    def test_each_collection_has_its_own_name_and_mana(self):
        other = self.new_collection(self.admin, "Seconde")
        self.call("PUT", URL, {"name": "Aiko"}, other)
        self.paid(self.fill(other)[0], 7.5, collection=other)
        here, there = self.sheet(self.admin), self.sheet(self.admin, other)
        self.assertEqual((here["character"], here["mana"]["charge"], there["character"], there["mana"]["charge"]), (None, 100, "Aiko", 92))

    def test_a_viewer_receives_neither_money_nor_reading(self):
        shared = self.new_collection(self.admin, "Salon")
        ids = self.fill(shared)
        self.paid(ids[0], 71.37, collection=shared)
        self.call("PUT", "/api/settings", {"monthly_budget": 83}, shared)
        self.call("POST", f"/api/volumes/{ids[0]}/read", {"read": True}, shared)
        full = self.sheet(self.admin, shared)
        self.assertEqual((full["read"], full["series"][0]["read"], full["mana"]["charge"]), (1, 1, 14))
        viewer, _ = self.linked("camille", "viewer", shared)
        with mock.patch.object(characters, "mana", side_effect=AssertionError("jamais calculé pour un Viewer")):
            answer = viewer.get(SHEETS)
        seen = answer.json()[0]
        self.assertEqual((seen["mana"], seen["read"], seen["owned"]), (None, None, 3))
        self.assertEqual([(s["owned"], s["read"]) for s in seen["series"]], [(3, None)])
        for word in (*MONEY_WORDS, "71.37", "83"):
            self.assertNotIn(f'"{word}"' if word.isalpha() else word, answer.text.replace(shared, ""))
        token = self.call("POST", "/api/vitrine/lien", {"action": "create"}, shared)["token"]
        self.assertNotIn("71.37", self.connect().get(f"/vitrine/{token}").text)

    def test_an_unreadable_collection_leaves_the_others(self):
        self.fill(db.DEFAULT)
        broken = self.new_collection(self.admin, "Abîmée")
        db.close(broken)
        with db.use(broken):
            path = db.path()
        for extra in ("-wal", "-shm"):
            path.with_name(path.name + extra).unlink(missing_ok=True)
        path.write_bytes(b"pas une base" * 200)
        found = self.sheet(self.admin, broken)
        self.assertEqual([found[k] for k in ("unavailable", "character", "owned", "read", "series", "mana")], [True, None, None, None, None, None])
        self.assertEqual((self.sheet(self.admin)["owned"], self.sheet(self.admin)["unavailable"]), (3, False))


class ManaTests(CharacterBase):
    """Réserve pleine en début de mois, tomes qui coûtent, lectures sans recharge, potions. Jour fixe : 20 mars 2026."""
    def setUp(self):
        super().setUp()
        patched = mock.patch.object(timeutil, "today", return_value="2026-03-20")
        patched.start()
        self.addCleanup(patched.stop)

    def mana(self):
        found = self.sheet(self.admin)["mana"]
        self.assertEqual(set(found), {"charge", "gain", "potions", "history"})
        self.assertTrue(0 <= found["charge"] <= 100 and isinstance(found["charge"], int), found)
        return found

    def state(self):
        found = self.mana()
        return found["charge"], found["potions"], [(h["on"], h["potions"]) for h in found["history"]]

    def budget(self, amount, **more):
        self.call("PUT", "/api/settings", {"monthly_budget": amount, **more})

    def spend(self, amount, day, kind="achat", noted=None):
        """Dépense datée de `day`, notée ce jour-là sauf indication contraire."""
        with mock.patch.object(timeutil, "now_iso", return_value=f"{noted or day}T10:00:00+01:00"):
            self.call("POST", "/api/ledger", {"kind": kind, "amount": amount, "booked_on": day, "label": "Fictif"})

    def read(self, day, count=1, noted=None):
        made = library.create_series(title=f"Lue {day}", publisher="Éditeur fictif", released=count, owned=f"1-{count}")
        with db.session() as connection:
            connection.execute("INSERT INTO reads(volume_id, read_at, created_at) SELECT id, ?, ? FROM volumes WHERE edition_id=?", (day, noted or day, made["edition_id"]))

    def test_full_without_purchase(self):
        self.assertEqual(self.state(), (100, 0, []))
        self.budget(80)
        self.assertEqual(self.state(), (100, 0, []))

    def test_a_volume_costs_its_share_of_the_month(self):
        self.budget(80)
        self.spend(20, "2026-03-02")
        self.assertEqual(self.state(), (75, 0, []))
        self.spend(60, "2026-03-05")
        self.assertEqual(self.state(), (0, 0, []))  # tout juste : aucune potion
        self.spend(5, "2026-03-06", "remboursement")
        self.assertEqual(self.state()[0], 6)

    def test_a_potion_when_the_reserve_is_not_enough(self):
        self.budget(80)
        self.spend(80, "2026-03-02")
        self.spend(20, "2026-03-09")
        self.assertEqual(self.state(), (0, 1, [("2026-03-09", 1)]))
        self.spend(100, "2026-03-10")
        self.assertEqual(self.state(), (0, 3, [("2026-03-09", 1), ("2026-03-10", 2)]))

    def test_reading_never_refills_the_reserve(self):
        self.budget(100)
        self.spend(50, "2026-03-02")
        self.read("2026-03-03", 4)
        self.assertEqual(self.state(), (50, 0, []))
        self.spend(60, "2026-03-04")  # 110 sur 100, mais quatre tomes lus entre-temps
        self.assertEqual(self.state(), (0, 1, [("2026-03-04", 1)]))
        self.read("2026-03-05", 30)
        self.assertEqual(self.state()[0], 0)  # aucune recharge

    def test_the_same_day_purchases_come_first(self):
        self.budget(100)
        self.read("2026-03-04", 2)
        self.spend(105, "2026-03-04")
        self.assertEqual(self.state(), (0, 1, [("2026-03-04", 1)]))

    def test_every_month_starts_full_and_keeps_its_potions(self):
        self.budget(50)
        self.spend(60, "2026-02-27")
        self.assertEqual(self.state(), (100, 0, [("2026-02-27", 1), ("2026-03-01", 0)]))
        self.spend(10, "2026-03-01")
        self.assertEqual(self.state(), (80, 0, [("2026-02-27", 1), ("2026-03-01", 0)]))

    def test_carried_over_exceptional_and_missing_budget(self):
        self.spend(40, "2026-03-02")
        self.assertEqual(self.state()[0], 60)  # sans budget : une réserve de 100
        self.budget(20, budget_carry_over=True)
        self.assertEqual(self.state(), (0, 0, []))
        purchases.add_budget("exceptionnel", 40, label="2026-03 salon")
        self.assertEqual(self.state()[0], 50)

    def test_what_never_counts(self):
        self.budget(50)
        self.spend(30, "2026-03-02", "revente")
        self.spend(30, "2026-04-02")  # à venir
        self.fill(db.DEFAULT)  # possédés, prix inconnu
        self.assertEqual(self.state(), (100, 0, []))

    def test_nothing_is_told_in_the_past(self):
        self.budget(50)
        self.spend(500, "2025-11-04", noted="2026-03-10")  # vieil achat saisi aujourd'hui, ou importé
        self.assertEqual(self.state(), (100, 0, []))
        self.spend(60, "2026-03-02", noted="2026-03-11")
        self.assertEqual(self.state(), (0, 1, [("2026-03-11", 1)]))  # daté du geste
        self.read("2025-12-01", 4, noted="2026-03-12")
        self.assertEqual(self.state()[0], 0)
        self.read("2026-03-05", 4, noted="2026-03-12")
        self.assertEqual(self.state()[0], 0)

    def test_the_day_of_the_gesture_is_kept_apart_from_the_reading_date(self):
        ids = self.fill(db.DEFAULT)
        with mock.patch.object(timeutil, "now_iso", return_value="2026-03-20T09:00:00+01:00"):
            self.call("POST", f"/api/volumes/{ids[0]}/read", {"read": True, "read_at": "2019-08-01"})
            self.call("POST", f"/api/volumes/{ids[1]}/read", {"read": True, "day": "2026-03-18"})  # geste envoyé plus tard
        found = {v["id"]: (v["read_at"], v["read_on"]) for v in self.admin.get("/api/data").json()["volumes"]}
        self.assertEqual([found[i] for i in ids], [("2019-08-01", "2026-03-20"), ("2026-03-18", "2026-03-18"), (None, None)])

    def test_no_amount_leaves_the_server(self):
        self.budget(83)
        self.spend(41.37, "2026-03-02")
        text = json.dumps(self.sheet(self.admin)["mana"])
        for word in ("41", "83", "budget", "price", "spent", "paid"):
            self.assertNotIn(word, text)


class ExchangeTests(LinkBase):
    def name(self, world):
        with world, db.session() as connection:
            return characters.name_of(connection)

    def rename(self, world, name):
        with world, db.session() as connection:
            characters.rename(connection, name)

    def test_the_name_travels_both_ways_and_disappears_too(self):
        self.pair()
        self.rename(self.phone, "Aiko")
        self.sync()
        self.assertEqual(self.name(self.server), "Aiko")
        self.rename(self.server, "Ren")
        self.sync()
        self.assertEqual(self.name(self.phone), "Ren")
        self.rename(self.phone, None)
        self.sync()
        self.assertIsNone(self.name(self.server))
        self.assert_same()

    def test_progress_merges_without_losing_the_stronger_rank(self):
        self.pair()
        for world, rank, key in [(self.phone, "S", "hf_01"), (self.server, "C", "hf_02")]:
            with world, db.session() as connection:
                db.set_setting(connection, characters.PROGRESS, {"awards": {key: "2026-03-01"}, "ranks": {"e": rank}})
        self.sync()
        for world in (self.phone, self.server):
            with world, db.session() as connection:
                data = db.get_setting(connection, characters.PROGRESS)
                self.assertEqual(data["ranks"], {"e": "S"})
                self.assertEqual(set(data["awards"]), {"hf_01", "hf_02"})

    def test_portrait_style_travels_both_ways(self):
        self.pair()
        for source, target, style in [(self.phone, self.server, True), (self.server, self.phone, False)]:
            with source, db.session() as connection:
                db.set_setting(connection, characters.FEMININE, style)
            self.sync()
            with target, db.session() as connection:
                self.assertIs(characters.feminine_of(connection), style)
        self.assert_same()

    def test_two_names_are_asked_never_chosen(self):
        self.pair()
        self.rename(self.phone, "Aiko")
        self.rename(self.server, "Ren")
        self.sync()
        with self.phone:
            self.assertEqual([c["label"] for c in link.conflicts()], ["Nom du personnage"])
            link.resolve("telephone")
        self.sync()
        self.assertEqual((self.name(self.server), self.name(self.phone)), ("Aiko", "Aiko"))

    def test_the_schema_is_still_the_one_of_0_20(self):
        """Un téléphone et un serveur de schémas différents n'échangent plus : le nom ne doit pas le changer."""
        self.assertEqual(migrations.LATEST, 22)

    def test_personal_backup_and_full_copy_keep_the_name(self):
        with self.server:
            self.rename(self.server, "Aiko")
            saved, copy = json.loads(json.dumps(backup.personal_json())), backup.sqlite_bytes(include_secrets=False)
            self.rename(self.server, "Ren")
            backup.restore_personal(saved)
            self.assertEqual(self.name(self.server), "Aiko")
            self.assertIn("Aiko".encode(), copy)


if __name__ == "__main__":
    unittest.main()
