"""Import et export : aller-retour, simulation, réimport sans effet, cas ambigus, annulation, isolation."""
import csv
import io
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault("SCHEDULER_ENABLED", "false")

from app import catalog, config, db, ledger, library, migrations, purchases, sales, transfer, transfer_csv as fmt  # noqa: E402

OTHER = "a" * 16
TABLES = ("local_possessions", "volume_notes", "copies", "reads", "loans", "todos", "local_box_possessions")


def table(text, name="autre.csv"):
    return transfer.open_file(text.encode("utf-8"), name)


class TransferCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = config.DATA_DIR, config.DB_PATH
        config.DATA_DIR = Path(self.tmp.name)
        config.DB_PATH = config.DATA_DIR / "t.db"
        db.reset_for_tests()
        transfer._pending.clear()

    def tearDown(self):
        db.reset_for_tests()
        config.DATA_DIR, config.DB_PATH = self.saved
        self.tmp.cleanup()

    def rows(self, sql, *args):
        with db.session() as c:
            return [tuple(r) for r in c.execute(sql, args)]

    def state(self):
        """Tout le contenu personnel, hors numéros de ligne et heures d'écriture."""
        with db.session() as c:
            cat = catalog.Catalog(c)
            lines = {(r["kind"], r["amount"], r["booked_on"], r["source"], r["volume_id"], r["box_id"], r["shop"]) for r in c.execute("SELECT * FROM ledger")}
            hidden = lambda t: ("id", "updated_at") + (("created_at",) if t == "reads" else ())  # noqa: E731
            personal = {t: sorted(str({k: v for k, v in dict(r).items() if k not in hidden(t)}) for r in c.execute(f"SELECT * FROM {t}"))
                        for t in TABLES}
            return {"paid": cat.paid_total, "ledger": lines, "volumes": {v["id"]: (v["number"], v["title"], v["isbn"]) for v in cat.volumes.values()},
                    "follows": cat.follows, **personal}

    def seed(self):
        """Collection fictive couvrant les cas difficiles."""
        library.create_series("Les Éclats d'Hiver", "Éditions Fictives", released=3, owned="1-2", isbns={1: "9782000000013", 2: "9782000000020"})
        with db.session() as c:
            sid = c.execute("SELECT id FROM series").fetchone()[0]
        library.add_edition(sid, "Collector", "Éditions Fictives", released=2, owned="1")
        library.create_series("Vieux Roman", "Ancien Éditeur", released=1, owned="1", authors="Aïko Fictive")  # sans ISBN
        with db.session() as c:
            simple = c.execute("SELECT id FROM editions WHERE title IS NULL AND series_id=?", (sid,)).fetchone()[0]
            v = {r["number"]: r["id"] for r in c.execute("SELECT id, number FROM volumes WHERE edition_id=?", (simple,))}
            for vid, number, title in (("local-zero", 0, "Prologue"), ("local-hs", None, "Hors-série « Été »")):
                c.execute("INSERT INTO volumes(id, edition_id, number, title, release_date) VALUES(?,?,?,?,'2020-02-03')", (vid, simple, number, title))
                c.execute("INSERT INTO local_possessions VALUES(?,1,'2021-01-01')", (vid,))
            c.execute("INSERT INTO volume_notes(volume_id, paid_price, purchase_date, shop, note, updated_at) VALUES(?,7.5,'2024-03-02','Librairie','=SOMME(1;2)','x')", (v[1],))
            c.execute("INSERT INTO volume_notes(volume_id, paid_price, note, location, updated_at) VALUES(?,6.9,?,'''Étagère','2023-05-06')",
                      (v[2], 'Il a dit "bravo" ;\nsur deux lignes'))
            for vid in (v[1], v[2]):
                ledger.sync_volume_note(c, vid)
            c.execute("INSERT INTO copies(volume_id, paid_price, status, sold_price, sold_at, created_at) VALUES(?,5,'vendu',9.5,'2025-01-02','2022-01-01')", (v[1],))
            c.execute("INSERT INTO copies(volume_id, paid_price, status, note, created_at) VALUES(?,4,'a_vendre','abîmé','2022-02-01')", (v[1],))
            c.execute("UPDATE copies SET asking_price=8, channel='Bourse' WHERE status='a_vendre'")
            migrations.adopt_sales(c)
            c.execute("UPDATE sales SET fees=1.5, channel='Bourse'")
            back = c.execute("SELECT uid FROM copies WHERE status='a_vendre'").fetchone()[0]
            sold = sales.sell(c, "demande", [{"copy": back, "price": 6, "sold_at": "2025-03-03"}])
            sales.cancel(c, sold["sales"][0]["uid"])
            for row in c.execute("SELECT id FROM copies").fetchall():
                ledger.sync_copy(c, row[0])
            c.execute("INSERT INTO reads VALUES(?,'2024-04-01','2024-04-01')", (v[1],))
            c.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?,'Camille F.','2025-05-01')", (v[2],))
            c.execute("INSERT INTO todos(kind, ref_id, label, status, price, shipping, refund, purchased_at, created_at, updated_at) "
                      "VALUES('volume',?,'Éclats t.3','achete',8.2,3,1,'2025-06-01','2025-05-20','2025-06-01')", (v[3],))
            c.execute("INSERT INTO todos(kind, label, status, price, created_at, updated_at) VALUES('libre','Serre-livres','commande',12,'2025-05-20','x')")
            for row in c.execute("SELECT id FROM todos").fetchall():
                ledger.sync_todo(c, row[0])
            c.execute("INSERT INTO boxes(id, edition_id, title, numbers, isbn, price) VALUES('local-box',?,'Coffret début','[1, 2, 3]','9782000000099',24.9)", (simple,))
            c.execute("INSERT INTO local_box_possessions VALUES('local-box',1,'2024-01-01',20,'2024-01-01','Librairie')")
            ledger.sync_box(c, "local-box")
            ledger.add_manual(c, "port", 4.5, "2025-02-02", "Port groupé")
            ledger.add_manual(c, "remboursement", 2, "2025-02-03", "Geste commercial")
        return v

    def load(self, content, name="f.csv", **kwargs):
        opened = transfer.open_file(content, name)
        shown = transfer.preview(opened["token"], **kwargs)
        return shown, transfer.confirm(opened["token"])


class RoundTripTests(TransferCase):
    def test_empty_base_then_again(self):
        self.seed()
        content, expected = transfer.export(), self.state()
        sold = self.rows("SELECT uid, copy_uid, price, fees, channel, sold_at, cancelled_at IS NULL FROM sales ORDER BY uid")
        self.assertEqual(len(sold), 2)
        with db.use(OTHER):
            shown, done = self.load(content)
            self.assertEqual((shown["errors"], shown["conflicts"], shown["unmatched"], shown["groups"]), ([], [], [], []))
            self.assertEqual({k: v for k, v in shown.items()}, {k: done[k] for k in shown})
            self.assertEqual(self.state()["paid"], expected["paid"])
            got = self.state()
            self.assertEqual(self.rows("SELECT uid, copy_uid, price, fees, channel, sold_at, cancelled_at IS NULL FROM sales ORDER BY uid"), sold)
            self.assertEqual({x for x in got["ledger"] if x[3] == "copie"}, {x for x in expected["ledger"] if x[3] == "copie"})
            for key in ("volumes", "follows", "copies", "reads", "loans", "todos", "volume_notes"):
                self.assertEqual(got[key], expected[key], key)
            self.assertEqual(transfer.export(), content)
            shown, again = self.load(content)
            self.assertIsNone(again["import_id"])
            self.assertEqual(self.state(), got)
        # Réimport dans la collection d'origine : rien non plus.
        self.assertEqual(self.load(content)[1]["changes"], 0)
        self.assertEqual(self.state(), expected)

    def test_amounts_are_counted_once(self):
        self.seed()
        text, _ = fmt.decode(transfer.export())
        rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        amount = lambda name: sum(fmt.money(r[name], signed=True) or 0 for r in rows)  # noqa: E731
        spent = sum(fmt.money(r["Montant"], signed=True) for r in rows if r["Montant"] and r["Nature"] != "revente")
        self.assertAlmostEqual(amount("Prix payé") + amount("Frais de port") - amount("Remboursement") + spent, self.state()["paid"], places=2)

    def test_merge_into_an_existing_base(self):
        self.seed()
        content = transfer.export()
        with db.use(OTHER):
            library.create_series("Les éclats d’hiver", "éditions fictives", released=1, owned="1", isbns={1: "978-2-00-000001-3"})
            shown, _ = self.load(content)
            self.assertEqual(shown["groups"], [])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM series WHERE title LIKE 'Les%'"), [(1,)])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM volumes v JOIN editions e ON e.id=v.edition_id JOIN series s ON s.id=e.series_id "
                                       "WHERE v.number=1 AND e.title IS NULL AND s.title LIKE 'Les%'"), [(1,)])
            self.assertEqual(self.load(content)[1]["changes"], 0)

    def test_formulas_are_neutralised_and_restored(self):
        for text in ("=1+1", "+33", "-5", "@x", "'déjà", "'=x", "\tx", "normal", "'"):
            self.assertEqual(fmt.unprotect(fmt.protect(text)), text)
            self.assertFalse(fmt.protect(text).startswith(("=", "+", "-", "@", "\t")))

    def test_selection_exports_one_series(self):
        self.seed()
        sid = self.rows("SELECT id FROM series WHERE title='Vieux Roman'")[0][0]
        text, _ = fmt.decode(transfer.export(series=[sid]))
        rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        self.assertEqual({r["Série"] for r in rows if r[fmt.MARK] != fmt.END}, {"Vieux Roman"})


class DocumentationTests(TransferCase):
    DOCS = Path(__file__).resolve().parent.parent / "docs"

    def test_every_column_is_documented(self):
        text = (self.DOCS / "FORMAT-CSV.md").read_text(encoding="utf-8")
        for _, label in fmt.COLUMNS:
            self.assertIn(label, text)
        for level in fmt.LEVELS:
            self.assertIn(f"`{level}`", text)

    def test_example_is_importable(self):
        content = (self.DOCS / "exemples" / "mangatrack-v1.csv").read_bytes()
        self.assertEqual({row["level"] for row in fmt.parse(*fmt.read(content)[:2])[0]}, set(fmt.LEVELS))
        shown, _ = self.load(content)
        self.assertEqual((shown["incomplete"], shown["errors"], shown["conflicts"], shown["unmatched"]), (False, [], [], []))
        self.assertEqual(self.load(content)[1]["changes"], 0)
        self.assertEqual(self.state()["paid"], 23.9)  # 7,50 + 5 + 6,90 + 4,50 : ni la commande ni la vente


class SafetyTests(TransferCase):
    def test_preview_writes_nothing(self):
        self.seed()
        content = transfer.export()
        with db.use(OTHER):
            before = self.state()
            opened = transfer.open_file(content, "f.csv")
            self.assertGreater(transfer.preview(opened["token"])["changes"], 0)
            self.assertEqual(self.state(), before)
            self.assertEqual(self.rows("SELECT COUNT(*) FROM series"), [(0,)])

    def test_changing_collection_blocks_confirmation(self):
        self.seed()
        content = transfer.export()
        opened = transfer.open_file(content, "f.csv")
        transfer.preview(opened["token"])
        with db.use(OTHER):
            with self.assertRaises(transfer.Conflict):
                transfer.confirm(opened["token"])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM series"), [(0,)])

    def test_changed_base_asks_for_a_new_preview(self):
        opened = table("Série;Tome\nAlpha;1\n")
        transfer.preview(opened["token"])
        library.create_series("Alpha", released=1, owned="1")
        with self.assertRaises(transfer.Conflict) as caught:
            transfer.confirm(opened["token"])
        self.assertEqual(caught.exception.preview["changes"], 0)

    def test_truncated_file(self):
        self.seed()
        lines = transfer.export().split(b"\r\n")
        cut = b"\r\n".join(lines[:4]) + b"\r\n"
        with db.use(OTHER):
            opened = transfer.open_file(cut, "f.csv")
            self.assertFalse(opened["complete"])
            transfer.preview(opened["token"])
            with self.assertRaises(transfer.Conflict):
                transfer.confirm(opened["token"])
            self.assertIsNotNone(transfer.confirm(opened["token"], accept_incomplete=True)["import_id"])
        with self.assertRaisesRegex(ValueError, "tronqué"):
            transfer.open_file((";".join(label for _, label in fmt.COLUMNS) + '\r\ntome;"ouvert').encode(), "f.csv")
        with self.assertRaisesRegex(ValueError, "Excel"):
            transfer.open_file(b"PK\x03\x04abime", "f.xlsx")
        with self.assertRaises(ValueError):
            transfer.open_file(b"  \n", "f.csv")

    def test_too_many_rows_and_future_format(self):
        with unittest.mock.patch.object(fmt, "MAX_ROWS", 3), self.assertRaisesRegex(ValueError, "trop long"):
            table("Série;Tome\n" + "A;1\n" * 5)
        with self.assertRaisesRegex(ValueError, "mettez MangaTrack à jour"):
            table("Ligne MangaTrack v9;Série\ntome;A\n")

    def test_undo_restores_exactly(self):
        self.seed()
        content = transfer.export()
        with db.use(OTHER):
            library.create_series("Gardée", released=2, owned="1")
            before = self.state()
            done = self.load(content)[1]
            self.assertNotEqual(self.state(), before)
            transfer.undo(done["import_id"])
            self.assertEqual(self.state(), before)
            with self.assertRaises(LookupError):
                transfer.undo(done["import_id"])

    def test_undo_refused_once_data_was_used(self):
        opened = table("Série;Tome\nAlpha;1\nAlpha;2\n")
        transfer.preview(opened["token"])
        done = transfer.confirm(opened["token"])
        with db.session() as c:
            vid = c.execute("SELECT id FROM volumes WHERE number=2").fetchone()[0]
            c.execute("INSERT INTO reads VALUES(?,'2025-01-01','x')", (vid,))
        with self.assertRaises(transfer.Conflict):
            transfer.undo(done["import_id"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM local_possessions"), [(2,)])
        self.assertTrue(list((config.DATA_DIR / "backups").glob("pre-import-*.db")))

    def lines(self, *rows):
        """Fichier MangaTrack d'une série déjà là : lignes sur son tome 1."""
        common = {"series": "Prêts", "edition": "Édition simple", "number": "1", "volume_id": self.volume}
        rows = [{**common, **row} for row in rows] + [{"level": "fin", "id": str(len(rows))}]
        return fmt._write([label for _, label in fmt.COLUMNS], ([row.get(key, "") for key, _ in fmt.COLUMNS] for row in rows))

    def existing(self):
        library.create_series("Prêts", released=2, owned="1")
        self.volume = self.rows("SELECT id FROM volumes WHERE number=1")[0][0]

    def copy(self, status="possede"):
        made = purchases.add_copy(self.volume, status=status)
        return self.rows("SELECT uid FROM copies WHERE id=?", made["copy_id"])[0][0]

    def test_loan_of_a_sold_or_unknown_copy_is_refused(self):
        self.existing()
        sold, listed, kept = self.copy("vendu"), self.copy("a_vendre"), self.copy()
        loan = {"level": "pret", "lent": "2026-01-02"}
        content = self.lines({**loan, "id": "p1", "borrower": "A", "copy_id": sold}, {**loan, "id": "p2", "borrower": "B", "copy_id": "inconnu"},
                             {**loan, "id": "p3", "borrower": "C", "copy_id": listed}, {**loan, "id": "p4", "borrower": "D", "copy_id": kept},
                             {**loan, "id": "p5", "borrower": "E", "copy_id": sold, "returned": "2026-02-01"}, {**loan, "id": "p6", "borrower": "F"})
        shown, done = self.load(content)
        for report in (shown, done):
            self.assertEqual([x["line"] for x in report["unmatched"]], [2, 3, 4])
            self.assertIn("vendu", report["unmatched"][0]["text"])
            self.assertIn("inconnu", report["unmatched"][1]["text"])
        self.assertEqual(self.rows("SELECT borrower, copy_uid FROM loans ORDER BY borrower"), [("D", kept), ("E", sold), ("F", None)])

    def test_loan_is_checked_again_at_confirmation(self):
        self.existing()
        uid = self.copy()
        opened = transfer.open_file(self.lines({"level": "pret", "id": "p1", "borrower": "A", "lent": "2026-01-02", "copy_id": uid}), "f.csv")
        self.assertEqual(transfer.preview(opened["token"])["unmatched"], [])
        with db.session() as c:
            sales.sell(c, "demande-1", [{"copy": uid, "price": 5}])
        with self.assertRaises(transfer.Conflict):
            transfer.confirm(opened["token"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM loans"), [(0,)])

    def test_undo_refused_once_the_imported_copy_was_lent(self):
        self.existing()
        done = self.load(self.lines({"level": "exemplaire", "id": "ex-neuf", "status": "possede", "quantity": "1"}))[1]
        with db.session() as c:
            c.execute("INSERT INTO loans(volume_id, borrower, lent_at, copy_uid) VALUES(?,'A','2026-01-02','ex-neuf')", (self.volume,))
        with self.assertRaises(transfer.Conflict):
            transfer.undo(done["import_id"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM copies"), [(1,)])

    def test_undo_refused_once_an_imported_record_is_used_elsewhere(self):
        used = {"publishers": "UPDATE editions SET publisher_id=:id WHERE id='autre'",
                "editions": "INSERT INTO edition_prices VALUES(:id, 7)",
                "series": "INSERT INTO budgets(period, amount, scope, scope_id, created_at) VALUES('mensuel', 5, 'series', :id, 'x')",
                "volumes": "INSERT INTO overrides VALUES('volumes', :id, 'title', '\"Corrigé\"', 'x')"}
        for number, (created, sql) in enumerate(used.items()):
            with self.subTest(created):
                with db.session() as c:
                    c.execute("INSERT OR IGNORE INTO editions(id, series_id, title) VALUES('autre', 'x', '')")
                    known = {r[0] for r in c.execute(f"SELECT id FROM {created}")}
                opened = table(f"Série;Tome;Éditeur\nImport {number};1;Maison {number}\n")
                transfer.preview(opened["token"])
                done = transfer.confirm(opened["token"])
                new = next(r[0] for r in self.rows(f"SELECT id FROM {created}") if r[0] not in known)
                with db.session() as c:
                    c.execute(sql, {"id": new})
                with self.assertRaises(transfer.Conflict):
                    transfer.undo(done["import_id"])

    def test_undo_never_removes_the_last_copy_after_a_sale(self):
        self.existing()
        with db.session() as c:
            c.execute("DELETE FROM local_possessions")
        done = self.load(self.lines({"level": "tome", "id": self.volume, "owned": "oui"}))[1]
        uid = self.copy()
        with db.session() as c:
            sale = sales.sell(c, "demande-1", [{"copy": uid, "price": 5}])["sales"][0]["uid"]
        with self.assertRaisesRegex(transfer.Conflict, "Prêts t.1.*Annulez d'abord la vente"):
            transfer.undo(done["import_id"])
        self.assertEqual(self.rows("SELECT owned FROM local_possessions"), [(1,)])
        with db.session() as c:
            sales.cancel(c, sale)
        transfer.undo(done["import_id"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM local_possessions"), [(0,)])

    def test_undo_of_an_import_that_brought_its_own_sale(self):
        self.existing()
        self.copy("vendu")
        content = transfer.export()
        with db.use(OTHER):
            done = self.load(content)[1]
            self.assertEqual(self.rows("SELECT COUNT(*) FROM sales"), [(1,)])
            transfer.undo(done["import_id"])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM volumes"), [(0,)])

    def test_sale_without_its_copy_survives_a_round_trip(self):
        self.existing()
        uid, other = self.copy(), self.copy()
        with db.session() as c:
            sales.sell(c, "demande-1", [{"copy": uid, "price": 9, "fees": 2, "sold_at": "2026-01-05", "channel": "Bourse"}])
            sales.sell(c, "demande-2", [{"copy": other, "price": None, "fees": 3, "sold_at": "2026-01-06"}])
            for copy in (uid, other):  # supprimés sur un autre appareil
                number = c.execute("SELECT id FROM copies WHERE uid=?", (copy,)).fetchone()[0]
                c.execute("DELETE FROM copies WHERE id=?", (number,))
                ledger.sync_copy(c, number)
                sales.settle(c, copy)

        def state():
            with db.session() as c:
                view = sales.overview(c)
                return (view["summary"], [(s["uid"], s["price"], s["fees"], s["sold_at"], s["channel"], s["check"]) for s in view["sales"]],
                        sales.stock(c, [self.volume]), [tuple(r) for r in c.execute(
                            "SELECT source, source_id, kind, amount, booked_on FROM ledger ORDER BY source_id, kind")])
        expected, content = state(), transfer.export()
        self.assertEqual((expected[0]["to_check"], expected[0]["net"], len(expected[3])), (2, 4, 2))
        with db.use(OTHER):
            shown, done = self.load(content)
            self.assertEqual((shown["errors"], shown["conflicts"], shown["unmatched"]), ([], [], []))
            self.assertEqual(state(), expected)
            self.assertEqual(self.rows("SELECT COUNT(*) FROM copies"), [(0,)])
            self.assertIsNone(self.load(content)[1]["import_id"])  # second import : rien à écrire
            self.assertEqual(state(), expected)
            self.assertEqual(transfer.export(), content)
            # Fichier plus ancien, où l'exemplaire était encore en stock : il ne revient pas, la vente fait foi.
            old = self.load(self.lines({"level": "exemplaire", "id": uid, "status": "possede", "quantity": "1"}))[1]
            self.assertIn("vendu ici", old["conflicts"][0]["text"])
            self.assertEqual((state()[0]["net"], state()[2]), (4, expected[2]))
            transfer.undo(old["import_id"])
            transfer.undo(done["import_id"])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM sales"), [(0,)])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM ledger"), [(0,)])
        self.assertEqual(self.load(content)[1]["changes"], 0)

    def test_sale_whose_copy_was_refused_in_the_same_file_is_not_imported(self):
        self.existing()
        done = self.load(self.lines({"level": "exemplaire", "id": "ex-1", "status": "inconnu"},
                                    {"level": "vente", "id": "v-1", "copy_id": "ex-1", "sold": "5,00"}))[1]
        self.assertIn("vente sans son exemplaire", str(done["unmatched"]))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM sales"), [(0,)])

    def test_removed_volume_is_not_resurrected(self):
        v = self.seed()
        content = transfer.export()
        with db.session() as c:
            c.execute("UPDATE local_possessions SET owned=0 WHERE volume_id=?", (v[2],))
        shown = self.load(content)[0]
        self.assertTrue(any("retiré" in x["text"] for x in shown["conflicts"]))
        self.assertEqual(self.rows("SELECT owned FROM local_possessions WHERE volume_id=?", v[2]), [(0,)])

    def test_different_values_are_conflicts(self):
        v = self.seed()
        content = transfer.export()
        with db.session() as c:
            c.execute("UPDATE volume_notes SET paid_price=99 WHERE volume_id=?", (v[1],))
            ledger.sync_volume_note(c, v[1])
        paid = self.state()["paid"]
        shown = self.load(content)[0]
        self.assertTrue(any("99,00" in x["text"] for x in shown["conflicts"]))
        self.assertEqual(self.state()["paid"], paid)


class OtherTableTests(TransferCase):
    def test_columns_duplicates_and_quantities(self):
        text = "Titre;Tome;EAN;Prix d'achat;Lu;Couleur\nAlpha;1;9782000000013;7,50 €;oui;bleu\nAlpha;1;9782000000013;5;;\nAlpha;3;;;;\n"
        opened = table(text)
        self.assertEqual(opened["mapping"]["Titre"], "series")
        shown = transfer.preview(opened["token"])
        self.assertEqual(shown["ignored_columns"], ["Couleur"])
        self.assertEqual([x["line"] for x in shown["unmatched"]], [3])
        self.assertEqual((shown["counts"]["owned"], shown["counts"]["volumes"]), (2, 3))  # le tome 2 est connu, manquant
        shown = transfer.preview(opened["token"], options={"duplicates": True})
        self.assertEqual(shown["counts"]["copies"], 1)
        transfer.confirm(opened["token"])
        paid = self.state()["paid"]
        self.assertEqual(paid, 12.5)
        again = table(text)
        shown = transfer.preview(again["token"], options={"duplicates": True})
        self.assertEqual(shown["changes"], 0, shown)
        self.assertEqual(self.state()["paid"], paid)

    def test_ambiguous_edition_waits_for_a_choice(self):
        first = library.create_series("Alpha", "Un", released=2, owned="1")
        library.add_edition(first["series_id"], "Collector", "Un", released=2)
        opened = table("Série;Tome\nAlpha;2\n")
        shown = transfer.preview(opened["token"])
        self.assertEqual((shown["groups_count"], shown["changes"]), (1, 0))
        group = shown["groups"][0]
        self.assertEqual(len(group["candidates"]), 2)
        chosen = next(c["id"] for c in group["candidates"] if "Collector" in c["label"])
        self.assertEqual(transfer.preview(opened["token"], choices={group["key"]: chosen})["counts"]["owned"], 1)
        transfer.confirm(opened["token"])
        self.assertEqual(self.rows("SELECT e.title FROM local_possessions p JOIN volumes v ON v.id=p.volume_id JOIN editions e ON e.id=v.edition_id "
                                   "WHERE v.number=2 AND p.owned=1"), [("Collector",)])

    def test_two_isbns_for_the_same_number(self):
        opened = table("Série;Tome;ISBN\nAlpha;1;9782000000013\nAlpha;1;9782000000020\n")
        shown = transfer.preview(opened["token"])
        self.assertEqual(len(shown["conflicts"]), 1)
        self.assertEqual(shown["counts"]["owned"], 1)

    def test_isbn_shared_by_several_volumes_is_not_trusted(self):
        opened = table("Série;Tome;ISBN\nAlpha;1;9782000000013\nAlpha;2;9782000000013\n")
        shown = transfer.preview(opened["token"])
        self.assertEqual(shown["counts"]["owned"], 2)
        self.assertIn("plusieurs tomes", shown["errors"][0]["text"])

    def test_special_numbers_currency_and_bad_cells(self):
        opened = table('Série,Tome,Prix payé,Devise,Date d\'achat\nAlpha,0,5,EUR,31/02/2024\nAlpha,"3,5",5,USD,\nAlpha,HS 1,abc,,\n')
        shown = transfer.preview(opened["token"])
        texts = " ".join(e["text"] for e in shown["errors"])
        for word in ("31/02/2024", "USD", "abc"):
            self.assertIn(word, texts)
        transfer.confirm(opened["token"])
        self.assertEqual(self.state()["paid"], 5)
        self.assertEqual(self.rows("SELECT number, title FROM volumes WHERE number IS NULL ORDER BY title"), [(None, "3,5"), (None, "HS 1")])

    def test_title_without_latin_letters(self):
        self.load("Série;Tome\n進撃の巨人;1\n鬼滅の刃;1\n".encode())
        self.assertEqual(self.rows("SELECT COUNT(*) FROM series"), [(2,)])

    def test_profile_is_reused(self):
        opened = table("Ouvrage;Num;Payé\nAlpha;1;5\n")
        mapping = {"Ouvrage": "series", "Num": "number", "Payé": "paid"}
        with self.assertRaises(ValueError):
            transfer.preview(opened["token"], mapping={"Num": "number"})
        transfer.save_profile("Mon tableur", opened["headers"], mapping, {"duplicates": True})
        again = table("Ouvrage;Num;Payé\nBeta;2;5\n")
        self.assertEqual((again["profile"], again["mapping"], again["options"]["duplicates"]), ("Mon tableur", mapping, True))
        transfer.delete_profile("Mon tableur")
        self.assertIsNone(table("Ouvrage;Num;Payé\nBeta;2;5\n")["profile"])

    def test_former_export_is_recognised(self):
        self.seed()
        content = library.rows_to_csv(library.export_rows()).encode("utf-8")
        with db.use(OTHER):
            opened = transfer.open_file(content, "ancien.csv")
            shown = transfer.preview(opened["token"])
            self.assertEqual(shown["counts"]["owned"], 5)  # le hors-série : l'ancien export n'écrivait pas son titre
            self.assertEqual((shown["groups"], shown["unmatched_count"]), ([], 1))

    def test_excel_cells(self):
        from openpyxl import Workbook
        book = Workbook()
        book.active.append(["Série", "Tome", "ISBN", "Prix payé"])
        book.active.append(["Alpha", 1, 9782000000013, 7.5])
        buffer = io.BytesIO()
        book.save(buffer)
        shown, _ = self.load(buffer.getvalue(), "a.xlsx")
        self.assertEqual(shown["errors"], [])
        self.assertEqual(self.rows("SELECT number, isbn FROM volumes"), [(1, "9782000000013")])

    def test_blank_spreadsheet_columns_are_hidden(self):
        from openpyxl import Workbook
        book = Workbook()
        book.active.append(["Série", None, "Tome", None, "ISBN", None, None])
        book.active.append(["Alpha", None, 1, "à garder", "9782000000013", " ", None])
        book.active.append(["Alpha", None, 2, None, None, None, None, "hors tableau"])
        buffer = io.BytesIO()
        book.save(buffer)
        opened = transfer.open_file(buffer.getvalue(), "a.xlsx")
        self.assertEqual(opened["headers"], ["Série", "Tome", "Colonne 4", "ISBN", "Colonne 8"])
        self.assertEqual(opened["sample"][0], ["Alpha", "1", "à garder", "9782000000013", ""])
        self.assertEqual(transfer.preview(opened["token"])["ignored_columns"], ["Colonne 4", "Colonne 8"])
        transfer.confirm(opened["token"])
        self.assertEqual(self.rows("SELECT number, isbn FROM volumes ORDER BY number"), [(1, "9782000000013"), (2, None)])

    def test_isbn_list_export(self):
        self.seed()
        text, _ = fmt.decode(transfer.export("isbn"))
        rows = list(csv.reader(io.StringIO(text), delimiter=";"))
        self.assertEqual([r[0] for r in rows], ["EAN", "9782000000013", "9782000000020"])


    def test_same_result_as_the_former_import(self):
        """L'écran unique remplace l'ancienne carte d'import : mêmes en-têtes reconnus, même état final."""
        renamed = {"purchase_date": "bought", "added_at": "added"}
        for field, aliases in library.HEADERS.items():
            for alias in aliases:
                self.assertEqual(transfer.suggest([alias, "Code"])[alias], renamed.get(field, field), alias)
        text = ("Série;Tome;Possédé;Éditeur;Édition;Lu;Date de lecture;Prix payé;Date d'achat;Emplacement;Note\n"
                "Neuve;1;oui;Fictif;;oui;02/03/2024;7,50 €;2024-01-02;Étagère;bien\n"
                "Neuve;2;;Fictif;;;;;;;\nNeuve;3;envie;Fictif;;;;;;;\n"
                "Connue;3;oui;;;x;;6,90;;Salon;\nConnue;1;non;;;;;;;;\n")
        key = ("(SELECT s.title || '/' || v.number FROM volumes v JOIN editions e ON e.id=v.edition_id JOIN series s ON s.id=e.series_id"
               " WHERE v.id=x.volume_id)")
        for unown in (False, True):
            states = []
            for former in (True, False):
                with self.subTest(unown=unown, former=former), db.use("abcd"[2 * unown + former] * 16):
                    library.create_series("Connue", "Fictif", released=3, owned="1-2")
                    if former:
                        library.import_rows(library.rows_from_csv(text), allow_unown=unown)
                    else:
                        opened = table(text)
                        shown = transfer.preview(opened["token"], opened["mapping"], {**opened["options"], "unown": unown}, {})
                        self.assertEqual(shown["personal"], {"location": 2, "note": 1, "paid_price": 2})
                        transfer.confirm(opened["token"])
                    states.append([sorted(self.rows(sql), key=str) for sql in (
                        f"SELECT {key}, owned FROM local_possessions x", f"SELECT {key}, paid_price, purchase_date, location, note FROM volume_notes x",
                        f"SELECT {key}, read_at FROM reads x", f"SELECT {key}, kind, amount, booked_on FROM ledger x", "SELECT title FROM series")])
            self.assertEqual(states[0], states[1])


if __name__ == "__main__":
    unittest.main()
