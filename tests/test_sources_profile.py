"""MangaCollec ne connaît qu'une collection, une personne peut en avoir plusieurs : la comparaison porte sur tout le profil.

Données fictives (tests/fixtures.py), aucun réseau : Naruto t.1-3 et Saint Seiya t.1 chez la source."""
from unittest import mock

from app import catalog, connectors, db, library, registry, sources_diff, sync
from tests import fixtures as fx
from tests.test_access import AccessBase, on


class ProfileBase(AccessBase):
    def setUp(self):
        super().setUp()
        self.home = self.admin.get("/api/collections").json()[0]["id"]
        self.other = self.admin.post("/api/collections", json={"name": "Maison"}).json()["id"]

    def read(self, collection=None, user="tester", store=None, mode="rapide"):
        """Relie cette collection à la source et la lit."""
        with db.use(collection or self.home):
            with db.session() as connection:
                db.set_meta(connection, "mangacollec_user", user)
            connectors.set_enabled("mangacollec", True)
            self.assertTrue(sync.run(mode, client=fx.FakeClient(collection=store)))
            self.assertIsNone(sync.state["error"])

    def report(self, collection=None, client=None):
        answer = (client or self.admin).get("/api/sources/diff", headers=on(collection or self.home))
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def items(self, collection=None):
        return {(i["kind"], i["ref_id"]): i for i in self.report(collection)["sources"][0]["items"]}

    def decide(self, choice, *refs, collection=None, client=None):
        answer = (client or self.admin).post("/api/sources/diff/decisions", headers=on(collection or self.home), json={
            "source": "mangacollec", "choice": choice, "items": [{"kind": k, "ref_id": r} for k, r in refs]})
        self.assertEqual(answer.status_code, 200, answer.text)
        return {k: v for k, v in answer.json().items() if v}

    def rows(self, collection, query, *args):
        with db.use(collection), db.session() as connection:
            return [tuple(r) for r in connection.execute(query, args)]

    def owned(self, collection):
        with db.use(collection), db.session() as connection:
            cat = catalog.Catalog(connection)
            return {v for v in cat.possessions if cat.editions.get(cat.volumes[v]["edition_id"], {}).get("series_id") not in cat.removed_series}

    def move(self, *series):
        path = f"/api/collections/{self.home}/deplacer"
        seen = self.admin.post(path, json={"to": self.other, "series": list(series)})
        done = self.admin.post(path, json={"to": self.other, "series": list(series), "check": seen.json()["check"]})
        self.assertEqual(done.status_code, 200, done.text)

    def mine(self, title="Naruto", owned="1-3", collection=None, isbns=True):
        """La même série que la source, saisie à la main dans l'autre collection. → tomes."""
        with db.use(collection or self.other):
            made = library.create_series(title, publisher="Kana", released=3, owned=owned)
            with db.session() as connection:
                ids = [r[0] for r in connection.execute("SELECT id FROM volumes WHERE edition_id=? ORDER BY number", (made["edition_id"],))]
                if isbns:
                    connection.executemany("UPDATE volumes SET isbn=? WHERE id=?", [(v["isbn"], i) for v, i in zip(fx.NARUTO_VOLS, ids)])
        return made, ids


class UnionTests(ProfileBase):
    def test_a_moved_series_makes_no_difference(self):
        self.read()
        self.move("s-naruto")
        for collection in (self.home, self.other):  # le même rapport, d'où qu'on le regarde
            report = self.report(collection)
            self.assertEqual(report["sources"][0]["counts"]["total"], 0)
            self.assertEqual([c["name"] for c in report["collections"]], ["Ma collection", "Maison"])
        self.read()  # et la lecture suivante ne la ramène pas
        self.assertEqual(self.items(), {})
        self.assertFalse({"v-n1", "v-n2", "v-n3"} & self.owned(self.home))

    def test_owned_in_one_is_owned(self):
        self.read()
        self.move("s-naruto")
        self.rows(self.other, "UPDATE local_possessions SET owned=0 WHERE volume_id='v-n2'")
        item = self.items()["volume", "v-n2"]
        self.assertEqual((item["side"], item["collections"], item["series_removed"]), ("source_only", ["Maison"], False))
        self.rows(self.other, "UPDATE local_follows SET following=0 WHERE edition_id='e-naruto'")
        self.assertEqual(self.items()["edition", "e-naruto"]["manakura_label"], "Abandonnée")

    def test_archived_counts_and_is_never_written(self):
        self.read()
        self.move("s-naruto")
        self.rows(self.other, "UPDATE local_possessions SET owned=0 WHERE volume_id='v-n2'")
        self.rows(self.other, "INSERT INTO local_possessions VALUES('v-np', 1, '2026-01-01')")  # aucun tome connu : seulement ici
        self.assertEqual(self.admin.post(f"/api/collections/{self.other}/archiver").status_code, 200)
        self.assertEqual(set(self.items()), {("volume", "v-n2"), ("volume", "v-np")})
        before = self.rows(self.other, "SELECT * FROM local_possessions")
        self.assertEqual(self.decide("source", ("volume", "v-n2"), ("volume", "v-np")), {"archived": 2})
        self.assertEqual(self.rows(self.other, "SELECT * FROM local_possessions"), before)
        self.assertNotIn("v-n2", self.owned(self.home))
        self.assertEqual(self.report(self.other)["sources"][0]["counts"]["total"], 2)  # consultable depuis l'archivée

    def test_hand_made_series_match_by_isbn_then_number(self):
        made, ids = self.mine()
        self.rows(self.other, "UPDATE volumes SET isbn=NULL WHERE id=?", ids[2])
        self.read()
        self.assertEqual(self.items(), {})
        self.rows(self.other, "UPDATE volumes SET title='Coffret' WHERE id=?", ids[2])  # même numéro, autre livre
        self.assertEqual({k[1] for k in self.items()}, {"v-n3", ids[2]})
        self.assertFalse(self.items()["volume", ids[2]]["pushable"])

    def test_ambiguous_isbn_is_left_to_the_person(self):
        _, ids = self.mine(owned="1")
        self.rows(self.other, "UPDATE volumes SET isbn=?, number=1 WHERE id=?", fx.NARUTO_VOLS[0]["isbn"], ids[1])
        self.read()
        self.assertIn(("volume", ids[0]), self.items())

    def test_damaged_collection_only_certain_differences(self):
        self.read()
        self.move("s-naruto")
        self.rows(self.home, "INSERT INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        self.decide("push", ("volume", "v-o2"))
        real = sources_diff.profile_view.View

        def broken(item, connection):
            if item["id"] == self.other:
                raise db.Unavailable("abîmée")
            return real(item, connection)
        with mock.patch.object(sources_diff.profile_view, "View", broken):
            report = self.report()
            self.assertEqual(report["unavailable"], ["Maison"])
            self.assertEqual([i["ref_id"] for i in report["sources"][0]["items"]], ["v-o2"])
            self.read(store=fx.collection_store(extra_possessions=["v-o2"]))
        self.assertEqual(self.rows(self.home, "SELECT ref_id FROM source_decisions"), [("v-o2",)])  # rien n'est conclu sans elle

    def test_two_profiles_add_up_and_one_profile_counts_once(self):
        self.read()
        self.read(self.other, user="second", store=fx.collection_store(extra_possessions=["v-o2"]))
        source = self.report()["sources"][0]
        self.assertEqual((source["profiles"], source["counts"]["total"]), (["tester", "second"], 0))
        # Même pseudo des deux côtés : la lecture la plus récente fait foi, et chacune garde sa copie.
        self.read(self.other, user="TESTER")
        source = self.report()["sources"][0]
        self.assertEqual(len(source["profiles"]), 1)
        self.assertEqual(source["counts"]["total"], 0)


class DecisionTests(ProfileBase):
    def test_taking_the_source_writes_where_the_series_lives(self):
        self.read()
        self.move("s-naruto")
        self.rows(self.other, "UPDATE local_possessions SET owned=0 WHERE volume_id='v-n2'")
        self.assertEqual(self.decide("source", ("volume", "v-n2")), {"applied": 1})
        self.assertIn("v-n2", self.owned(self.other))
        self.assertNotIn("v-n2", self.owned(self.home))
        self.assertEqual(self.items(), {})

    def test_a_volume_unknown_over_there_is_brought(self):
        self.read()
        self.move("s-naruto")
        self.rows(self.other, "DELETE FROM local_possessions WHERE volume_id='v-n3'")
        self.rows(self.other, "DELETE FROM volumes WHERE id='v-n3'")
        self.assertEqual(self.decide("source", ("volume", "v-n3")), {"applied": 1})
        self.assertEqual(self.rows(self.other, "SELECT edition_id, number FROM volumes WHERE id='v-n3'"), [("e-naruto", 3)])
        self.assertEqual(self.items(), {})

    def test_hand_made_edition_receives_a_local_volume(self):
        made, ids = self.mine()
        self.rows(self.other, "DELETE FROM local_possessions WHERE volume_id=?", ids[2])
        self.rows(self.other, "DELETE FROM volumes WHERE id=?", ids[2])
        self.read()
        self.assertEqual(set(self.items()), {("volume", "v-n3")})
        self.assertEqual(self.decide("source", ("volume", "v-n3")), {"applied": 1})
        [(new, edition)] = self.rows(self.other, "SELECT id, edition_id FROM volumes WHERE number=3")
        self.assertTrue(new.startswith("local-"))
        self.assertEqual(edition, made["edition_id"])
        self.assertEqual(self.items(), {})

    def test_removal_reaches_every_holder(self):
        self.read()
        self.rows(self.home, "INSERT INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        self.move("s-ongoing")
        self.rows(self.home, "DELETE FROM dismissed WHERE ref_id='s-ongoing'")
        self.rows(self.home, "INSERT OR REPLACE INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        self.assertEqual(self.items()["volume", "v-o2"]["collections"], ["Ma collection", "Maison"])
        self.assertEqual(self.decide("source", ("volume", "v-o2")), {"applied": 1})
        self.assertFalse("v-o2" in self.owned(self.home) | self.owned(self.other))
        with db.use(self.other):
            self.assertTrue(list((db.path().parent / "backups").glob("avant-ecarts-*.db")))

    def test_choices_are_shared_and_close_themselves(self):
        self.read()
        self.move("s-ongoing")
        self.rows(self.other, "INSERT OR REPLACE INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        self.decide("push", ("volume", "v-o2"), collection=self.other)
        self.assertEqual(self.report()["sources"][0]["counts"]["push"], 1)
        self.assertEqual(self.rows(self.other, "SELECT * FROM source_decisions"), [])  # gardé là où la source est reliée
        self.read(store=fx.collection_store(extra_possessions=["v-o2"]))
        self.assertEqual(self.rows(self.home, "SELECT * FROM source_decisions"), [])
        self.assertIn("1 report(s) vérifié(s)", self.rows(self.home, "SELECT detail FROM sync_log ORDER BY id DESC LIMIT 1")[0][0])
        self.assertEqual(self.items(), {})

    def test_an_old_choice_of_one_collection_still_holds(self):
        self.read()
        self.rows(self.home, "INSERT INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        self.rows(self.other, "INSERT INTO source_decisions(source, kind, ref_id, choice, expected, decided_at) VALUES('mangacollec','volume','v-o2','ignore','true','2026-01-01')")
        self.assertEqual(self.items()["volume", "v-o2"]["decision"], "ignore")
        self.decide("reset", ("volume", "v-o2"))
        self.assertIsNone(self.items()["volume", "v-o2"]["decision"])


class ArrivalTests(ProfileBase):
    def test_first_reading_does_not_duplicate(self):
        made, ids = self.mine(owned="1-2")
        self.read()
        self.assertEqual(self.owned(self.home) & {"v-n1", "v-n2", "v-n3"}, set())
        self.assertIn("v-o1", self.owned(self.home))  # inconnue ailleurs : elle entre
        self.assertEqual(set(self.items()), {("volume", "v-n3")})
        self.assertIn("1 série(s) déjà dans une autre", self.rows(self.home, "SELECT detail FROM sync_log")[0][0])
        self.assertEqual(self.decide("source", ("volume", "v-n3")), {"applied": 1})
        self.assertIn(ids[2], self.owned(self.other))

    def test_a_series_already_here_stays(self):
        self.read()
        self.mine()
        self.read()
        self.assertIn("v-n1", self.owned(self.home))
        self.assertEqual(self.rows(self.home, "SELECT * FROM dismissed"), [])


class PrivacyTests(ProfileBase):
    def test_another_account_never_counts(self):
        client, _ = self.account("camille", role="admin")
        theirs = client.get("/api/collections").json()[0]["id"]
        self.mine("Naruto", collection=theirs)
        self.read()
        report = self.report()
        self.assertNotIn(theirs, [c["id"] for c in report["collections"]])
        self.assertEqual(report["sources"][0]["counts"]["total"], 0)
        self.assertIn("v-n1", self.owned(self.home))  # pas écartée à cause de la collection de quelqu'un d'autre
        self.assertFalse(self.report(theirs, client)["sources"][0]["available"])

    def test_a_guest_learns_nothing(self):
        self.read()
        self.rows(self.home, "INSERT INTO local_possessions VALUES('v-o2', 1, '2026-01-01')")
        guest = self.linked("camille", "membre", self.home)
        guest = guest[0] if isinstance(guest, tuple) else guest
        report = self.report(self.home, guest)
        self.assertEqual((report["sources"][0]["available"], report["collections"], report["to_decide"]), (False, [], 0))
        self.assertNotIn("Maison", str(report))
        answer = guest.post("/api/sources/diff/decisions", headers=on(self.home), json={"source": "mangacollec", "choice": "source", "items": [{"kind": "volume", "ref_id": "v-o2"}]})
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(guest.get("/api/sources", headers=on(self.home)).json()["mangacollec"]["elsewhere"], [])

    def test_the_connector_is_known_everywhere(self):
        self.read()
        elsewhere = self.admin.get("/api/sources", headers=on(self.other)).json()["mangacollec"]["elsewhere"]
        self.assertEqual(elsewhere, [{"id": self.home, "name": "Ma collection", "user": "tester"}])
        self.assertEqual(self.admin.get("/api/sources", headers=on(self.home)).json()["mangacollec"]["elsewhere"], [])
