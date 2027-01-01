"""Personnages : nom, droits, mana aux mêmes chiffres que le budget, échange avec un téléphone et sauvegardes. Données fictives."""
import json
import unittest
from unittest import mock

from app import backup, characters, db, library, link, migrations, purchases, timeutil
from tests.test_access import AccessBase, on
from tests.test_link import LinkBase

URL, SHEETS = "/api/personnage", "/api/personnages"
MONEY_WORDS = ("spent", "budget", "left", "unknown", "paid", "price")


class CharacterBase(AccessBase):
    def sheet(self, client, collection=db.DEFAULT):
        return next(c for c in client.get(SHEETS).json() if c["id"] == collection)

    def call(self, method, path, body, collection=db.DEFAULT, client=None):
        answer = (client or self.admin).request(method, path, json=body, headers=on(collection))
        self.assertLess(answer.status_code, 300, answer.text)
        return answer.json()

    def paid(self, volume_id, price, day=None, collection=db.DEFAULT):
        self.call("PUT", f"/api/volumes/{volume_id}/personal", {"paid_price": price, "purchase_date": day or timeutil.today()}, collection)


class NameTests(CharacterBase):
    def test_a_name_is_cleaned_replaced_and_erased(self):
        self.assertIsNone(self.sheet(self.admin)["character"])
        for typed, kept in (("  Aiko \n la\tLame ", "Aiko la Lame"), ("é" * 40, "é" * 40), (" " * 30 + "Ren" + " " * 30, "Ren"), ("", None), ("Ren", "Ren"), (None, None), ("   ", None)):
            with self.subTest(typed):
                self.assertEqual(self.call("PUT", URL, {"name": typed}), {"character": kept})
                self.assertEqual(self.sheet(self.admin)["character"], kept)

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
                    db.set_setting(connection, "monthly_budget", 25)
                    connection.execute("INSERT INTO ledger(kind, amount, booked_on, source, source_id, created_at, updated_at) VALUES('achat', 10, ?, 'manuel', 'x', 'a', 'a')", (timeutil.today(),))
                db.close(other)
        found = self.sheet(self.admin, other)
        self.assertEqual((found["character"], found["mana"]), (None, {"spent": 10.0, "month": 10.0, "budget": 25.0, "left": 15.0, "unknown": 0}))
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
        self.assertEqual((here["character"], here["mana"]["spent"], there["character"], there["mana"]["spent"]), (None, 0, "Aiko", 7.5))

    def test_a_viewer_receives_neither_money_nor_reading(self):
        shared = self.new_collection(self.admin, "Salon")
        ids = self.fill(shared)
        self.paid(ids[0], 71.37, collection=shared)
        self.call("PUT", "/api/settings", {"monthly_budget": 83}, shared)
        self.call("POST", f"/api/volumes/{ids[0]}/read", {"read": True}, shared)
        full = self.sheet(self.admin, shared)
        self.assertEqual((full["read"], full["series"][0]["read"], full["mana"]["spent"]), (1, 1, 71.37))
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
    def mana(self):
        """Mana affiché, toujours égal à l'écran Budget."""
        found, screen = self.sheet(self.admin)["mana"], self.admin.get("/api/budget/overview").json()
        self.assertEqual((found["spent"], found["month"]), (screen["collection"]["paid_recorded"], screen["paid"]))
        shown = screen["budget"] > 0
        self.assertEqual((found["budget"], found["left"]), (screen["budget"], screen["available"]) if shown else (None, None))
        return found

    def test_without_purchase_nor_budget(self):
        self.assertEqual(self.mana(), {"spent": 0, "month": 0, "budget": None, "left": None, "unknown": 0})
        self.call("PUT", "/api/settings", {"monthly_budget": 0})
        self.assertEqual((self.mana()["budget"], self.mana()["left"]), (None, None))

    def test_an_unknown_price_is_not_a_gift(self):
        ids = self.fill(db.DEFAULT)
        self.assertEqual(self.mana()["unknown"], 3)
        self.paid(ids[0], 0)
        self.paid(ids[1], 7.5)
        self.assertEqual((self.mana()["unknown"], self.mana()["spent"]), (1, 7.5))
        purchases.add_copy(ids[2], paid_price=4)  # un second exemplaire ne dit rien du premier
        self.assertEqual((self.mana()["unknown"], self.mana()["spent"]), (1, 11.5))
        self.call("PUT", f"/api/volumes/{ids[2]}/owned", {"owned": False})
        self.assertEqual(self.mana()["unknown"], 0)  # plus possédé : rien à connaître

    def test_a_gift_received_from_the_list(self):
        volume_id = self.fill(db.DEFAULT)[2]
        self.call("PUT", f"/api/volumes/{volume_id}/owned", {"owned": False})
        self.call("POST", "/api/todos", {"kind": "volume", "ref_id": volume_id, "label": "Tome 3"})
        self.call("POST", f"/api/volumes/{volume_id}/buy", {"price": 0})
        self.assertEqual((self.mana()["unknown"], self.mana()["spent"]), (2, 0))

    def test_volumes_paid_with_their_box(self):
        made = library.create_series(title="En coffret", publisher="Éditeur fictif", released=3, owned="3")
        purchases.create_box(made["edition_id"], "Coffret 1-2", "1-2", owned=True, paid_price=15)
        self.assertEqual((self.mana()["unknown"], self.mana()["spent"]), (1, 15))

    def test_shipping_refund_and_resale(self):
        for kind, amount in (("achat", 20), ("port", 3), ("remboursement", 5), ("revente", 12)):
            self.call("POST", "/api/ledger", {"kind": kind, "amount": amount, "booked_on": timeutil.today(), "label": "Fictif"})
        self.call("POST", "/api/ledger", {"kind": "achat", "amount": 9, "booked_on": "2020-01-15", "label": "Ancien"})
        found = self.mana()
        self.assertEqual((found["spent"], found["month"]), (27, 18))

    def test_budget_left_then_exceeded(self):
        ids = self.fill(db.DEFAULT)
        self.call("PUT", "/api/settings", {"monthly_budget": 20})
        self.paid(ids[0], 7.5)
        self.assertEqual([self.mana()[k] for k in ("month", "budget", "left")], [7.5, 20, 12.5])
        self.call("PUT", f"/api/volumes/{ids[2]}/owned", {"owned": False})
        self.call("POST", "/api/todos", {"kind": "volume", "ref_id": ids[2], "label": "Tome 3"})
        todo = self.admin.get("/api/todos").json()[0]["id"]
        self.call("POST", f"/api/todos/{todo}/order", {"price": 10})
        self.assertEqual([self.mana()[k] for k in ("month", "left")], [7.5, 2.5])  # commandé : engagé, pas encore dépensé
        self.paid(ids[1], 15)
        self.assertEqual([self.mana()[k] for k in ("month", "left")], [22.5, -12.5])

    def test_carried_over_and_exceptional_budget(self):
        self.call("PUT", "/api/settings", {"monthly_budget": 20, "budget_carry_over": True})
        purchases.add_budget("exceptionnel", 50, label=f"{timeutil.today()[:7]} salon")
        self.assertEqual(self.mana()["budget"], 90)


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
