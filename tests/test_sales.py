"""Vente des doubles : tableau de recette, anciennes routes, reprise v21 → v22, deux appareils."""
import sqlite3
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

from app import backup, config, db, ledger, link, migrations, purchases, sales
from tests.test_access import AccessBase, on
from tests.test_link import LinkBase


class SalesBase(AccessBase):
    def setUp(self):
        super().setUp()
        self.ids = self.fill(db.DEFAULT)

    def double(self, volume=None, collection=db.DEFAULT, **values):
        """Ajoute un exemplaire en plus. → son uid."""
        volume = volume or self.ids[0]
        with db.use(collection):
            made = purchases.add_copy(volume, **values)
            with db.session() as connection:
                return connection.execute("SELECT uid FROM copies WHERE id=?", (made["copy_id"],)).fetchone()[0]

    def sell(self, *copies, request=None, headers=None, **values):
        return self.admin.post("/api/ventes", headers=headers, json={
            "request_id": request or uuid.uuid4().hex, "items": [{"copy": c, "price": 5, **values} for c in copies]})

    def view(self, headers=None):
        return self.admin.get("/api/ventes", headers=headers).json()

    def count(self, volume=None, headers=None):
        return self.admin.get(f"/api/volumes/{volume or self.ids[0]}/copies", headers=headers).json()["count"]

    def resale(self):
        return self.admin.get("/api/ledger").json()["totals"]["resale"]


class RecipeTests(SalesBase):
    def test_one_copy_cannot_be_sold(self):
        self.assertEqual(self.view()["copies"], [])
        for target in (self.ids[0], "inconnu"):
            self.assertEqual(self.sell(target).status_code, 409)
            self.assertEqual(self.admin.put("/api/ventes/annonces", json={"copies": [target]}).status_code, 409)
        self.assertEqual((self.count(), self.view()["sales"]), (1, []))

    def test_two_copies_one_for_sale(self):
        copy = self.double(paid_price=6)
        value = self.admin.get("/api/data").json()["stats"]["totals"]
        listed = self.admin.put("/api/ventes/annonces", json={"copies": [copy], "asking_price": 4.5, "channel": "Bourse"})
        self.assertEqual(listed.json(), {"listed": 1})
        self.assertEqual(self.count(), 2)
        after = self.admin.get("/api/data").json()["stats"]["totals"]
        self.assertEqual(after, value)  # en vente = toujours possédé : ni valeur ni compteur ne bougent
        volume = next(v for v in self.admin.get("/api/data").json()["volumes"] if v["id"] == self.ids[0])
        self.assertEqual(volume["copies"], 1)
        view = self.view()
        self.assertEqual((view["summary"]["listed"], view["summary"]["asking"], view["copies"][0]["stock"]), (1, 4.5, 2))
        self.assertEqual(self.sell(copy, price=4, fees=0.5, sold_at="2026-02-03").status_code, 200)
        view = self.view()
        self.assertEqual((self.count(), view["copies"], len(view["sales"])), (1, [], 1))
        sale = view["sales"][0]
        self.assertEqual((sale["price"], sale["fees"], sale["net"], sale["channel"], sale["sold_at"]), (4, 0.5, 3.5, "Bourse", "2026-02-03"))
        # Recette nette à part ; le prix payé reste une dépense.
        totals = self.admin.get("/api/ledger").json()["totals"]
        self.assertEqual((totals["paid"], totals["resale"]), (6, 3.5))
        self.assertEqual(self.sell(copy).status_code, 409)

    def test_three_copies_then_the_double_sold(self):
        kept, sold = self.double(), self.double()
        self.assertEqual(self.sell(sold).status_code, 200)
        self.assertEqual(self.count(), 2)
        self.assertEqual([(c["uid"], c["blocked"]) for c in self.view()["copies"]], [(kept, None)])

    def test_same_request_twice_sells_once(self):
        copy = self.double()
        first, again = self.sell(copy, request="demande-1"), self.sell(copy, request="demande-1")
        self.assertEqual((first.status_code, first.json()), (again.status_code, again.json()))
        for other in ({"price": 50}, {"price": None}, {"fees": 1}, {"sold_at": "2026-01-02"}, {"channel": "Ailleurs"}):
            refused = self.sell(copy, request="demande-1", **other)
            self.assertEqual(refused.status_code, 409, other)
            self.assertIn("déjà enregistrée", refused.json()["detail"])
        self.assertEqual(self.sell(copy, request="demande-2").status_code, 409)
        self.assertEqual(self.sell(self.double(), request="demande-1").status_code, 409)
        self.assertEqual((len(self.view()["sales"]), self.resale(), self.count()), (1, 5, 2))

    def test_simultaneous_requests_sell_once(self):
        copy, codes = self.double(), []
        threads = [threading.Thread(target=lambda: codes.append(self.sell(copy).status_code)) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(codes), [200] + [409] * 5)
        self.assertEqual((len(self.view()["sales"]), self.resale()), (1, 5))

    def test_cancelled_sale_restores_the_same_copy_once(self):
        copy = self.double(condition="Bon", paid_price=6)
        self.admin.put("/api/ventes/annonces", json={"copies": [copy], "asking_price": 7})
        before = self.view()["copies"]
        uid = self.sell(copy, request="demande-1").json()["sales"][0]["uid"]
        for _ in range(3):
            answer = self.admin.post(f"/api/ventes/{uid}/annuler", json={})
            self.assertEqual((answer.status_code, answer.json()["stock"]), (200, 2))
        self.assertEqual(self.view()["copies"], before)  # même exemplaire, toujours en vente au même prix
        self.assertEqual((self.count(), self.resale()), (2, 0))
        # Une ancienne demande rejouée après l'annulation ne revend pas l'exemplaire.
        again = self.sell(copy, request="demande-1")
        self.assertEqual(again.status_code, 200)
        self.assertTrue(again.json()["sales"][0]["cancelled_at"])  # la réponse dit que la vente est annulée
        self.assertEqual((self.count(), self.resale()), (2, 0))
        self.assertEqual(self.sell(copy).status_code, 200)
        self.assertEqual((self.count(), self.resale(), len(self.view()["sales"])), (1, 5, 2))

    def test_same_isbn_in_another_collection_is_untouched(self):
        other = self.new_collection(self.admin, "Collectors")
        volume = self.fill(other)[0]
        mine, theirs = self.double(), self.double(volume, other)
        self.assertEqual(self.sell(mine, headers=on(other)).status_code, 409)
        before = self.view(on(other))
        self.assertEqual(self.sell(mine).status_code, 200)
        self.assertEqual(self.view(on(other)), before)
        self.assertEqual((self.count(), self.count(volume, on(other))), (1, 2))
        self.assertEqual(before["copies"][0]["uid"], theirs)


class GuardTests(SalesBase):
    def test_group_is_all_or_nothing(self):
        good, lent = self.double(self.ids[0]), self.double(self.ids[1])
        self.assertEqual(self.admin.post("/api/loans", json={"borrower": "Ami", "volume_ids": [self.ids[1]], "copy_uid": lent}).json()["added"], 1)
        refused = self.sell(good, lent)
        self.assertEqual((refused.status_code, [c["copy"] for c in refused.json()["conflicts"]]), (409, [lent]))
        self.assertIn("Ami", refused.json()["conflicts"][0]["reason"])
        self.assertEqual((self.view()["sales"], self.count()), ([], 2))
        self.assertEqual(self.sell(good, good).status_code, 409)
        loan = self.admin.get("/api/loans").json()[0]["id"]
        self.admin.post(f"/api/loans/{loan}/return", json={})
        self.assertEqual(self.sell(good, lent).status_code, 200)

    def test_last_copies_of_an_unticked_volume_are_kept(self):
        a, b = self.double(), self.double()
        self.admin.put(f"/api/volumes/{self.ids[0]}/owned", json={"owned": False})
        self.assertEqual(self.sell(a, b).status_code, 409)
        self.assertEqual(self.sell(a).status_code, 200)
        self.assertEqual(self.sell(b).status_code, 409)
        self.assertEqual(self.admin.put("/api/ventes/annonces", json={"copies": [b]}).status_code, 409)

    def test_copies_of_an_unticked_volume_keep_their_value(self):
        def worth():
            return self.admin.get("/api/budget/overview").json()["valuation"]
        self.double(), self.double()
        before = worth()
        price = before["estimated_value"] / before["owned"]
        self.admin.put(f"/api/volumes/{self.ids[0]}/owned", json={"owned": False})
        after = worth()
        self.assertEqual(after["owned"], before["owned"] - 1)
        self.assertAlmostEqual(after["estimated_value"], before["estimated_value"] - price, places=2)

    def test_lending_the_first_copy_leaves_the_double_sellable(self):
        copy = self.double()
        self.admin.post("/api/loans", json={"borrower": "Ami", "volume_ids": [self.ids[0]]})
        self.assertEqual(self.admin.post("/api/loans", json={"borrower": "Autre", "volume_ids": [self.ids[0]]}).json()["added"], 0)
        self.assertEqual(self.sell(copy).status_code, 200)
        self.assertEqual(self.admin.post("/api/loans", json={"borrower": "X", "volume_ids": [self.ids[0]], "copy_uid": copy}).status_code, 409)

    def test_withdraw_is_not_a_sale(self):
        copy = self.double()
        self.admin.put("/api/ventes/annonces", json={"copies": [copy], "asking_price": 4})
        self.assertEqual(self.admin.request("DELETE", "/api/ventes/annonces", json={"copies": [copy]}).json(), {"withdrawn": 1})
        view = self.view()
        self.assertEqual((view["copies"][0]["status"], view["copies"][0]["asking_price"], view["sales"], self.count()), ("possede", None, [], 2))

    def test_unknown_price_stays_empty(self):
        self.assertEqual(self.sell(self.double(), price=None).json()["sales"][0]["price"], None)
        summary = self.view()["summary"]
        self.assertEqual((summary["unknown_price"], summary["revenue"], summary["net"], self.resale()), (1, None, None, 0))

    def test_fees_of_an_unknown_price_are_an_expense(self):
        ledger_totals = lambda: self.admin.get("/api/ledger").json()["totals"]  # noqa: E731
        before = ledger_totals()
        uid = self.sell(self.double(), price=None, fees=3).json()["sales"][0]["uid"]
        summary, totals = self.view()["summary"], ledger_totals()
        self.assertEqual((summary["revenue"], summary["fees"], summary["net"]), (None, 3, -3))
        self.assertEqual((totals["resale"], totals["paid"] - before["paid"], totals["net"] - before["net"]), (0, 3, 3))
        self.sell(self.double(), price=10, fees=1)
        summary, totals = self.view()["summary"], ledger_totals()
        self.assertEqual((summary["revenue"], summary["fees"], summary["net"], before["net"] - totals["net"]), (10, 4, 6, 6))
        with db.session() as c:  # prix retrouvé : la dépense devient une déduction de la recette
            sales.amend(c, c.execute("SELECT copy_uid FROM sales WHERE uid=?", (uid,)).fetchone()[0], {"sold_price": 8})
        self.assertEqual((self.resale(), ledger_totals()["paid"]), (14, before["paid"]))
        for sale in self.view()["sales"]:
            self.admin.post(f"/api/ventes/{sale['uid']}/annuler", json={})
        self.assertEqual(ledger_totals(), before)

    def test_cancelling_an_unknown_price_removes_its_fees(self):
        before = self.admin.get("/api/ledger").json()["totals"]
        uid = self.sell(self.double(), price=None, fees=3).json()["sales"][0]["uid"]
        self.admin.post(f"/api/ventes/{uid}/annuler", json={})
        self.assertEqual(self.admin.get("/api/ledger").json()["totals"], before)

    def test_reader_sees_but_cannot_sell(self):
        copy = self.double()
        reader, reader_id = self.account("lea")
        self.admin.put(f"/api/collections/{db.DEFAULT}/membres/{reader_id}", json={"role": "lecteur"})
        self.assertEqual(len(reader.get("/api/ventes", headers=on(db.DEFAULT)).json()["copies"]), 1)
        body = {"request_id": "demande-1", "items": [{"copy": copy}]}
        self.assertEqual(reader.post("/api/ventes", headers=on(db.DEFAULT), json=body).status_code, 403)

    def test_bad_input_is_refused(self):
        copy = self.double()
        self.assertEqual(self.sell(copy, price=-1).status_code, 422)
        for day in ("hier", "2026-13-45", "2026-02-30"):
            self.assertEqual(self.sell(copy, sold_at=day).status_code, 422, day)
        self.assertIn("n'existe pas", self.sell(copy, sold_at="2026-02-30").json()["detail"])
        self.assertEqual(self.admin.patch("/api/copies/1", json={"sold_at": "2026-02-30"}).status_code, 422)
        self.assertEqual(self.admin.post("/api/ventes", json={"request_id": "demande-1", "items": []}).status_code, 422)
        self.assertEqual(self.admin.post("/api/ventes/inconnue/annuler", json={}).status_code, 404)


class OldRouteTests(SalesBase):
    """PATCH et DELETE /api/copies : les anciens écrans suivent les mêmes règles."""

    def row(self, uid):
        return next(c for c in self.admin.get(f"/api/volumes/{self.ids[0]}/copies").json()["extra"] if c["uid"] == uid)

    def test_sell_amend_and_cancel(self):
        copy = self.double()
        number = self.row(copy)["id"]
        patch = lambda **values: self.admin.patch(f"/api/copies/{number}", json=values)  # noqa: E731
        self.assertEqual(patch(status="vendu", sold_price=3).status_code, 200)
        self.assertEqual((len(self.view()["sales"]), self.resale(), self.count()), (1, 3, 1))
        self.assertEqual(patch(sold_price=4, note="corrigé").status_code, 200)
        self.assertEqual((self.view()["sales"][0]["price"], self.resale(), self.row(copy)["note"]), (4, 4, "corrigé"))
        self.assertEqual(self.admin.delete(f"/api/copies/{number}").status_code, 409)
        self.assertEqual(patch(status="possede").status_code, 200)
        self.assertEqual((self.row(copy)["status"], self.row(copy)["sold_price"], self.resale(), self.count()), ("possede", None, 0, 2))
        self.assertEqual(self.admin.delete(f"/api/copies/{number}").status_code, 200)

    def test_lent_copy_is_protected(self):
        copy = self.double()
        self.admin.post("/api/loans", json={"borrower": "Ami", "volume_ids": [self.ids[0]], "copy_uid": copy})
        number = self.row(copy)["id"]
        for status in ("vendu", "a_vendre"):
            self.assertEqual(self.admin.patch(f"/api/copies/{number}", json={"status": status}).status_code, 409)
        self.assertEqual(self.admin.delete(f"/api/copies/{number}").status_code, 409)
        self.assertEqual((self.count(), self.view()["copies"][0]["blocked"]), (2, "Prêté à Ami"))

    def test_sold_copy_without_a_sale_is_explained(self):
        copy = self.double()
        number = self.row(copy)["id"]
        with db.session() as c:
            c.execute("UPDATE copies SET status='vendu' WHERE uid=?", (copy,))
        for change in ({"status": "possede"}, {"status": "vendu"}, {"sold_price": 4}):
            answer = self.admin.patch(f"/api/copies/{number}", json=change)
            self.assertEqual(answer.status_code, 409)
            self.assertIn("aucune vente ne lui correspond", answer.json()["detail"])
        self.assertEqual(self.admin.delete(f"/api/copies/{number}").status_code, 200)

    def test_last_copy_is_protected(self):
        copy = self.double()
        self.admin.put(f"/api/volumes/{self.ids[0]}/owned", json={"owned": False})
        self.assertEqual(self.admin.patch(f"/api/copies/{self.row(copy)['id']}", json={"status": "vendu"}).status_code, 409)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.config = mock.patch.multiple(config, DATA_DIR=root, DB_PATH=root / "t.db")
        self.config.start()
        db.reset_for_tests()

    def tearDown(self):
        db.reset_for_tests()
        self.config.stop()
        self.directory.cleanup()

    def old_base(self):
        """Vraie base v21 : les 21 premières migrations, sans la suivante."""
        with mock.patch.multiple(migrations, MIGRATIONS=migrations.MIGRATIONS[:21], LATEST=21):
            with db.session() as c:
                c.executescript("""
                    INSERT INTO local_possessions VALUES('v1',1,'2025-01-01'),('v2',1,'2025-01-01');
                    INSERT INTO copies(volume_id, paid_price, purchase_date, status, sold_price, sold_at, created_at) VALUES
                        ('v1',6,'2025-01-01','vendu',4.5,'2025-06-01','2025-01-01'), ('v1',6,'2025-01-01','vendu',NULL,NULL,'2025-01-02'),
                        ('v2',6,'2025-01-01','a_vendre',NULL,NULL,'2025-01-01'), ('v2',7,'2025-01-01','possede',NULL,NULL,'2025-01-01');
                    INSERT INTO loans(volume_id, borrower, lent_at) VALUES('v2','Ami','2025-02-01');""")
                for row in c.execute("SELECT id FROM copies").fetchall():
                    ledger.sync_copy(c, row[0])
            db.reset_for_tests()
        return self.state()

    def state(self):
        c = sqlite3.connect(config.DB_PATH)
        try:
            tables = migrations.inventory(c)
            tables.pop("sales", None)
            return (tables, c.execute("SELECT id, uid, volume_id, paid_price, status, sold_price, sold_at FROM copies ORDER BY id").fetchall(),
                    c.execute("SELECT source, source_id, kind, amount, booked_on FROM ledger ORDER BY id").fetchall())
        finally:
            c.close()

    def test_v21_keeps_inventory_and_amounts(self):
        before = self.old_base()
        with db.session() as c:
            self.assertEqual(migrations.current_version(c), migrations.LATEST)
            found = [tuple(r) for r in c.execute("SELECT copy_uid, price, fees, sold_at, previous_status FROM sales ORDER BY created_at")]
        self.assertEqual(found, [(before[1][1][1], None, 0, None, "possede"), (before[1][0][1], 4.5, 0, "2025-06-01", "possede")])
        self.assertEqual(self.state(), before)
        self.assertEqual(len(list((config.DATA_DIR / "backups").glob("pre-migration-v21-*.db"))), 1)
        with db.session() as c:  # rejouée : rien de plus
            migrations._v22(c)
            for row in c.execute("SELECT id FROM copies").fetchall():
                ledger.sync_copy(c, row[0])
        self.assertEqual(self.state(), before)
        with db.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 2)

    def test_two_devices_take_over_the_same_sale(self):
        self.old_base()
        copy = config.DATA_DIR / "autre.db"
        copy.write_bytes(config.DB_PATH.read_bytes())
        uids = []
        for path in (config.DB_PATH, copy):
            with mock.patch.object(config, "DB_PATH", path), db.session() as c:
                uids.append([r[0] for r in c.execute("SELECT uid FROM sales ORDER BY uid")])
            db.reset_for_tests()
        self.assertEqual(*uids)

    def test_taken_over_sale_can_be_cancelled(self):
        self.old_base()
        with db.session() as c:
            uid = c.execute("SELECT uid FROM sales WHERE price=4.5").fetchone()[0]
            sales.cancel(c, uid)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM copies WHERE status='vendu'").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM ledger WHERE kind='revente'").fetchone()[0], 0)

    def test_backup_file_from_before_the_sales_table(self):
        self.old_base()
        with db.session():
            data = backup.personal_json()
        for name in ("sales",):
            data["tables"].pop(name)
        before = self.state()[1:]
        backup.restore_personal(data, snapshot_first=False)
        with db.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*), SUM(price) FROM sales WHERE cancelled_at IS NULL").fetchone()[:], (2, 4.5))
        self.assertEqual(self.state()[1:], before)

    def test_backup_file_keeps_the_sales(self):
        self.old_base()
        with db.session() as c:
            before = [tuple(r) for r in c.execute("SELECT * FROM sales ORDER BY uid")]
        backup.restore_personal(backup.personal_json(), snapshot_first=False)
        with db.session() as c:
            self.assertEqual([tuple(r) for r in c.execute("SELECT * FROM sales ORDER BY uid")], before)


class RestoreTests(SalesBase):
    def setUp(self):
        super().setUp()
        self.copy = self.double(paid_price=3)
        self.sell(self.copy, price=9, fees=2)
        self.data = backup.personal_json()

    def test_copy_that_contradicts_its_sale_is_realigned(self):
        for row in self.data["tables"]["copies"]:
            row.update(status="possede", sold_price=None, sold_at=None)
        self.data["tables"]["ledger"] = [r for r in self.data["tables"]["ledger"] if r["kind"] != "revente"]
        backup.restore_personal(self.data, snapshot_first=False)
        self.assertEqual((self.count(), self.resale(), self.view()["copies"]), (1, 7, []))
        self.assertEqual(self.sell(self.copy).status_code, 409)
        self.assertEqual(self.admin.post(f"/api/ventes/{self.view()['sales'][0]['uid']}/annuler", json={}).json()["stock"], 2)

    def test_impossible_sales_are_refused_before_writing(self):
        before, sale = self.view(), self.data["tables"]["sales"][0]
        files = {"vendu deux fois": [sale, {**sale, "uid": "autre", "request_id": None}], "figure deux fois": [sale, sale],
                 "incomplète": [{**sale, "copy_uid": None}], "illisibles": ["?"]}
        for message, rows in files.items():
            data = {**self.data, "tables": {**self.data["tables"], "sales": rows}}
            answer = self.admin.post("/api/backup/restore", json=data)
            self.assertEqual(answer.status_code, 422, message)
            self.assertIn(message, answer.json()["detail"])
        self.assertEqual(self.view(), before)
        self.assertEqual(list((config.DATA_DIR / "backups").glob("pre-restore-*")), [])


class ModifyTests(SalesBase):
    """« Modifier la vente » : montants remplacés, jamais ajoutés."""

    def setUp(self):
        super().setUp()
        self.copy = self.double(paid_price=6, purchase_date="2025-01-01")
        self.uid = self.sell(self.copy, price=10, fees=2, sold_at="2025-12-31", channel="Bourse").json()["sales"][0]["uid"]

    def modify(self, client=None, seen=None, uid=None, headers=None, **values):
        sale = next(s for s in self.view()["sales"] if s["uid"] == self.uid)
        shown = {k: sale[k] for k in ("price", "fees", "sold_at", "channel")}
        return (client or self.admin).patch(f"/api/ventes/{uid or self.uid}", headers=headers, json={**shown, **values, "seen": seen or shown})

    def lines(self):
        with db.session() as connection:
            return [tuple(r) for r in connection.execute("SELECT kind, amount, booked_on FROM ledger WHERE kind<>'achat' ORDER BY kind")]

    def test_amounts_are_replaced_and_the_copy_stays_sold(self):
        self.assertEqual(self.lines(), [("revente", 8, "2025-12-31")])
        self.assertEqual(self.modify(price=7, fees=1, channel="Site").status_code, 200)
        self.assertEqual(self.lines(), [("revente", 6, "2025-12-31")])
        self.assertEqual(self.modify(sold_at="2026-02-03").status_code, 200)  # autre mois, autre année : une seule ligne, déplacée
        self.assertEqual(self.lines(), [("revente", 6, "2026-02-03")])
        view = self.view()
        self.assertEqual((view["summary"]["sold"], view["summary"]["revenue"], view["summary"]["net"], view["copies"]), (1, 7, 6, []))
        sale = view["sales"][0]
        self.assertEqual((sale["uid"], sale["copy"], sale["channel"]), (self.uid, self.copy, "Site"))
        with db.session() as connection:
            self.assertEqual(tuple(connection.execute("SELECT status, sold_price, sold_at FROM copies").fetchone()), ("vendu", 7, "2026-02-03"))
        self.assertEqual(self.count(), 1)

    def test_unknown_price_then_known_again(self):
        self.assertEqual(self.modify(price=None).status_code, 200)
        self.assertEqual(self.lines(), [("port", 2, "2025-12-31")])  # frais seuls : une dépense
        self.assertIsNone(self.view()["summary"]["revenue"])
        self.assertEqual(self.modify(price=0).status_code, 200)  # donné : ce n'est pas « inconnu »
        self.assertEqual((self.view()["summary"]["revenue"], self.lines()), (0, [("revente", -2, "2025-12-31")]))
        self.assertEqual(self.modify(price=5, fees=0).status_code, 200)
        self.assertEqual(self.lines(), [("revente", 5, "2025-12-31")])

    def test_two_screens_never_overwrite_each_other(self):
        shown = {"price": 10, "fees": 2, "sold_at": "2025-12-31", "channel": "Bourse"}
        self.assertEqual(self.modify(seen=shown, price=7).status_code, 200)
        self.assertEqual(self.modify(seen=shown, price=7).status_code, 200)  # même demande renvoyée
        refused = self.modify(seen=shown, price=9)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("modifiée ailleurs", refused.json()["detail"])
        self.assertEqual(self.view()["sales"][0]["price"], 7)
        answers, gate = [], threading.Barrier(2)
        seen = {**shown, "price": 7}

        def change(price):
            gate.wait()
            answers.append(self.modify(seen=seen, price=price).status_code)
        threads = [threading.Thread(target=change, args=(p,)) for p in (3, 4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(answers), [200, 409])
        self.assertEqual(len(self.lines()), 1)

    def test_cancel_after_a_change_leaves_nothing(self):
        self.modify(price=20, sold_at="2026-01-15")
        self.assertEqual(self.admin.post(f"/api/ventes/{self.uid}/annuler").status_code, 200)
        self.assertEqual((self.lines(), self.count(), self.view()["copies"][0]["uid"]), ([], 2, self.copy))
        refused = self.modify(price=1)
        self.assertEqual((refused.status_code, "annulée" in refused.json()["detail"]), (409, True))
        self.assertEqual(self.lines(), [])

    def test_who_and_what_is_refused(self):
        lea, lea_id = self.account("lea")
        for role, code in ((None, 404), ("lecteur", 403), ("contributeur", 200)):
            if role:
                self.admin.put(f"/api/collections/{db.DEFAULT}/membres/{lea_id}", json={"role": role})
            self.assertEqual(self.modify(lea, price=9, headers=on(db.DEFAULT)).status_code, code)
        for values in ({"price": -1}, {"fees": -1}, {"sold_at": "2026-02-30"}, {"channel": "x" * 121}):
            self.assertEqual(self.modify(**values).status_code, 422, values)
        self.assertEqual(self.modify(sold_at=None).status_code, 409)
        self.assertEqual(self.modify(uid="inconnue").status_code, 404)
        self.assertEqual(self.admin.patch(f"/api/ventes/{self.uid}", json={"price": 1}).status_code, 422)  # valeurs affichées obligatoires
        other = self.new_collection(self.admin, "Bureau")
        self.assertEqual(self.modify(price=1, headers=on(other)).status_code, 404)

    def test_backup_file_and_rebuilt_ledger_keep_the_change(self):
        self.modify(price=7, fees=1, sold_at="2026-02-03")
        saved = backup.personal_json()
        self.modify(price=99)
        backup.restore_personal(saved)
        self.assertEqual(self.lines(), [("revente", 6, "2026-02-03")])
        with db.session() as connection:
            ledger.rebuild(connection)
        self.assertEqual(self.lines(), [("revente", 6, "2026-02-03")])

    def test_copy_deleted_since_keeps_one_line(self):
        with db.session() as connection:
            connection.execute("DELETE FROM copies")
            sales.settle(connection, self.copy)
            connection.execute("DELETE FROM ledger WHERE source='copie'")
        self.assertEqual(self.lines(), [("revente", 8, "2025-12-31")])
        self.assertEqual(self.modify(price=5, fees=0).status_code, 200)
        self.assertEqual(self.lines(), [("revente", 5, "2025-12-31")])


class TwoDevicesTests(LinkBase):
    def setUp(self):
        super().setUp()
        self.add(self.server, "Série fictive")
        self.volume = self.server.sql("SELECT id FROM volumes ORDER BY number LIMIT 1")[0][0]
        with self.server:
            purchases.add_copy(self.volume, paid_price=6, purchase_date="2026-01-01")
        self.copy = self.server.sql("SELECT uid FROM copies")[0][0]
        self.pair()
        self.sync()

    def sell(self, world, price, day="2026-05-01"):
        with world, db.session() as connection:
            return sales.sell(connection, uuid.uuid4().hex, [{"copy": self.copy, "price": price, "sold_at": day}])["sales"][0]["uid"]

    def cancel(self, world):
        with world, db.session() as connection:
            sales.cancel(connection, connection.execute("SELECT uid FROM sales WHERE cancelled_at IS NULL").fetchone()[0])

    def state(self, world):
        return (world.sql("SELECT status, sold_price FROM copies")[0], world.sql("SELECT COUNT(*) FROM sales WHERE cancelled_at IS NULL")[0][0],
                world.sql("SELECT COALESCE(SUM(amount), 0) FROM ledger WHERE kind='revente'")[0][0])

    def settle(self):
        for _ in range(3):
            self.sync()

    def test_sale_made_offline_reaches_the_server(self):
        self.sell(self.phone, 5)
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()

    def edit(self, world, **changes):
        with world, db.session() as connection:
            sale = dict(connection.execute("SELECT * FROM sales WHERE cancelled_at IS NULL").fetchone())
            sales.modify(connection, sale["uid"], {**sale, **changes}, sale)

    def test_changed_sale_crosses_and_different_fields_are_merged(self):
        self.sell(self.phone, 5)
        self.settle()
        self.edit(self.phone, price=7, sold_at="2027-01-02")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 7), 1, 7))
            self.assertEqual(world.sql("SELECT booked_on FROM ledger WHERE kind='revente'"), [("2027-01-02",)])
        self.edit(self.phone, price=9)
        self.edit(self.server, fees=1, channel="Bourse")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT price, fees, channel FROM sales"), [(9, 1, "Bourse")])
            self.assertEqual(self.state(world)[2], 8)
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()

    def test_same_price_changed_on_both_sides_is_asked(self):
        self.sell(self.phone, 5)
        self.settle()
        self.edit(self.phone, price=7)
        self.edit(self.server, price=9)
        self.settle()
        self.assertEqual([w.sql("SELECT price FROM sales") for w in (self.phone, self.server)], [[(7,)], [(9,)]])  # d'ici le choix
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger WHERE kind='revente'"), [(1,)])
        with self.phone:
            self.assertEqual([c["table"] for c in link.conflicts()], ["sales"])
            link.resolve("telephone")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 7), 1, 7))
        self.assert_same()

    def test_changed_here_cancelled_there(self):
        self.sell(self.phone, 5)
        self.settle()
        self.edit(self.phone, price=7)
        self.cancel(self.server)
        self.settle()
        with self.phone:
            link.resolve("serveur")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("possede", None), 0, 0))
        self.assert_same()

    def test_same_copy_sold_on_both_devices(self):
        self.sell(self.phone, 5)
        self.sell(self.server, 8)
        self.settle()
        for world in (self.server, self.phone):  # avant même l'arbitrage : une sortie et une recette de chaque côté
            self.assertEqual(self.state(world)[1], 1)
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger WHERE kind='revente'"), [(1,)])
        with self.phone:
            conflicts = link.conflicts()
            self.assertEqual([(c["table"], [f["name"] for f in c["fields"]]) for c in conflicts], [("sales", ["price"])])
            self.assertIn("Vente · Série fictive", conflicts[0]["label"])
            link.resolve("telephone", conflicts[0]["table"], conflicts[0]["key"])
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))
        self.assert_same()

    def test_identical_sale_on_both_devices_is_one_sale(self):
        self.sell(self.phone, 5)
        self.sell(self.server, 5)
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))
        self.assert_same()

    def test_cancellation_then_repeated_exchanges(self):
        self.sell(self.phone, 5)
        self.settle()
        self.cancel(self.server)
        self.settle()
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("possede", None), 0, 0))
            self.assertEqual(world.sql("SELECT COUNT(*) FROM copies"), [(1,)])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM sales"), [(1,)])
        self.assert_same()

    def test_cancelled_here_while_corrected_there(self):
        self.sell(self.phone, 5)
        self.settle()
        with self.server, db.session() as connection:
            sales.amend(connection, self.copy, {"sold_price": 6})
        self.cancel(self.phone)
        self.settle()
        self.assertEqual(self.phone.sql("SELECT tbl FROM sync_conflicts"), [("sales",)])
        with self.phone:
            link.resolve("telephone")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("possede", None), 0, 0))
        self.assert_same()

    def conflict(self, table):
        with self.phone:
            found = link.conflicts()
        self.assertEqual([c["table"] for c in found], [table])
        return found[0]

    def test_deleted_there_while_sold_here_can_be_cancelled(self):
        with self.server:
            purchases.delete_copy(self.server.sql("SELECT id FROM copies")[0][0])
        self.sell(self.phone, 5)
        self.settle()
        self.assertEqual(self.conflict("copies")["effects"], {
            "telephone": "la fiche est remise sur le serveur.",
            "serveur": "la fiche est supprimée du téléphone. Sa vente reste comptée, marquée « à vérifier »."})
        with self.phone:
            link.resolve("serveur")
        self.settle()
        self.assert_same()
        for world in (self.server, self.phone):  # la vente reste comptée, et signalée
            self.assertEqual(world.sql("SELECT COUNT(*) FROM copies"), [(0,)])
            self.assertEqual(world.sql("SELECT kind, amount FROM ledger"), [("revente", 5)])
            with world, db.session() as connection:
                view = sales.overview(connection)
            self.assertEqual((view["summary"]["net"], view["summary"]["to_check"]), (5, 1))
            self.assertIn("à vérifier", view["sales"][0]["check"])
        self.cancel(self.server)
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger"), [(0,)])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM sales WHERE cancelled_at IS NULL"), [(0,)])
        self.assert_same()

    def test_deleted_there_while_sold_here_keeping_the_phone(self):
        with self.server:
            purchases.delete_copy(self.server.sql("SELECT id FROM copies")[0][0])
        self.sell(self.phone, 5)
        self.settle()
        with self.phone:
            link.resolve("telephone")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))
        self.assert_same()

    def first_copy_removed_there_double_sold_here(self):
        with self.server, db.session() as c:
            c.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,0,'2026-05-02')", (self.volume,))
        self.sell(self.phone, 5)
        self.settle()
        found = self.conflict("sales")
        self.assertIn("Vente à vérifier, plus aucun exemplaire · Série fictive", found["label"])
        self.assertEqual(found["effects"], {
            "telephone": "la vente reste, le premier exemplaire revient dans la collection.",
            "serveur": "la vente est annulée et l'exemplaire revient en stock, le premier exemplaire reste retiré."})
        self.assertEqual(found["fields"], [{"name": "Modification", "mine": "exemplaire vendu", "theirs": "premier exemplaire retiré"}])
        for world in (self.server, self.phone):  # rien n'est défait avant le choix
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))

    def stock(self, world):
        with world, db.session() as connection:
            return sales.stock(connection, [self.volume])[self.volume]

    def test_volume_emptied_by_both_sides_keeping_the_phone(self):
        self.first_copy_removed_there_double_sold_here()
        with self.phone:
            link.resolve("telephone")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual((self.stock(world), self.state(world)[1]), (1, 1))
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()

    def test_volume_emptied_by_both_sides_keeping_the_server(self):
        self.first_copy_removed_there_double_sold_here()
        with self.phone:
            link.resolve("serveur")
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual((self.stock(world), self.state(world)[1:]), (1, (0, 0)))
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()

    def test_volume_emptied_on_one_side_only_is_not_a_conflict(self):
        self.sell(self.server, 5)
        with self.server, db.session() as c:
            c.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,0,'2026-05-02')", (self.volume,))
        self.settle()
        self.assertEqual((self.stock(self.phone), self.phone.sql("SELECT COUNT(*) FROM sync_conflicts")), (0, [(0,)]))

    def lent_there_sold_here(self, choice):
        with self.server, db.session() as c:
            c.execute("INSERT INTO loans(volume_id, borrower, lent_at, copy_uid) VALUES(?,'Ami','2026-05-01',?)", (self.volume, self.copy))
        self.sell(self.phone, 5)
        self.settle()
        found = self.conflict("sales")
        self.assertIn("Vente à vérifier, exemplaire prêté", found["label"])
        self.assertEqual(found["fields"][0]["theirs"], "exemplaire prêté à Ami")
        self.assertEqual(found["effects"], {"telephone": "la vente reste, le prêt est noté rendu aujourd'hui.",
                                            "serveur": "la vente est annulée et l'exemplaire revient en stock, le prêt reste en cours."})
        with self.server, db.session() as connection:
            self.assertIn("à vérifier", sales.overview(connection)["sales"][0]["check"])
        with self.phone:
            link.resolve(choice)
        self.settle()
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()
        return [(self.state(w)[1], w.sql("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL")[0][0], w.sql("SELECT COUNT(*) FROM loans")[0][0])
                for w in (self.server, self.phone)]

    def test_lent_there_sold_here_keeping_the_sale(self):
        self.assertEqual(self.lent_there_sold_here("telephone"), [(1, 0, 1)] * 2)  # prêt clos, pas effacé

    def test_lent_there_sold_here_keeping_the_loan(self):
        self.assertEqual(self.lent_there_sold_here("serveur"), [(0, 1, 1)] * 2)

    def test_sold_here_while_listed_there(self):
        with self.server, db.session() as connection:
            sales.announce(connection, [self.copy], 9, "Bourse")
        self.sell(self.phone, 5)
        self.settle()
        for world in (self.server, self.phone):
            self.assertEqual(self.state(world), (("vendu", 5), 1, 5))
        self.assert_same()


if __name__ == "__main__":
    unittest.main()
