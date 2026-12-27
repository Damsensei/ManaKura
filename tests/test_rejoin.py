"""Tome ajouté à la main à une édition d'une source, puis cité par elle : un seul reste, sans rien perdre. Pages fictives."""
import sqlite3
import unittest
from datetime import timedelta
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, backup, catalog, config, covers, db, ledger, library, link, main, purchases, reading, rejoin, sales, transfer
from tests import fixtures as fx
from tests.test_link import PNG, LinkBase
from tests.test_source_changed import H, Site, SourceCase

EDITION = "e-ongoing"


def site(*volumes, owned=()):
    """La source cite en plus ces tomes, et l'utilisateur y possède `owned`."""
    collection = fx.collection_store()
    collection["publicCollection"]["tester"][0][1] += [{"id": f"p-{v}", "volume_id": v, "user_id": "u", "created_at": "2026-05-01"} for v in owned]
    collection["volumes"]["data"].update({v["id"]: v for v in volumes})

    def series(series_id):
        return {**fx.series_store(series_id), "volumes": fx.table(*fx.ONGOING_VOLS, *volumes)} if series_id == "s-ongoing" else fx.series_store(series_id)
    return Site(user=collection, series=series, authors=lambda _: fx.author_store())


def tome(vid="v-o4", number=4, **more):
    return {**fx.volume(vid, EDITION, number, fx.day(-1)), **more}


def traces(connection, volume_id):
    """Toutes les colonnes de toutes les tables qui désignent encore ce tome, hors la trace de la réunion."""
    found = []
    for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        where = " AND tbl<>'external_ids'" if table == "sync_base" else ""
        for column in connection.execute(f"PRAGMA table_info({table})").fetchall():
            if connection.execute(f"SELECT 1 FROM {table} WHERE instr(CAST({column['name']} AS TEXT), ?){where}", (volume_id,)).fetchone():
                found.append((table, column["name"]))
    return [f for f in found if f != ("external_ids", "entity_id")]


class RejoinCase(SourceCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.multiple(config, ADMIN_HASH=auth.hash_password("motdepasse"), SESSION_SECRET="z" * 40, COOKIE_SECURE=False))
        self.web = TestClient(main.app, headers=H)
        self.web.post("/api/login", json={"username": "admin", "password": "motdepasse"})
        self.assertIsNone(self.read(site()))

    def add(self, **values):
        reply = self.web.post(f"/api/local/editions/{EDITION}/volumes", json=values)
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["volume_id"]

    def numbered(self, number=4):
        return [r[0] for r in self.rows(f"SELECT id FROM volumes WHERE edition_id='{EDITION}' AND number={number} ORDER BY id")]

    def doubles(self):
        return self.web.get("/api/series/s-ongoing/sheet").json()["doubles"]

    def paid(self):
        return self.rows("SELECT ROUND(SUM(amount), 2) FROM ledger")[0][0]


class AddTests(RejoinCase):
    def test_volumes_are_added_to_an_edition_of_the_source(self):
        before = self.rows("SELECT COUNT(*) FROM volumes")[0][0]
        url = f"/api/local/editions/{EDITION}/volumes"
        for wrong in ({"numbers": "3-5"}, {"number": 3}, {"numbers": "4-5", "isbn": "9782000000019"}, {"number": 4, "paid_price": 7},
                      {"number": 4, "isbn": "12"}, {"number": 4, "isbn": fx.ONGOING_VOLS[0]["isbn"]}, {"numbers": "10001"}):
            self.assertEqual(self.web.post(url, json=wrong).status_code, 422, wrong)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM volumes")[0][0], before)
        self.add(isbn="978-2-00-000001-9", release_date="2026-12-20")
        self.assertEqual(self.rows("SELECT isbn, release_date FROM volumes WHERE number=4 AND edition_id='e-ongoing'"), [("9782000000019", "2026-12-20")])
        self.add(numbers="5-6", owned=True, paid_price=7.2)
        edition = next(e for e in self.payload()["editions"] if e["id"] == EDITION)
        self.assertEqual(sorted(v["number"] for v in self.payload()["volumes"] if v["edition_id"] == EDITION), [1, 2, 3, 4, 5, 6])
        self.assertGreaterEqual(edition["owned"], 2)
        self.assertEqual(self.paid(), 14.4)

    def test_new_edition_of_a_series_of_the_source(self):
        reply = self.web.post("/api/series/s-ongoing/editions", json={"title": "Perfect", "released": 2, "owned": "1"})
        self.assertEqual(reply.status_code, 201)
        self.assertIsNone(self.read(site(), "force"))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM volumes WHERE edition_id=?".replace("?", f"'{reply.json()['edition_id']}'")), [(2,)])


class ReturnTests(RejoinCase):
    def attach(self, volume_id):
        """De tout, sur le tome ajouté à la main."""
        purchases.add_copy(volume_id, paid_price=3, purchase_date="2026-04-01")
        purchases.add_copy(volume_id, paid_price=4, purchase_date="2026-04-02")
        reading.set_read(volume_id, True, "2026-06-01")
        covers.store(volume_id, PNG, "image/png")
        with db.session() as connection:
            uid = connection.execute("SELECT uid FROM copies ORDER BY id DESC LIMIT 1").fetchone()[0]
            connection.execute("UPDATE copies SET status='a_vendre' WHERE uid=?", (uid,))
        self.assertEqual(self.web.post("/api/ventes", json={"items": [{"copy": uid, "price": 6}], "sold_at": "2026-07-01", "request_id": "r" * 16}).status_code, 200)
        with db.session() as connection:
            connection.execute("UPDATE volume_notes SET location='Salon', note='Dédicacé' WHERE volume_id=?", (volume_id,))
            connection.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026-07-02')", (volume_id,))
            connection.execute("INSERT INTO lists(kind, name, created_at) VALUES('collection', 'À relire', '2026')")
            connection.execute("INSERT INTO list_items(list_id, ref_kind, ref_id) SELECT id, 'volume', ? FROM lists", (volume_id,))
            connection.execute("INSERT INTO todos(kind, ref_id, label, created_at, updated_at) VALUES('volume', ?, 'Second', '2026', '2026')", (volume_id,))
            connection.execute("INSERT INTO prices(volume_id, shop, condition, price, fetched_at) VALUES(?, 'fnac', 'neuf', 7.3, '2026-07-01')", (volume_id,))
            connection.execute("INSERT INTO price_history(volume_id, shop, condition, price, fetched_at) VALUES(?, 'fnac', 'neuf', 7.3, '2026-07-01')", (volume_id,))
            connection.execute("INSERT INTO notified VALUES(?, 'sortie', '2026')", (volume_id,))
            connection.execute("INSERT INTO source_decisions VALUES('mangacollec', 'volume', ?, 'ignore', 'true', '2026')", (volume_id,))

    def test_one_volume_remains_with_everything(self):
        old = self.add(number=4, owned=True, paid_price=7.2)
        self.attach(old)
        cover = self.rows(f"SELECT image_url FROM volumes WHERE id='{old}'")[0][0]
        before = self.paid()
        view = next(v for v in self.payload()["volumes"] if v["id"] == old)
        self.assertIsNone(self.read(site(tome())))
        self.assertEqual(self.numbered(), ["v-o4"])
        with db.session() as connection:
            self.assertEqual(traces(connection, old), [])
        after = next(v for v in self.payload()["volumes"] if v["id"] == "v-o4")
        for key in ("state", "paid", "image", "read", "loaned_to"):
            self.assertEqual(after.get(key), view.get(key), key)
        self.assertEqual((after["state"], self.paid(), after["image"]), ("possede", before, cover))
        self.assertEqual(self.doubles(), [])
        self.assertEqual(len(list((config.DATA_DIR / "backups").glob("pre-fusion-*.db"))), 1)
        self.assertIsNone(self.read(site(tome()), "force"))  # stable, et plus de copie
        self.assertEqual((self.numbered(), self.paid(), len(list((config.DATA_DIR / "backups").glob("pre-fusion-*.db")))), (["v-o4"], before, 1))
        self.assertEqual(next(v for v in self.payload()["volumes"] if v["id"] == "v-o4")["image"], cover)

    def test_every_reference_is_known(self):
        """Toute colonne d'identifiant désigne un tome (rejoin.REFERENCES) ou autre chose, dit ici : une nouvelle se classe."""
        other = {"series_id", "edition_id", "box_id", "publisher_id", "parent_edition_id", "type_id", "author_id", "job_id", "list_id", "anilist_id",
                 "scope_id", "request_id", "kinds_ids", "uid", "copy_uid"}
        known = {"possessions.volume_id",  # celles de la source : jamais un tome d'ici
                 "ledger.source_id", "external_ids.external_id", "sync_base.key", "sync_conflicts.key"}  # traitées à part par _join et link._move_base
        with db.session() as connection:
            found = {f"{t}.{c['name']}" for (t,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                     for c in connection.execute(f"PRAGMA table_info({t})").fetchall()
                     if (c["name"].endswith(("_id", "_ids", "_uid", "_key", "uid")) or c["name"] in ("ref", "volume", "key") and t.startswith("sync_"))
                     and c["name"] not in other}
        self.assertEqual(found - {f"{t}.{c}" for t, c, _ in rejoin.REFERENCES}, known)

    def test_isbn_comes_first_and_doubt_never_joins(self):
        self.add(number=40, isbn="2-7234-8852-0", owned=True)  # numéro mal saisi, ISBN à 10 chiffres
        self.assertIsNone(self.read(site(tome(isbn="9782723488525"))))
        self.assertEqual((self.numbered(40), self.numbered(4)), ([], ["v-o4"]))
        other = self.add(number=5, isbn="9782000000019", owned=True)
        extra = self.add(number=6, owned=True)
        with db.session() as connection:
            connection.execute("UPDATE volumes SET number=NULL, title='Hors-série' WHERE id=?", (extra,))
        self.assertIsNone(self.read(site(tome(), tome("v-o5", 5), tome("v-hs", None, title="Artbook", isbn=None)), "force"))
        self.assertEqual(self.numbered(5), sorted([other, "v-o5"]))
        self.assertEqual({d["id"]: d["why"] for d in self.doubles()},
                         {other: "même numéro, mais ISBN différents", extra: "tome sans numéro"})
        self.assertIn("doublon possible à vérifier", self.rows("SELECT detail FROM sync_log ORDER BY id DESC LIMIT 1")[0][0])
        self.assertEqual(self.web.post(f"/api/volumes/{other}/doublon", json={"into": "v-o1"}).status_code, 422)
        self.assertEqual(self.web.post(f"/api/volumes/{other}/doublon", json={"into": "v-o5"}).status_code, 200)
        self.assertEqual(self.web.post(f"/api/volumes/{extra}/doublon", json={"into": None}).status_code, 200)
        self.assertEqual((self.numbered(5), self.doubles()), (["v-o5"], []))
        self.assertEqual(self.web.get("/api/isbn/9782000000019").json()["volume"]["id"], "v-o5")  # l'exemplaire se scanne toujours
        self.assertIsNone(self.read(site(tome("v-hs", None, title="Artbook", isbn=None)), "force"))
        self.assertEqual(self.rows(f"SELECT COUNT(*) FROM volumes WHERE id='{extra}'"), [(1,)])

    def reunited(self, *volumes):
        self.assertIsNone(self.read(site(*volumes), "force"))
        return {d["id"]: d["why"] for d in self.doubles()}

    def test_titled_volume_of_the_source_is_never_joined_silently(self):
        titles = {4: "Coffret", 5: "Artbook", 6: "Édition collector", 7: "Prologue", 8: "Tome 9", 9: "Tome 9", 10: "T. 010"}
        mine = {n: self.add(number=n) for n in titles}
        why = self.reunited(*[tome(f"v-t{n}", n, title=t, isbn=None) for n, t in titles.items()])
        self.assertEqual(why, {mine[n]: "même numéro, mais titres différents" for n in (4, 5, 6, 7, 8)})
        self.assertEqual((self.numbered(9), self.numbered(10)), (["v-t9"], ["v-t10"]))
        detail = self.rows("SELECT detail FROM sync_log ORDER BY id DESC LIMIT 1")[0][0]
        self.assertIn("2 tome(s) ajouté(s) à la main réuni(s) avec ceux de la source : Saint Seiya - Les Chevaliers t.", detail)

    def test_two_open_loans_are_asked(self):
        old = self.add(number=4, owned=True)
        with db.session() as connection:
            connection.execute("INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v-o4', ?, 4, '2026')", (EDITION,))
            connection.executemany("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, ?, '2026')", ((old, "A"), ("v-o4", "B")))
        self.assertEqual(self.reunited(tome()), {old: "un prêt en cours est noté sur chacun"})
        reply = self.web.post(f"/api/volumes/{old}/doublon", json={"into": "v-o4"})
        self.assertEqual((reply.status_code, "retour de l'un des deux" in reply.json()["detail"]), (422, True))
        with db.session() as connection:
            connection.execute("UPDATE loans SET returned_at='2026-02-01' WHERE borrower='A'")
        self.assertEqual((self.reunited(tome()), self.numbered()), ({}, ["v-o4"]))
        self.assertEqual(self.rows("SELECT volume_id, borrower FROM loans ORDER BY borrower"), [("v-o4", "A"), ("v-o4", "B")])

    def test_number_is_kept_when_the_source_has_none(self):
        old = self.add(number=4, isbn="9782000000019", owned=True)
        cited = tome("v-x", None, isbn="9782000000019")
        self.assertEqual(self.reunited(cited), {old: "même ISBN, mais la source ne donne pas de numéro"})
        rejoin.decide(old, "v-x")
        self.reunited(cited)
        self.assertEqual(self.numbered(4), ["v-x"])

    def test_full_disk_is_said_and_tried_once(self):
        old = self.add(number=4, owned=True, isbn="9782000000019")
        with db.session() as connection:
            connection.execute("INSERT INTO volumes(id, edition_id, number, isbn, first_seen) VALUES('v-o4', ?, 4, '9782000000026', '2026')", (EDITION,))
        with full_disk(), self.assertLogs("mangatrack.backup", "ERROR"):
            reply = self.web.post(f"/api/volumes/{old}/doublon", json={"into": "v-o4"})
        self.assertEqual(reply.status_code, 507)
        self.assertIn("Libérez de l'espace", reply.json()["detail"])
        self.assertEqual(self.numbered(), sorted([old, "v-o4"]))
        self.add(number=5)
        for broken in (full_disk(), mock.patch.object(rejoin, "_todos", side_effect=RuntimeError("panne"))):
            with broken, mock.patch.object(backup, "snapshot", wraps=backup.snapshot) as copies, self.assertLogs("mangatrack.rejoin", "ERROR"):
                self.assertIsNone(self.read(site(tome(isbn="9782000000026"), tome("v-o5", 5)), "force"))
            self.assertEqual((copies.call_count, len(self.numbered(5))), (1, 2))

    def test_purchase_on_both_sides_is_asked_and_kept(self):
        old = self.add(number=4, owned=True, paid_price=7)
        with db.session() as connection, mock.patch.object(rejoin, "run", return_value=[]):
            connection.execute("INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v-o4', ?, 4, '2026')", (EDITION,))
        purchases.buy_volume("v-o4", price=9, purchased_at="2026-02-01")
        self.assertIsNone(self.read(site(tome())))
        self.assertEqual([d["why"] for d in self.doubles()], ["un achat est noté sur chacun"])
        self.assertEqual(self.paid(), 16)
        rejoin.decide(old, "v-o4")
        self.assertEqual(self.numbered(), ["v-o4"])
        self.assertIn("v-o4", catalog_owned())

    def test_a_failure_changes_nothing(self):
        old = self.add(number=4, owned=True, paid_price=7)
        with mock.patch.object(rejoin, "_todos", side_effect=RuntimeError("panne")), self.assertLogs("mangatrack.rejoin", "ERROR"):
            self.assertIsNone(self.read(site(tome())))
        self.assertEqual((self.numbered(), self.paid()), (sorted([old, "v-o4"]), 7))
        self.assertIsNone(self.read(site(tome())))
        self.assertEqual((self.numbered(), self.paid()), (["v-o4"], 7))


def full_disk():
    """Copie interrompue par un disque plein : fichier tronqué."""
    def copy(_connection, target):
        assert not str(target).endswith(".db"), "arrêt brutal ici : une copie tronquée passerait pour bonne"
        with open(target, "wb") as file:
            file.write(b"SQLite format 3")
        raise sqlite3.OperationalError("database or disk is full")
    return mock.patch.object(backup.dbcopy, "copy", copy)


def catalog_owned():
    with db.session() as connection:
        return set(catalog.Catalog(connection).possessions)


class PastTests(RejoinCase):
    def imported(self):
        """Contournement d'avant : le tome vient d'un fichier CSV."""
        token = transfer.open_file("Série;Tome;Possédé;Prix payé\nSaint Seiya - Les Chevaliers;4;oui;7,20\n".encode(), "a.csv")["token"]
        transfer.preview(token)
        transfer.confirm(token)
        return self.rows("SELECT MAX(id) FROM imports")[0][0]

    def test_volume_from_a_file_is_joined_then_the_import_undone(self):
        for used in (False, True):
            with self.subTest(used=used):
                before = self.paid() or 0
                import_id = self.imported()
                self.assertIsNone(self.read(site(tome()), "force"))
                self.assertEqual(self.numbered(), ["v-o4"])
                self.assertIn("v-o4", catalog_owned())
                if used:
                    with db.session() as connection:
                        connection.execute("UPDATE volume_notes SET note='Dédicacé' WHERE volume_id='v-o4'")
                    with self.assertRaises(transfer.Conflict):
                        transfer.undo(import_id)
                    self.assertIn("v-o4", catalog_owned())
                else:
                    transfer.undo(import_id)
                    self.assertNotIn("v-o4", catalog_owned())
                    self.assertEqual((self.numbered(), self.paid() or 0), (["v-o4"], before))
                    with db.session() as connection:
                        connection.execute("DELETE FROM volumes WHERE id='v-o4'")
                        connection.execute("DELETE FROM external_ids")

    def test_older_backup_is_joined_again(self):
        old = self.add(number=4, owned=True, paid_price=7)
        saved = backup.personal_json()
        self.assertIsNone(self.read(site(tome())))
        backup.restore_personal(saved)
        self.assertEqual((self.numbered(), self.paid()), (["v-o4"], 7))
        self.assertIn("v-o4", catalog_owned())
        with db.session() as connection:
            self.assertEqual(traces(connection, old), [])
        with db.session() as connection:  # quelque chose désigne encore l'ancien tome
            connection.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026')", (old,))
        self.assertIsNone(self.read(site(tome())))
        self.assertEqual(self.rows("SELECT volume_id FROM loans"), [("v-o4",)])


class CopyTests(RejoinCase):
    def test_a_failed_copy_never_evicts_a_good_one(self):
        folder = config.DATA_DIR / "backups"
        def later():
            self.now += timedelta(seconds=1)
        for _ in range(2):
            later()
            backup.snapshot("essai", keep=2)
        good = {f.name for f in folder.iterdir()}
        with full_disk(), self.assertLogs("mangatrack.backup", "ERROR"):
            for _ in range(3):
                later()
                with self.assertRaises(backup.CopyFailed):
                    backup.snapshot("essai", keep=2)
        self.assertEqual({f.name for f in folder.iterdir()}, good)
        later()
        backup.snapshot("essai", keep=2)
        self.assertEqual(len(list(folder.glob("essai-*"))), 2)

    def test_callers_stop_before_writing(self):
        saved = backup.personal_json()
        self.add(number=4)
        with full_disk(), self.assertLogs("mangatrack.backup", "ERROR"):
            self.assertEqual(self.web.post("/api/backup/restore", json=saved).status_code, 507)
            token = transfer.open_file("Série;Tome;Possédé\nSaint Seiya - Les Chevaliers;5;oui\n".encode(), "a.csv")["token"]
            transfer.preview(token)
            with self.assertRaises(backup.CopyFailed):
                transfer.confirm(token)
        self.assertEqual((len(self.numbered(4)), self.numbered(5)), (1, []))


class PhoneTests(LinkBase):
    CITED = "INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v4', 'e1', 4, '2026')"

    def start(self):
        for query in ("INSERT INTO series(id, title) VALUES('s1', 'Du site')", "INSERT INTO editions(id, series_id) VALUES('e1', 's1')",
                      "INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v1', 'e1', 1, '2026')"):
            self.server.sql(query)
        self.pair()
        self.sync()

    def add(self, world):
        with world:
            old = library.add_volume("e1", number=4, owned=True, paid_price=7)["volume_id"]
            purchases.add_copy(old, paid_price=3)
            with db.session() as connection:
                connection.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026')", (old,))
        return old

    def check(self, old, location):
        self.sync()
        self.sync()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT id FROM volumes WHERE number=4"), [("v4",)])
            self.assertEqual(world.sql("SELECT volume_id, paid_price, location FROM volume_notes"), [("v4", 7, location)])
            self.assertEqual(world.sql("SELECT volume_id FROM loans"), [("v4",)])
            self.assertEqual(world.sql("SELECT ROUND(SUM(amount), 2) FROM ledger"), [(10,)])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
            with world, db.session() as connection:
                self.assertEqual(traces(connection, old), [])
        self.assert_same()

    def test_only_the_server_has_joined(self):
        """Chaque appareil peut réunir le premier pendant que l'autre modifie encore l'ancien tome."""
        self.one_side(self.server, self.phone)

    def test_only_the_phone_has_joined(self):
        self.one_side(self.phone, self.server)

    def one_side(self, first, second):
        self.start()
        old = self.add(second)
        self.sync()
        first.sql(self.CITED)
        with first:
            self.assertEqual(rejoin.run(), ["v4"])
        second.sql("UPDATE volume_notes SET location='Salon' WHERE volume_id=?", old)
        self.check(old, "Salon")

    def test_full_phone_says_what_to_do(self):
        self.start()
        old = self.add(self.server)
        self.sync()
        self.server.sql(self.CITED)
        with self.server:
            rejoin.run()
        with mock.patch.object(link.backup, "snapshot", side_effect=backup.CopyFailed("pleine")):
            self.sync(ok=False)
        self.assertIn("Libérez de l'espace", link.state["error"])
        self.assertEqual(self.phone.sql("SELECT id FROM volumes WHERE number=4"), [(old,)])
        self.check(old, None)

    def test_full_phone_does_not_waste_the_code(self):
        with mock.patch.object(link.backup, "snapshot", side_effect=backup.CopyFailed("pleine")), self.assertRaises(backup.CopyFailed):
            self.pair()
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM devices"), [(0,)])

    def test_added_offline_while_the_server_already_knows_it(self):
        self.start()
        self.server.sql(self.CITED)
        self.check(self.add(self.phone), None)

    def test_older_server_backup_joins_again(self):
        self.start()
        old = self.add(self.server)
        self.sync()
        with self.server:
            saved = backup.personal_json()
        self.server.sql(self.CITED)
        with self.server:
            rejoin.run()
        self.sync()
        with self.server, mock.patch.object(rejoin, "run", return_value=[]):
            backup.restore_personal(saved)
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM volumes WHERE number=4"), [(2,)])
        self.check(old, None)


if __name__ == "__main__":
    unittest.main()
