"""Déplacer des séries d'une collection à une autre : rien ne se perd, rien ne compte deux fois. Données fictives."""
from unittest import mock

from app import backup, config, covers, db, library, purchases, records, registry, sync
from tests import fixtures as fx
from tests.test_access import AccessBase, on

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class MoveTests(AccessBase):
    def setUp(self):
        super().setUp()
        self.home = self.admin.get("/api/collections").json()[0]["id"]
        self.other = self.admin.post("/api/collections", json={"name": "Maison"}).json()["id"]

    # ---- aides
    def make(self, title="Lame fictive", owned="1-3", collection=None, **more):
        with db.use(collection or self.home):
            made = library.create_series(title, publisher="Éditeur fictif", released=5, owned=owned, authors="Ana Fictive", **more)
            return made["series_id"], self.volumes(made["edition_id"])

    def volumes(self, edition_id):
        with db.session() as connection:
            return [r[0] for r in connection.execute("SELECT id FROM volumes WHERE edition_id=? ORDER BY number", (edition_id,))]

    def ask(self, *series, origin=None, to=None, client=None, **more):
        return (client or self.admin).post(f"/api/collections/{origin or self.home}/deplacer", json={"to": to or self.other, "series": list(series), **more})

    def move(self, *series, **ends):
        seen = self.ask(*series, **ends)
        self.assertEqual(seen.status_code, 200, seen.text)
        done = self.ask(*series, check=seen.json()["check"], **ends)
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()

    def call(self, method, path, body=None, collection=None):
        answer = self.admin.request(method, path, json=body, headers=on(collection or self.home))
        self.assertLess(answer.status_code, 300, answer.text)
        return answer.json()

    def todo(self, collection, volume, price, *steps):
        self.call("POST", "/api/todos", {"kind": "volume", "ref_id": volume, "label": "Lame fictive", "price": price}, collection)
        found = self.rows(collection, "SELECT id FROM todos WHERE ref_id=?", volume)[0]["id"]
        for step in steps:
            self.call("POST", f"/api/todos/{found}/{step}", {}, collection)

    def rows(self, collection, query, *args):
        with db.use(collection), db.session() as connection:
            return [dict(r) for r in connection.execute(query, args)]

    def paid(self, *collections):
        return round(sum(r["amount"] for c in collections or (self.home, self.other) for r in self.rows(c, "SELECT amount FROM ledger")), 2)

    def owned(self, collection):
        return next(c["volumes"] for c in self.admin.get("/api/collections").json() if c["id"] == collection)

    def everything(self, collection):
        with db.use(collection), db.session() as connection:
            return {t: {k: c for k, _, c in records.rows(connection, t)} for t in records.TABLES}

    # ---- déplacement simple
    def rich(self):
        """Une série avec un peu de tout."""
        series, v = self.make()
        self.call("PUT", f"/api/volumes/{v[0]}/personal", {"paid_price": 6.9, "purchase_date": "2026-03-02", "condition": "bon", "location": "Étagère 1", "note": "dédicacé"})
        with db.use(self.home):
            purchases.add_copy(v[1], paid_price=4.0, condition="moyen")
        uid = self.rows(self.home, "SELECT uid FROM copies")[0]["uid"]
        self.call("POST", "/api/loans", {"volume_ids": [v[0]], "borrower": "Camille"})
        self.call("POST", f"/api/volumes/{v[0]}/read", {"read": True})
        self.call("PUT", f"/api/series/{series}/personal", {"rating": 8, "favorite": True, "note": "à relire"})
        self.call("POST", "/api/todos", {"kind": "volume", "ref_id": v[3], "label": "Lame fictive t.4", "price": 7.2})
        listed = self.call("POST", "/api/lists", {"kind": "collection", "name": "Vitrine du salon"})
        self.call("POST", f"/api/lists/{listed['id']}/items", {"items": [{"ref_kind": "series", "ref_id": series}]})
        with db.use(self.home):
            covers.store(v[0], PNG, "image/png")
        return series, v, uid

    def test_everything_follows_and_comes_back(self):
        series, v, uid = self.rich()
        stay, _ = self.make("Reste ici")
        before, paid = self.everything(self.home), self.paid()
        done = self.move(series)
        self.assertEqual({k: done[k] for k in ("series", "volumes", "copies", "read", "loans", "listed", "purchases", "doubles", "blocked", "joined")},
                         {"series": 1, "volumes": 3, "copies": 1, "read": 1, "loans": 1, "listed": 1, "purchases": 2, "doubles": 0, "blocked": [], "joined": []})
        self.assertEqual([s["id"] for s in self.rows(self.home, "SELECT id FROM series")], [stay])
        for table in ("volume_notes", "copies", "loans", "reads", "todos", "ledger", "series_personal", "list_items"):
            self.assertEqual(self.rows(self.home, f"SELECT * FROM {table}"), [], table)  # noqa: S608
        self.assertEqual(self.paid(self.home), 0)
        self.assertEqual(self.paid(self.other), paid)
        self.assertEqual((self.owned(self.home), self.owned(self.other)), (3, 3))
        self.assertEqual(self.rows(self.other, "SELECT uid, paid_price, condition FROM copies"), [{"uid": uid, "paid_price": 4.0, "condition": "moyen"}])
        image = self.rows(self.other, "SELECT image_url FROM volumes WHERE id=?", v[0])[0]["image_url"]
        name = image[len(covers.PREFIX):]
        with db.use(self.other):
            self.assertIsNotNone(covers.path_of(name))
        with db.use(self.home):
            self.assertIsNone(covers.path_of(name))
        sheet = self.admin.get(f"/api/series/{series}/sheet", headers=on(self.other))
        self.assertEqual(sheet.status_code, 200)
        # Retour : la collection d'origine est celle d'avant, à la date technique près.
        self.move(series, origin=self.other, to=self.home)
        after = self.everything(self.home)
        for table in records.TABLES:
            self.assertEqual({k: records.fingerprint(c) for k, c in after[table].items()}, {k: records.fingerprint(c) for k, c in before[table].items()}, table)
        self.assertEqual({k: c["created_at"] for k, c in after["ledger"].items()}, {k: c["created_at"] for k, c in before["ledger"].items()})

    def test_preview_writes_nothing_and_must_be_current(self):
        series, v = self.make()
        before = self.everything(self.home), self.everything(self.other)
        seen = self.ask(series).json()
        self.assertEqual((self.everything(self.home), self.everything(self.other)), before)
        self.call("POST", f"/api/volumes/{v[0]}/read", {"read": True})
        late = self.ask(series, check=seen["check"])
        self.assertEqual(late.status_code, 409)
        self.assertIn("a changé", late.json()["detail"])
        self.assertEqual(self.owned(self.home), 3)

    def test_nothing_is_written_without_a_copy_or_after_a_failure(self):
        series, _ = self.make()
        check, before = self.ask(series).json()["check"], (self.everything(self.home), self.everything(self.other))
        with mock.patch("app.moves.backup.snapshot", side_effect=backup.CopyFailed("Plus de place.")):
            self.assertGreaterEqual(self.ask(series, check=check).status_code, 400)
        original, calls = records.apply, []

        def broken(*args):
            calls.append(1)
            if len(calls) == 2:  # l'arrivée est écrite, le départ échoue
                raise records.Stale("series")
            return original(*args)
        with mock.patch("app.moves.records.apply", side_effect=broken), self.assertRaises(records.Stale):
            self.ask(series, check=check)
        self.assertEqual((self.everything(self.home), self.everything(self.other)), before)
        self.move(series)
        for collection in (self.home, self.other):
            with db.use(collection):
                self.assertTrue(list((db.path().parent / "backups").glob("avant-deplacement-*.db")))

    # ---- série déjà là-bas
    def both(self):
        """La même série des deux côtés, avec les mêmes identifiants : déplacée, puis une partie rapportée à la main."""
        series, v = self.make(owned="1-2")
        self.move(series)
        with db.use(self.other), db.session() as there:
            found = {t: {k: c for k, _, c in records.rows(there, t)} for t in ("types", "publishers", "series", "editions", "volumes")}
        with db.use(self.home), db.session() as here:
            records.apply(here, found, {t: {k: records.fingerprint(c) for k, _, c in records.rows(here, t)} for t in found})
            here.execute("INSERT INTO local_follows SELECT id, 1, '2026-01-01' FROM editions WHERE series_id=?", (series,))
            here.executemany("INSERT INTO local_possessions VALUES(?,1,'2026-01-01')", [(v[1],), (v[2],)])
        return series, v

    def test_a_volume_owned_twice_becomes_a_double(self):
        series, v = self.both()
        self.call("PUT", f"/api/volumes/{v[1]}/personal", {"paid_price": 5.5, "purchase_date": "2026-02-01", "condition": "bon"})
        self.call("PUT", f"/api/volumes/{v[1]}/personal", {"paid_price": 8.0, "condition": "neuf"}, self.other)
        self.call("POST", "/api/loans", {"volume_ids": [v[1]], "borrower": "Camille"})
        done = self.move(series)
        self.assertEqual((done["doubles"], done["joined"]), (1, ["Lame fictive"]))
        self.assertEqual(self.owned(self.other), 3)
        copy = self.rows(self.other, "SELECT * FROM copies")
        self.assertEqual([(c["volume_id"], c["paid_price"], c["condition"]) for c in copy], [(v[1], 5.5, "bon")])
        self.assertEqual(self.rows(self.other, "SELECT copy_uid FROM loans")[0]["copy_uid"], copy[0]["uid"])
        self.assertEqual(self.rows(self.other, "SELECT condition FROM volume_notes")[0]["condition"], "neuf")
        self.assertEqual((self.paid(self.home), self.paid(self.other)), (0, 13.5))
        self.assertEqual(self.rows(self.other, "SELECT booked_on FROM ledger WHERE source='copie'")[0]["booked_on"], "2026-02-01")

    def test_purchases_from_both_lists_are_counted_once_each(self):
        series, v = self.both()
        for collection, price in ((self.home, 7.0), (self.other, 9.0)):
            self.todo(collection, v[1], price, "order", "receive")
        self.call("PUT", f"/api/volumes/{v[2]}/personal", {"paid_price": 3.0})
        self.assertEqual(self.paid(), 19.0)
        self.move(series)
        self.assertEqual((self.paid(self.home), self.paid(self.other)), (0, 19.0))
        # Rien ne change quand la fiche est ensuite modifiée : le registre se recalcule à l'identique.
        self.call("PUT", f"/api/volumes/{v[1]}/personal", {"note": "relu"}, self.other)
        self.assertEqual(self.paid(self.other), 19.0)

    def test_what_is_noted_there_stays(self):
        series, v = self.both()
        self.call("PUT", f"/api/series/{series}/personal", {"rating": 3, "note": "ici", "favorite": True})
        self.call("PUT", f"/api/series/{series}/personal", {"rating": 9}, self.other)
        self.move(series)
        self.assertEqual(self.rows(self.other, "SELECT rating, note, favorite FROM series_personal"), [{"rating": 9, "note": "ici", "favorite": 1}])

    def test_ordered_on_both_sides_stays(self):
        series, v = self.both()
        free, _ = self.make("Libre")
        for collection in (self.home, self.other):
            self.todo(collection, v[4], 7, "order")
        done = self.move(series, free)
        self.assertEqual([(b["id"], b["reason"]) for b in done["blocked"]], [(series, "le même tome est commandé des deux côtés")])
        self.assertEqual(done["series"], 1)
        self.assertEqual([r["id"] for r in self.rows(self.home, "SELECT id FROM series")], [series])
        only = self.ask(series)
        self.assertEqual(only.json()["series"], 0)
        self.assertEqual(self.ask(series, check=only.json()["check"]).status_code, 409)

    def test_a_current_order_replaces_an_old_article(self):
        series, v = self.both()
        self.todo(self.home, v[3], 7, "order")
        self.todo(self.other, v[3], 6, "receive")
        self.move(series)
        self.assertEqual([r["status"] for r in self.rows(self.other, "SELECT status FROM todos WHERE ref_id=?", v[3])], ["commande"])
        self.assertEqual(self.paid(), 6.0)

    # ---- série d'une source connectée
    def test_a_sourced_series_does_not_come_back(self):
        with db.use(self.home), mock.patch.object(config, "MANGACOLLEC_USER", "tester"):
            self.assertTrue(sync.run("complet", client=fx.FakeClient()))
            with db.session() as connection:
                series = connection.execute("SELECT e.series_id FROM possessions p JOIN volumes v ON v.id=p.volume_id JOIN editions e ON e.id=v.edition_id LIMIT 1").fetchone()[0]
        total = self.owned(self.home)
        done = self.move(series)
        self.assertEqual((self.owned(self.home), self.owned(self.other)), (total - done["volumes"], done["volumes"]))
        self.assertGreater(done["volumes"], 0)
        with db.use(self.home), mock.patch.object(config, "MANGACOLLEC_USER", "tester"):
            self.assertTrue(sync.run("complet", client=fx.FakeClient()))
        self.assertEqual(self.owned(self.home), total - done["volumes"])
        shown = {e["series_id"] for e in self.admin.get("/api/data", headers=on(self.home)).json()["editions"]}
        self.assertNotIn(series, shown)
        self.assertIn(series, {e["series_id"] for e in self.admin.get("/api/data", headers=on(self.other)).json()["editions"]})
        self.assertEqual(self.ask(series).status_code, 409)  # plus ici
        back = self.move(series, origin=self.other, to=self.home)
        self.assertEqual((back["doubles"], back["joined"]), (0, []))
        self.assertEqual((self.owned(self.home), self.owned(self.other)), (total, 0))

    # ---- catalogue et ventes
    def test_same_publisher_and_author_are_not_doubled(self):
        first, _ = self.make("Une")
        self.make("Deux", collection=self.other)
        self.move(first)
        for table in ("publishers", "authors", "types", "jobs"):
            self.assertEqual(len(self.rows(self.other, f"SELECT id FROM {table}")), 1, table)  # noqa: S608
        self.assertEqual(self.rows(self.other, "SELECT COUNT(*) AS n FROM tasks t JOIN authors a ON a.id=t.author_id JOIN jobs j ON j.id=t.job_id"), [{"n": 2}])

    def test_a_sale_follows_its_copy(self):
        series, v = self.make()
        with db.use(self.home):
            purchases.add_copy(v[0], paid_price=5.0)
        uid = self.rows(self.home, "SELECT uid FROM copies")[0]["uid"]
        self.call("POST", "/api/ventes", {"request_id": "demande-fictive-1", "items": [{"copy": uid, "price": 12.0, "fees": 1.0}]})
        total = self.paid()
        self.move(series)
        self.assertEqual((self.paid(self.home), self.paid(self.other)), (0, total))
        self.assertEqual(len(self.rows(self.other, "SELECT 1 AS x FROM sales WHERE cancelled_at IS NULL")), 1)
        self.assertEqual(self.rows(self.home, "SELECT * FROM sales"), [])

    def test_many_series_at_once(self):
        made = [self.make(f"Série {n}")[0] for n in range(40)]
        done = self.move(*made)
        self.assertEqual((done["series"], done["volumes"], self.owned(self.home), self.owned(self.other)), (40, 120, 0, 120))

    # ---- droits
    def test_rights_on_both_sides(self):
        series, _ = self.make()
        stranger, _ = self.account("etranger")
        theirs = stranger.get("/api/collections").json()[0]["id"]
        self.assertEqual(self.ask(series, client=stranger).status_code, 404)
        self.assertEqual(self.ask(series, client=stranger, origin=theirs, to=self.home).status_code, 404)
        self.assertEqual(self.ask(series, to=theirs).status_code, 404)
        viewer, _ = self.linked("regard", "viewer", self.home, self.other)
        self.assertEqual(self.ask(series, client=viewer).status_code, 403)
        user, _ = self.linked("aide", "membre", self.home, self.other)
        self.assertEqual(self.ask(series, client=user).status_code, 200)
        alone, _ = self.linked("seul", "membre", self.home)
        self.assertEqual(self.ask(series, client=alone).status_code, 404)
        self.assertEqual(self.ask(series, to=self.home).status_code, 422)
        self.assertEqual(self.ask("inconnue").status_code, 409)
        registry.create_collection(registry.OWNER, "Autre")
        self.admin.post(f"/api/collections/{self.other}/archiver")
        self.assertEqual(self.ask(series).status_code, 423)
        self.assertEqual(self.owned(self.home), 3)
