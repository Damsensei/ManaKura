"""Toutes les collections ensemble : additions, droits, collections communes, archivées ou illisibles.

Données fictives. Les calculs (app/ensemble.py) sont vérifiés sans base ; l'API l'est avec de vraies collections."""
import unittest

from app import db, ensemble, ledger, library, shelves, timeutil
from tests.test_access import AccessBase, on


def volume(volume_id, edition="e1", state="possede", read=False, **more):
    return {"id": volume_id, "edition_id": edition, "number": int(volume_id[1:]), "title": None, "state": state, "read": read, "read_at": None,
            "acquired_at": None, "loaned_to": None, "order_status": None, "copies": 0, "price_new": 7.0, "paid": None, "isbn": None, **more}


def shelf(*volumes, series="s1", title="Lame fictive", genres=("Action",), demographic="shonen"):
    return {"series": {series: {"id": series, "title": title, "demographic": demographic, "publishers": ["Éditeur fictif"], "cover": None,
                                "genres": [{"id": g, "label": g} for g in genres]}},
            "editions": {"e1": {"id": "e1", "series_id": series, "title": "Édition simple", "publisher": "Éditeur fictif",
                                "status_label": "En cours", "following": "suivie", "owned": 1}},
            "volumes": list(volumes)}


A, B = {"id": "a", "name": "A"}, {"id": "b", "name": "B"}


class CombineTests(unittest.TestCase):
    def setUp(self):
        self.both = [(A, shelf(volume("t1", read=True), volume("t2"))), (B, shelf(volume("t1")))]

    def test_possessions_add_up_and_objects_are_counted_once(self):
        total = ensemble.combine(self.both)
        self.assertEqual((total["possessions"], total["distinct_volumes"], total["distinct_editions"], total["distinct_series"]), (3, 2, 1, 1))
        self.assertEqual((total["read"], total["to_read"], total["read_rate"], total["distinct_read"], total["in_several"]), (1, 2, 33, 1, 1))
        self.assertEqual(total["value_new"], 21.0)

    def test_both_states_of_the_same_volume_stay_visible(self):
        found = ensemble.sheet(self.both, "s1")
        first = found["editions"][0]["volumes"][0]
        self.assertEqual([(s["collection"], s["read"]) for s in first["states"]], [("a", True), ("b", False)])
        self.assertIsNone(ensemble.sheet(self.both, "inconnue"))

    def test_nothing_to_divide(self):
        empty = ensemble.combine([])
        self.assertEqual((empty["possessions"], empty["read_rate"]), (0, None))
        self.assertIsNone(ensemble.numbers(shelf(volume("t1", state="manquant")))["read_rate"])
        self.assertEqual(ensemble.series([])["pages"], 1)

    def test_same_title_is_not_the_same_series(self):
        found = ensemble.series([(A, shelf(volume("t1"))), (B, shelf(volume("t1"), series="s2"))])
        self.assertEqual([r["id"] for r in found["items"]], ["s1", "s2"])

    def test_filters_and_pages_cover_the_whole_set(self):
        many = [(A, {"series": {}, "editions": {}, "volumes": []})]
        for n in range(130):
            one = shelf(volume("t1"), series=f"s{n:03}", title=f"Titre {n:03}", genres=("Sport",) if n % 2 else ("Magie",))
            many[0][1]["series"].update(one["series"])
            many[0][1]["editions"][f"e{n}"] = {**one["editions"]["e1"], "id": f"e{n}"}
            many[0][1]["volumes"].append({**one["volumes"][0], "id": f"v{n}", "edition_id": f"e{n}"})
        last = ensemble.series(many, page=9)
        self.assertEqual((last["total"], last["page"], last["pages"], len(last["items"])), (130, 3, 3, 10))
        self.assertEqual(ensemble.series(many, genre="Sport")["total"], 65)
        self.assertEqual([r["title"] for r in ensemble.series(many, q="titre 129")["items"]], ["Titre 129"])
        self.assertEqual(ensemble.series(many, state="partagees")["total"], 0)
        with self.assertRaises(ValueError):
            ensemble.series(many, sort="hasard")

    def test_groups_add_possessions_and_count_series_once(self):
        found = ensemble.groups(self.both, "kind")
        self.assertEqual(found, [{"name": "Action", "possessions": 3, "read": 1, "read_rate": 33, "distinct_volumes": 2, "distinct_series": 1}])


class MatchTests(unittest.TestCase):
    """Rapprochements : calcul pur."""
    def shelves(self):
        return [(A, shelf(volume("t1", read=True), volume("t2"))), (B, {**shelf(volume("u1"), series="local-2", title="Lamé  Fictive !")})]

    def test_twins_are_asked_never_assumed(self):
        both = self.shelves()
        both[1][1]["volumes"][0]["number"] = 1
        for _, facts in both:
            next(iter(facts["series"].values()))["owned"] = 1
        self.assertEqual([t["ids"] for t in ensemble.twins(both)], [["local-2", "s1"]])
        self.assertEqual(ensemble.twins(both, [["s1", "local-2"]]), [])
        self.assertEqual(ensemble.combine(both)["distinct_series"], 2)

    def test_linked_series_are_counted_once_and_keep_their_own_ids(self):
        both = self.shelves()
        linked = ensemble.relabel(both, [["s1", "local-2"]])
        total = ensemble.combine(linked)
        self.assertEqual((total["possessions"], total["distinct_volumes"], total["distinct_editions"], total["distinct_series"]), (3, 2, 1, 1))
        found = ensemble.sheet(linked, "s1")
        self.assertEqual([(s["collection"], s["volume"]) for s in found["editions"][0]["volumes"][0]["states"]], [("a", "t1"), ("b", "u1")])
        self.assertEqual(found["own"], {"a": "s1", "b": "local-2"})
        self.assertEqual(both, self.shelves())  # les faits gardés en mémoire ne changent pas

    def test_two_linked_series_in_one_collection_stay_apart(self):
        double = shelf(volume("t1"))
        double["series"]["local-2"] = {**double["series"]["s1"], "id": "local-2"}
        self.assertEqual(set(ensemble.relabel([(A, double)], [["s1", "local-2"]])[0][1]["series"]), {"s1", "local-2"})

    def test_same_purchase_in_two_collections(self):
        line = {"id": 1, "kind": "achat", "amount": 7.5, "booked_on": "2026-05-02", "volume_id": "t1", "label": None, "shop": None, "source": "todo", "source_id": "4"}
        both = [(A, shelf(volume("t1"))), (B, shelf(volume("t1")))]
        groups = ensemble.same_purchases([(A, [line, {**line, "id": 2, "source_id": "5"}]), (B, [line])], both)
        self.assertEqual([g["ids"] for g in groups], [["a/todo/4", "b/todo/4"]])  # le second de A n'a pas de pendant
        self.assertEqual(ensemble.same_purchases([(A, [line]), (B, [{**line, "amount": 7.6}])], both), [])
        self.assertEqual(len(ensemble.merged_purchases(groups, [["a/todo/4", "b/todo/4"]], "2026-05", "2026-05")), 1)
        self.assertEqual(ensemble.merged_purchases(groups, [["a/todo/4", "b/todo/4"]], "2026-06"), [])
        one_side, two_sides = {("a", "t1")}, {("a", "t1"), ("b", "t1")}  # un filtre qui écarte un côté ne le compte déjà plus
        self.assertEqual(ensemble.merged_purchases(groups, [["a/todo/4", "b/todo/4"]], volumes=one_side), [])
        self.assertEqual(len(ensemble.merged_purchases(groups, [["a/todo/4", "b/todo/4"]], volumes=two_sides)), 1)


class EnsembleApiTests(AccessBase):
    def test_a_late_write_keeps_the_day_of_the_gesture(self):
        ids = self.fill("principale")

        def view(i):
            return next(v for v in self.admin.get("/api/data").json()["volumes"] if v["id"] == i)
        for path, method, body in ((f"{ids[0]}/owned", "PUT", {"owned": True}), (f"{ids[0]}/read", "POST", {"read": True})):
            self.assertLess(self.admin.request(method, f"/api/volumes/{path}", json={**body, "day": "2026-03-04"}, headers=on("principale")).status_code, 300)
        self.assertEqual((view(ids[0])["acquired_at"], view(ids[0])["read_at"]), ("2026-03-04", "2026-03-04"))
        for day in ("2999-01-01", "2026-02-45", "hier"):  # impossible : aujourd'hui
            self.admin.post(f"/api/volumes/{ids[1]}/read", json={"read": False}, headers=on("principale"))
            self.assertLess(self.admin.post(f"/api/volumes/{ids[1]}/read", json={"read": True, "day": day}, headers=on("principale")).status_code, 300)
            self.assertEqual(view(ids[1])["read_at"], timeutil.today())

    def test_a_decision_changes_the_view_and_nothing_else(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        other = self.new_collection(self.admin, "Seconde")
        ids = {c: self.fill(c) for c in (first, other)}
        for c in (first, other):
            self.assertLess(self.admin.put(f"/api/volumes/{ids[c][0]}/personal", json={"paid_price": 7.5, "purchase_date": "2026-05-02"}, headers=on(c)).status_code, 300)
        path = "/api/ensemble/rapprochements"
        asked = self.admin.get(path).json()
        self.assertEqual((len(asked["series"]), len(asked["purchases"]), asked["purchases"][0]["amount"]), (1, 1, 7.5))
        paid = lambda: self.admin.get("/api/ensemble/stats").json()["finance"]["paid"]  # noqa: E731
        self.assertEqual(paid(), 15.0)
        for kind, found in (("series", asked["series"][0]), ("depenses", asked["purchases"][0])):
            self.assertEqual(self.admin.put(path, json={"kind": kind, "ids": found["ids"], "choice": "reunir"}).status_code, 200)
        self.assertEqual((paid(), self.owned(self.admin)["totals"]["distinct_volumes"], self.owned(self.admin)["totals"]["possessions"]), (7.5, 3, 6))
        after = self.admin.get(path).json()
        self.assertEqual((after["series"], after["purchases"], len(after["decided"]["series"]), len(after["decided"]["purchases"])), ([], [], 1, 1))
        for c in (first, other):  # chaque collection garde son registre
            self.assertEqual(self.admin.get("/api/ledger", headers=on(c)).json()["totals"]["paid"], 7.5)
        sheet = self.admin.get(f"/api/ensemble/series/{asked['series'][0]['ids'][1]}").json()
        self.assertEqual(len(sheet["holders"]), 2)
        member, _ = self.account("lea")
        self.assertEqual(member.put(path, json={"kind": "series", "ids": asked["series"][0]["ids"], "choice": "reunir"}).status_code, 404)
        self.assertEqual(self.admin.put(path, json={"kind": "series", "ids": asked["series"][0]["ids"], "choice": "oublier"}).status_code, 200)
        self.assertEqual(self.owned(self.admin)["totals"]["distinct_volumes"], 6)

    def test_a_purchase_noted_twice_can_be_withdrawn(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        volume_id = self.fill(first)[0]
        self.admin.put(f"/api/volumes/{volume_id}/personal", json={"paid_price": 7.5, "purchase_date": "2026-05-02", "note": "gardée"}, headers=on(first))
        line = self.admin.get("/api/ledger", headers=on(first)).json()["lines"][0]["id"]
        member, _ = self.account("lea")
        self.admin.put(f"/api/collections/{first}/membres/lea", json={"role": "lecteur"})
        self.assertEqual(member.post(f"/api/ledger/{line}/retirer", headers=on(first)).status_code, 403)
        self.assertEqual(self.admin.post(f"/api/ledger/{line}/retirer", headers=on(first)).status_code, 200)
        self.assertEqual(self.admin.get("/api/ledger", headers=on(first)).json()["totals"]["paid"], 0)
        with db.use(first), db.session() as connection:
            ledger.rebuild(connection)  # le montant ne revient pas
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT note FROM volume_notes").fetchone()[0], "gardée")
        self.assertEqual(self.owned(self.admin)["totals"]["possessions"], 3)

    def test_a_withdrawn_list_purchase_does_not_come_back(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        volume_id = self.fill(first)[2]
        self.admin.put(f"/api/volumes/{volume_id}/owned", json={"owned": False}, headers=on(first))
        self.assertLess(self.admin.post(f"/api/volumes/{volume_id}/buy", json={"price": 8, "purchased_at": "2026-05-02"}, headers=on(first)).status_code, 300)
        line = self.admin.get("/api/ledger", headers=on(first)).json()["lines"][0]["id"]
        self.assertEqual(self.admin.post(f"/api/ledger/{line}/retirer", headers=on(first)).status_code, 200)
        self.assertEqual(self.admin.get("/api/ledger", headers=on(first)).json()["totals"]["paid"], 0)

    def owned(self, client, **query):
        return client.get("/api/ensemble", params=query).json()

    def test_totals_follow_only_the_changed_collection(self):
        mine = self.admin.get("/api/collections").json()[0]["id"]
        other = self.new_collection(self.admin, "Seconde")
        ids = self.fill(mine)
        self.fill(other, title="Autre série", isbn="9782505000020")
        before = self.owned(self.admin)
        self.assertEqual((before["totals"]["possessions"], before["totals"]["distinct_series"]), (6, 2))
        self.assertEqual(self.admin.post(f"/api/volumes/{ids[0]}/read", json={"read": True}, headers=on(mine)).status_code, 200)
        after = self.owned(self.admin)
        self.assertEqual((after["totals"]["read"], after["each"][mine]["read"]), (1, 1))
        self.assertEqual(after["each"][other], before["each"][other])

    def test_nobody_sees_the_collection_of_someone_else(self):
        self.fill(self.admin.get("/api/collections").json()[0]["id"])
        member, _ = self.account("lea")
        self.assertEqual(self.owned(member)["totals"]["possessions"], 0)
        first = self.admin.get("/api/collections").json()[0]["id"]
        self.assertEqual(member.get("/api/ensemble/series", params={"collection": first}).status_code, 404)
        self.assertEqual(member.get("/api/ensemble/series", params={"collection": "toutes"}).status_code, 404)
        self.assertEqual([c["name"] for c in member.get("/api/personnages").json()], ["Ma collection"])
        for path in ("/api/ensemble", "/api/ensemble/series", "/api/ensemble/stats", "/api/personnages"):
            self.assertEqual(self.connect().get(path).status_code, 401, path)

    def test_a_share_counts_once_and_disappears_when_withdrawn(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        self.fill(first)
        member, member_id = self.account("lea")
        self.assertEqual(self.admin.put(f"/api/collections/{first}/membres/lea", json={"role": "contributeur"}).status_code, 200)
        shared = self.owned(member)
        self.assertEqual((len(shared["collections"]), shared["totals"]["possessions"]), (2, 3))
        self.assertEqual([c["id"] for c in self.owned(self.admin)["collections"]], [first])
        # Seulement consultée : elle sort des totaux, et la classe ne dit plus ce qui est lu.
        self.admin.put(f"/api/collections/{first}/membres/lea", json={"role": "lecteur"})
        self.assertEqual(self.owned(member)["totals"]["possessions"], 0)
        seen = next(c for c in member.get("/api/personnages").json() if c["id"] == first)
        self.assertEqual((seen["owned"], seen["read"]), (3, None))
        self.admin.delete(f"/api/collections/{first}/membres/{member_id}")
        self.assertEqual(self.owned(member)["totals"]["possessions"], 0)

    def test_archived_only_on_request_and_never_written(self):
        old = self.new_collection(self.admin, "Ancienne")
        self.fill(old)
        self.admin.post(f"/api/collections/{old}/archiver")
        self.assertEqual((self.owned(self.admin)["totals"]["possessions"], self.owned(self.admin)["archived"]), (0, 1))
        self.assertEqual(self.owned(self.admin, archives=1)["totals"]["possessions"], 3)
        self.assertEqual({c["name"]: c["archived"] for c in self.admin.get("/api/personnages").json()}["Ancienne"], True)
        self.assertEqual(self.admin.post("/api/ensemble", json={}).status_code, 405)

    def test_an_unreadable_collection_is_named_and_the_others_answer(self):
        self.fill(self.admin.get("/api/collections").json()[0]["id"])
        broken = self.new_collection(self.admin, "Abîmée")
        db.close(broken)
        with db.use(broken):
            path = db.path()
        for extra in ("-wal", "-shm"):
            path.with_name(path.name + extra).unlink(missing_ok=True)
        path.write_bytes(b"pas une base" * 200)
        found = self.owned(self.admin)
        self.assertEqual(([c["name"] for c in found["unavailable"]], found["totals"]["possessions"]), (["Abîmée"], 3))
        self.assertTrue(next(c for c in self.admin.get("/api/personnages").json() if c["id"] == broken)["unavailable"])

    def test_statistics_match_each_collection(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        other = self.new_collection(self.admin, "Seconde")
        for target, amount in ((first, 10), (other, 5)):
            ids = self.fill(target)
            self.assertLess(self.admin.post(f"/api/volumes/{ids[0]}/read", json={"read": True, "read_at": "2026-05-02"}, headers=on(target)).status_code, 300)
            self.assertLess(self.admin.post("/api/ledger", json={"kind": "achat", "amount": amount, "booked_on": "2026-05-01", "label": "Fictif"}, headers=on(target)).status_code, 300)
        found = self.admin.get("/api/ensemble/stats", params={"from": "2026-05", "to": "2026-05"}).json()
        alone = [self.admin.get("/api/stats", params={"from": "2026-05", "to": "2026-05"}, headers=on(c)).json() for c in (first, other)]
        self.assertEqual(found["finance"]["paid"], 15.0)
        self.assertEqual(found["finance"]["paid"], sum(s["finance"]["paid"] for s in alone))
        self.assertEqual(found["read_in_period"], 2)
        self.assertEqual(found["totals"]["possessions"], sum(s["overview"]["owned"] for s in alone))
        self.assertEqual(found["by_publisher"][0]["possessions"], 6)
        none = self.admin.get("/api/ensemble/stats", params={"publisher": "Personne"}).json()
        self.assertEqual((none["totals"]["possessions"], none["totals"]["read_rate"]), (0, None))
        self.assertEqual(self.admin.get("/api/ensemble/stats", params={"from": "2027-01", "to": "2026-01"}).status_code, 422)

    def test_characters_carry_what_a_class_needs(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        self.fill(first)
        library_only = self.new_collection(self.admin, "Suivis")
        with db.use(library_only):
            library.create_series(title="Suivie seulement", publisher="Éditeur fictif", released=3, owned="")
        found = {c["id"]: c for c in self.admin.get("/api/personnages").json()}
        self.assertEqual((found[first]["owned"], len(found[first]["series"]), found[first]["series"][0]["genres"]), (3, 1, []))
        self.assertEqual((found[library_only]["owned"], found[library_only]["series"]), (0, []))  # suivre n'est pas posséder

    def test_facts_are_kept_until_the_collection_changes(self):
        first = self.admin.get("/api/collections").json()[0]["id"]
        self.fill(first)
        self.assertIs(shelves.facts(first), shelves.facts(first))
        self.fill(first, title="Encore une", isbn="9782505000020")
        self.assertEqual(len(shelves.facts(first)["series"]), 2)


if __name__ == "__main__":
    unittest.main()
