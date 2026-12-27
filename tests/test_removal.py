"""Suppression d'un tome ajouté à la main : ce qui la refuse, ce qui part avec lui, annulation, import, source, téléphone."""
import unittest

from app import catalog, covers, db, library, link, purchases, reading, rejoin, removal, transfer
from tests.test_link import PNG, LinkBase
from tests.test_rejoin import RejoinCase, site, tome, traces


def remove(volume_id):
    return removal.remove(volume_id, removal.preview(volume_id)["check"])["undo"]


def dump():
    """Toute la base, pour comparer avant et après."""
    with db.session() as connection:
        return {t: sorted(map(repr, map(tuple, connection.execute(f"SELECT * FROM {t}")))) for (t,) in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall() if t not in ("meta", "outbox", "reading")}


class RemovalTests(RejoinCase):
    def full(self):
        """Tome 44 saisi pour 4, avec de tout sauf ce qui bloque."""
        volume_id = self.add(number=44, owned=True, paid_price=7.2)
        purchases.add_copy(volume_id, paid_price=3)
        reading.set_read(volume_id, True, "2026-06-01")
        covers.store(volume_id, PNG, "image/png")
        with db.session() as connection:
            connection.execute("UPDATE volume_notes SET note='Dédicacé' WHERE volume_id=?", (volume_id,))
            connection.execute("INSERT INTO loans(volume_id, borrower, lent_at, returned_at) VALUES(?, 'Ami', '2026-07-02', '2026-07-09')", (volume_id,))
            connection.execute("INSERT INTO lists(kind, name, created_at) VALUES('collection', 'À relire', '2026')")
            connection.execute("INSERT INTO list_items(list_id, ref_kind, ref_id) SELECT id, 'volume', ? FROM lists", (volume_id,))
            connection.execute("INSERT INTO todos(kind, ref_id, label, status, created_at, updated_at) VALUES('volume', ?, 'Second', 'commande', '2026', '2026')", (volume_id,))
            connection.execute("INSERT INTO prices(volume_id, shop, condition, price, fetched_at) VALUES(?, 'fnac', 'neuf', 7.3, '2026-07-01')", (volume_id,))
        return volume_id

    def test_everything_is_listed_then_removed_then_restored(self):
        clean = dump()
        volume_id = self.full()
        before = dump()
        shown = self.web.get(f"/api/volumes/{volume_id}/suppression").json()
        self.assertIsNone(shown["refused"])
        text = " ; ".join(shown["lost"])
        for word in ("possession", "1 exemplaire en plus", "2 lignes de dépenses (10,20 €)", "commande en cours", "lecture", "fiche d'exemplaire",
                     "1 prêt passé", "« À relire »", "couverture"):
            self.assertIn(word, text)
        reply = self.web.delete(f"/api/volumes/{volume_id}?check={shown['check']}")
        self.assertEqual(reply.status_code, 200, reply.text)
        with db.session() as connection:
            self.assertEqual(traces(connection, volume_id), [])
            self.assertEqual(covers.referenced(connection), set())
        after = dump()
        self.assertEqual({t for t in clean if clean[t] != after[t]}, {"lists"})  # total de l'édition compris
        self.assertIsNone(self.paid())
        self.assertEqual(list(covers.directory().glob("*.png")), [])
        self.assertEqual(self.web.post(f"/api/volumes/suppression/{reply.json()['undo']}/annuler").status_code, 200)
        self.assertEqual(dump(), before)
        self.assertEqual((self.paid(), len(list(covers.directory().glob("*.png")))), (10.2, 1))
        self.assertEqual(self.web.post(f"/api/volumes/suppression/{reply.json()['undo']}/annuler").status_code, 404)

    def test_refusals_are_explained_and_change_nothing(self):
        lent, sold, changed = (self.add(number=n, owned=True) for n in (4, 5, 6))
        with db.session() as connection:
            connection.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026')", (lent,))
        purchases.add_copy(sold)
        with db.session() as connection:
            uid = connection.execute("SELECT uid FROM copies").fetchone()[0]
            connection.execute("UPDATE copies SET status='a_vendre'")
        self.web.post("/api/ventes", json={"items": [{"copy": uid, "price": 6}], "sold_at": "2026-07-01", "request_id": "r" * 16})
        old = removal.preview(changed)["check"]
        reading.set_read(changed)
        before = dump()
        for volume_id, word in (("v-o1", "source"), (lent, "prêté à Ami"), (sold, "vendu")):
            shown = removal.preview(volume_id)
            self.assertIn(word, shown["refused"])
            reply = self.web.delete(f"/api/volumes/{volume_id}?check={shown['check']}")
            self.assertEqual(reply.status_code, 422)
            self.assertIn(word, reply.json()["detail"])
        self.assertIn("changé", self.web.delete(f"/api/volumes/{changed}?check={old}").json()["detail"])
        self.assertEqual(self.web.get("/api/volumes/inconnu/suppression").status_code, 404)
        self.assertEqual(dump(), before)

    def test_volume_of_a_local_series(self):
        made = library.create_series("À moi", released=3, total=5, owned="1-5")
        five = self.rows(f"SELECT id FROM volumes WHERE edition_id='{made['edition_id']}' AND number=5")[0][0]
        remove(five)
        self.assertEqual(self.rows(f"SELECT volumes_count FROM editions WHERE id='{made['edition_id']}'"), [(4,)])

    def test_import_is_undone_after_its_volume_was_removed(self):
        before = dump()
        token = transfer.open_file("Série;Tome;Possédé;Prix payé\nSaint Seiya - Les Chevaliers;4;oui;7,20\nSaint Seiya - Les Chevaliers;5;oui;7,20\n".encode(), "a.csv")["token"]
        transfer.preview(token)
        import_id = transfer.confirm(token)["import_id"]
        remove(self.numbered(5)[0])
        transfer.undo(import_id)
        after = dump()
        self.assertEqual({t for t in before if before[t] != after[t]}, {"imports"})

    def test_source_cites_the_volume_after_or_during(self):
        first = self.add(number=4, owned=True, paid_price=7)
        undo = remove(first)
        self.assertIsNone(self.read(site(tome())))
        self.assertEqual(self.numbered(), ["v-o4"])
        with db.session() as connection:
            self.assertNotIn("v-o4", catalog.Catalog(connection).possessions)
        removal.undo(undo)  # regret : le tome remis rejoint celui de la source
        self.assertEqual((self.numbered(), self.paid()), (["v-o4"], 7))
        self.assertIn("source", removal.preview("v-o4")["refused"])

    def test_undo_never_duplicates(self):
        undo = remove(self.add(number=4))
        self.add(number=4)
        with self.assertRaisesRegex(ValueError, "déjà"):
            removal.undo(undo)
        self.assertEqual(len(self.numbered()), 1)


class PhoneRemovalTests(LinkBase):
    def start(self):
        for query in ("INSERT INTO series(id, title) VALUES('s1', 'Du site')", "INSERT INTO editions(id, series_id) VALUES('e1', 's1')",
                      "INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v1', 'e1', 1, '2026')"):
            self.server.sql(query)
        with self.server:
            volume_id = library.add_volume("e1", number=4, owned=True, paid_price=7)["volume_id"]
            purchases.add_copy(volume_id, paid_price=3)
        self.pair()
        self.sync()
        return volume_id

    def remove(self, world, volume_id):
        with world:
            return remove(volume_id)

    def gone(self, volume_id):
        for world in (self.server, self.phone):
            with world, db.session() as connection:
                self.assertEqual(traces(connection, volume_id), [])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger"), [(0,)])
        self.assert_same()

    def kept(self, volume_id, loans):
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT id FROM volumes WHERE number=4"), [(volume_id,)])
            self.assertEqual(world.sql("SELECT ROUND(SUM(amount), 2) FROM ledger"), [(10,)])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM copies"), [(1,)])
            self.assertEqual(world.sql("SELECT volume_id FROM loans"), [(volume_id,)] * loans)
        self.assert_same()

    def test_removed_on_one_side_leaves_the_other(self):
        for name in ("server", "phone"):
            with self.subTest(name):
                world, other = (self.server, self.phone) if name == "server" else (self.phone, self.server)
                volume_id = self.start() if name == "server" else self.again()
                # Un relevé de prix automatique n'est pas une modification.
                other.sql("INSERT INTO prices(volume_id, shop, condition, price, fetched_at) VALUES(?, 'fnac', 'neuf', 7, '2026-07-01')", volume_id)
                undo = self.remove(world, volume_id)
                self.sync()
                self.gone(volume_id)
                with world:
                    removal.undo(undo)
                self.sync()
                self.kept(volume_id, 0)
                self.remove(world, volume_id)
                self.sync()
                self.gone(volume_id)

    def again(self):
        with self.server:
            volume_id = library.add_volume("e1", number=4, owned=True, paid_price=7)["volume_id"]
            purchases.add_copy(volume_id, paid_price=3)
        self.sync()
        return volume_id

    def test_changed_meanwhile_is_asked_as_a_whole(self):
        volume_id = self.start()
        for deleted in ("telephone", "serveur"):
            for choice in ("telephone", "serveur"):
                with self.subTest(deleted=deleted, choice=choice):
                    here, there = (self.phone, self.server) if deleted == "telephone" else (self.server, self.phone)
                    self.remove(here, volume_id)
                    there.sql("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026')", volume_id)
                    self.sync()
                    self.sync()
                    self.assertEqual((here.sql("SELECT COUNT(*) FROM volumes WHERE number=4"), here.sql("SELECT COUNT(*) FROM loans")), ([(0,)], [(0,)]))
                    self.assertEqual(there.sql("SELECT ROUND(SUM(amount), 2) FROM ledger"), [(10,)])
                    with self.phone:
                        (found,) = link.conflicts()
                        self.assertEqual((found["label"], found["deleted"]), ("Tome · Du site — tome 4", deleted))
                        self.assertIn("supprimés" if choice == deleted else "gardés", found["effects"][choice])
                        link.resolve(choice)
                    self.sync()
                    if choice == deleted:
                        self.gone(volume_id)
                        volume_id = self.again()
                    else:
                        self.kept(volume_id, 1)
                        there.sql("DELETE FROM loans")
                        self.sync()

    def test_joined_on_the_server_and_removed_on_the_phone(self):
        self.joined_and_removed(self.server, self.phone)

    def test_joined_on_the_phone_and_removed_on_the_server(self):
        self.joined_and_removed(self.phone, self.server)

    def joined_and_removed(self, joined, removed):
        """Le tome de la source reste, sans rien de ce qui était attaché au tome supprimé."""
        volume_id = self.start()
        joined.sql("INSERT INTO volumes(id, edition_id, number, first_seen) VALUES('v4', 'e1', 4, '2026')")
        with joined:
            rejoin.run()
        self.remove(removed, volume_id)
        self.sync()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT id FROM volumes WHERE number=4"), [("v4",)])
            for table in ("ledger", "copies", "volume_notes", "local_possessions"):
                self.assertEqual(world.sql(f"SELECT COUNT(*) FROM {table}"), [(0,)], table)
            self.assertEqual(world.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()


if __name__ == "__main__":
    unittest.main()
