"""Créateurs : fiche, homonymes, suivi par compte, alertes, et droits des routes d'échange (sans réseau)."""
import json
import unittest
from unittest import mock

from app import connectors, creators, db, notify, registry, sync
from tests import fixtures as fx
from tests.test_access import AccessBase, on

KEY = "mangacollec:a-kishi"


class Page:
    """Page créateur factice : œuvres [(id, titre)] ; compte les appels."""

    def __init__(self, author, *works, job="Auteur"):
        self.author_id, self.works, self.job, self.calls = author, list(works), job, 0

    def accepted(self):
        pass

    def author(self, author_id):
        self.calls += 1
        if self.works is None:
            raise creators.mangacollec.SourceError("panne simulée")
        return {"authors": fx.table({"id": author_id, "name": "Kishimoto" if author_id == "a-kishi" else "Autre", "first_name": "M."}),
                "jobs": fx.table({"id": "j", "title": self.job}), "types": fx.table({"id": "t", "title": "Manga"}),
                "series": fx.table(*({"id": i, "title": t, "type_id": "t"} for i, t in self.works)),
                "tasks": fx.table(*({"id": "k" + i, "author_id": author_id, "series_id": i, "job_id": "j"} for i, _ in self.works))}


class CreatorCase(AccessBase):
    def setUp(self):
        super().setUp()
        creators._send_after.clear()
        network = mock.patch("urllib.request.urlopen", side_effect=AssertionError("aucun réseau dans les tests"))
        network.start()
        self.addCleanup(network.stop)
        self.me = registry.OWNER
        with db.session() as connection:
            sync.store_catalog(connection, fx.author_store())
        connectors.set_enabled("mangacollec", True)
        connectors.set_enabled("anilist", False)

    def forget_checks(self):
        """Comme si un jour avait passé."""
        with registry.session() as c:
            c.execute("DELETE FROM meta WHERE key LIKE 'createur-essai:%'")
            for row in c.execute("SELECT key, value FROM meta WHERE key LIKE 'createur:%'").fetchall():
                c.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps({**json.loads(row["value"]), "checked_at": "2000"}), row["key"]))

    def alerts(self, user=None):
        return [(a["title"], a["creators"]) for a in creators.overview(user or self.me)["alerts"]]


class FollowTests(CreatorCase):
    def test_first_follow_is_silent_then_one_alert(self):
        page = Page("a-kishi", ("s1", "Ancienne"))
        self.assertEqual(creators.follow(self.me, KEY, client=page)["errors"], [])
        creators.tick(client=page)
        self.assertEqual((self.alerts(), page.calls), ([], 1))  # page encore à jour : pas relue
        page.works.append(("s2", "Nouvelle"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual(self.alerts(), [("Nouvelle", ["Masashi Kishimoto"])])
        creators.mark_read(self.me)
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual(len(self.alerts()), 1)
        self.assertEqual(creators.overview(self.me)["unread"], 0)
        with db.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM todos").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM series WHERE id='s2'").fetchone()[0], 0)

    def test_work_of_two_followed_creators_alerts_once(self):
        with db.session() as c:
            c.execute("INSERT INTO authors(id, name) VALUES('a-autre','Autre')")
        page = Page("x", ("s1", "Ancienne"))
        creators.follow(self.me, KEY, client=page)
        creators.follow(self.me, "mangacollec:a-autre", client=page)
        page.works.append(("s2", "Commune"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual(len(self.alerts()), 1)
        self.assertEqual(sorted(self.alerts()[0][1]), ["Autre", "Masashi Kishimoto"])

    def test_source_down_at_first_follow_does_not_announce_the_past(self):
        page = Page("a-kishi")
        page.works = None
        self.assertEqual(len(creators.follow(self.me, KEY, client=page)["errors"]), 1)
        page.works = [("s1", "Ancienne")]
        creators.tick(client=page)
        self.assertEqual(self.alerts(), [])
        page.works.append(("s2", "Nouvelle"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual([t for t, _ in self.alerts()], ["Nouvelle"])

    def test_disabled_connector_means_no_call(self):
        connectors.set_enabled("mangacollec", False)
        page = Page("a-kishi", ("s1", "Ancienne"))
        found = creators.follow(self.me, KEY, client=page)
        self.assertIn("désactivé", found["errors"][0]["message"])
        creators.tick(client=page)
        self.assertEqual(page.calls, 0)

    def test_filters(self):
        page = Page("a-kishi", ("s1", "Ancienne"), job="Dessin")
        creators.follow(self.me, KEY, roles=["Scénario"], client=page)
        page.works.append(("s2", "Dessinée"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual(self.alerts(), [])
        creators.follow(self.me, KEY, roles=["dessin"], languages=["fr"], client=page)
        page.works.append(("s3", "Autre dessinée"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertIn("Autre dessinée", [t for t, _ in self.alerts()])

    def test_two_accounts_are_independent(self):
        other, other_id = self.account("lea")
        page = Page("a-kishi", ("s1", "Ancienne"))
        creators.follow(self.me, KEY, client=page)
        self.assertEqual(other.get("/api/createurs").json()["follows"], [])
        self.assertEqual(other.get(f"/api/createurs/fiche/{KEY}").status_code, 200)  # page publique déjà lue
        self.assertEqual(other.get("/api/createurs/fiche/local:inconnu").status_code, 404)
        self.assertEqual(other.delete(f"/api/createurs/fiche/{KEY}/suivi").status_code, 404)
        self.assertEqual([c for w in other.get(f"/api/createurs/fiche/{KEY}").json()["works"] for c in w["collections"]], [])

    def test_discord_of_the_follower_only(self):
        """Une collection partagée avec moi a un Discord : il ne reçoit jamais mes alertes."""
        other, other_id = self.account("lea")
        self.admin.put(f"/api/collections/{db.DEFAULT}/membres/{other_id}", json={"role": "contributeur"})
        theirs = next(c["id"] for c in registry.visible(other_id) if c["role"] == "proprietaire")
        with db.use(theirs):
            connectors.set_enabled("mangacollec", True)
        page = Page("a-kishi", ("s1", "Ancienne"))
        creators.follow(other_id, KEY, client=page)
        page.works.append(("s2", "Nouvelle"))
        self.forget_checks()
        sent = []
        with mock.patch("app.runtime.discord_webhook", lambda: "https://discord.invalid" if db.COLLECTION.get() == db.DEFAULT else ""), \
                mock.patch.object(connectors, "is_enabled", lambda *_: True), \
                mock.patch.object(notify, "post", lambda *a, **k: sent.append(db.COLLECTION.get())):
            creators.tick(client=page)
            self.assertEqual((sent, len(self.alerts(other_id))), ([], 1))
            creators.follow(self.me, KEY, client=page)
            page.works.append(("s3", "Encore"))
            self.forget_checks()
            creators.tick(client=page)
        self.assertEqual(sent, [db.DEFAULT])


class SheetTests(CreatorCase):
    def test_roles_collections_and_homonyms(self):
        with db.session() as c:
            c.execute("INSERT INTO authors(id, name, first_name) VALUES('local-homonyme','Kishimoto',?)",
                      (c.execute("SELECT first_name FROM authors WHERE id='a-kishi'").fetchone()[0],))
            c.execute("INSERT INTO tasks VALUES('t9','s-naruto','a-kishi','j-orig')")
            c.execute("INSERT INTO local_follows SELECT id, 1, 'x' FROM editions WHERE series_id='s-naruto'")
        sheet = creators.sheet(self.me, KEY)
        naruto = next(w for w in sheet["works"] if w["key"] == "mangacollec:s-naruto")
        self.assertEqual(len(naruto["roles"]), 2)
        self.assertEqual([c["id"] for c in naruto["collections"]], [db.DEFAULT])
        self.assertEqual([p["key"] for p in sheet["same_name"]], ["local:local-homonyme"])
        self.assertEqual(creators.sheet(self.me, "local:local-homonyme")["works"], [])
        self.assertIsNone(sheet["checked_at"])
        # Relier est une décision explicite : les deux fiches n'en font alors plus qu'une.
        creators.follow(self.me, KEY, linked=["local:local-homonyme"], client=Page("a-kishi"))
        self.assertEqual(creators.sheet(self.me, "local:local-homonyme")["key"], KEY)
        self.assertEqual(creators.sheet(self.me, KEY)["same_name"], [])

    def test_anilist_page(self):
        connectors.set_enabled("anilist", True)
        answer = {"data": {"Staff": {"id": 7, "siteUrl": "https://anilist.co/staff/7", "name": {"full": "Nom Fictif", "native": "名", "alternative": ["Alias"]},
                  "staffMedia": {"pageInfo": {"hasNextPage": True}, "edges": [
                      {"staffRole": "Story & Art", "node": {"id": 5, "siteUrl": "https://anilist.co/manga/5", "format": "MANGA", "countryOfOrigin": "JP",
                       "title": {"romaji": "Titre"}, "startDate": {"year": 2024, "month": 3, "day": None}}}]}}}}
        with registry.session() as c:
            c.execute("INSERT INTO meta VALUES('createur:anilist:7', ?)", (json.dumps({"name": "Nom Fictif"}),))
        with mock.patch.object(creators.enrich, "_http_json", return_value=answer):
            sheet = creators.refresh(self.me, "anilist:7")
        self.assertEqual((sheet["aliases"], sheet["sources"][0]["more"]), (["名", "Alias"], True))
        self.assertEqual({k: sheet["works"][0][k] for k in ("released_on", "language", "kind", "roles")},
                         {"released_on": "2024-03", "language": "ja", "kind": "Manga", "roles": ["Story & Art"]})

    def test_search_and_casting_give_keys(self):
        self.assertEqual([p["key"] for p in self.admin.get("/api/createurs/recherche?q=kishi").json()], [KEY])
        cast = self.admin.get("/api/series/s-naruto/casting").json()
        self.assertEqual(cast["authors"][0]["key"], KEY)
        self.assertEqual(creators.staff_key("https://anilist.co/staff/123/Nom"), "anilist:123")


class DamagedCollectionTests(CreatorCase):
    def test_a_damaged_collection_does_not_stop_the_follow(self):
        broken = self.new_collection(self.admin, "Abîmée")
        self.addCleanup(registry.damaged.clear)
        page = Page("a-kishi", ("s1", "Ancienne"))
        creators.follow(self.me, KEY, client=page)
        db.close(broken)
        for suffix in ("-wal", "-shm"):
            db.path(broken).with_name(db.path(broken).name + suffix).unlink(missing_ok=True)
        db.path(broken).write_bytes(b"ceci n'est pas une base" * 200)
        page.works.append(("s2", "Nouvelle"))
        self.forget_checks()
        creators.tick(client=page)
        self.assertEqual([title for title, _ in self.alerts()], ["Nouvelle"])
        self.assertTrue(creators.search(self.me, "kishimoto"))
        self.assertEqual(self.admin.get(f"/api/createurs/fiche/{KEY}").status_code, 200)


class RightsTests(CreatorCase):
    def setUp(self):
        super().setUp()
        self.reader, self.reader_id = self.account("lea")
        self.shared = self.new_collection(self.admin, "Partagée")
        self.fill(self.shared)
        self.admin.put(f"/api/collections/{self.shared}/membres/{self.reader_id}", json={"role": "lecteur"})
        with db.use(self.shared), db.session() as c:
            sync.store_catalog(c, fx.author_store())

    def changes(self):
        with db.use(self.shared), db.session() as c:
            return c.total_changes

    def test_reader_follows_without_touching_the_collection(self):
        before = self.changes()
        done = self.reader.put(f"/api/createurs/fiche/{KEY}/suivi", json={}, headers=on(self.shared))
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(len(done.json()["errors"]), 1)  # connecteurs muets pour un lecteur
        self.assertEqual(self.reader.post("/api/createurs/alertes/lues", json={}, headers=on(self.shared)).status_code, 200)
        self.assertEqual(self.reader.post(f"/api/createurs/fiche/{KEY}/actualiser", headers=on(self.shared)).status_code, 403)
        self.assertEqual(self.changes(), before)
        with registry.session() as c:
            self.assertEqual([r[0] for r in c.execute("SELECT user_id FROM creator_follows")], [self.reader_id])

    def test_reader_can_neither_import_nor_undo(self):
        content = "Série;Tome\nAlpha;1\n".encode()
        opened = self.admin.post("/api/transfert/import", content=content, headers=on(self.shared)).json()
        base = f"/api/transfert/import/{opened['token']}"
        self.assertEqual(self.reader.post("/api/transfert/import", content=content, headers=on(self.shared)).status_code, 403)
        self.assertEqual(self.reader.post(base + "/apercu", json={}, headers=on(self.shared)).status_code, 403)
        self.assertEqual(self.admin.post(base + "/apercu", json={}, headers=on(self.shared)).status_code, 200)
        self.assertEqual(self.reader.post(base + "/confirmer", json={}, headers=on(self.shared)).status_code, 403)
        done = self.admin.post(base + "/confirmer", json={}, headers=on(self.shared)).json()
        self.assertEqual(self.reader.post(f"/api/transfert/annuler/{done['import_id']}", headers=on(self.shared)).status_code, 403)
        self.assertEqual(self.reader.get("/api/transfert/export.csv", headers=on(self.shared)).status_code, 200)
        self.assertEqual(self.admin.post(f"/api/transfert/annuler/{done['import_id']}", headers=on(self.shared)).status_code, 200)

    def test_token_of_another_collection_is_refused(self):
        opened = self.admin.post("/api/transfert/import", content="Série;Tome\nAlpha;1\n".encode(), headers=on(self.shared)).json()
        base = f"/api/transfert/import/{opened['token']}"
        self.assertEqual(self.admin.post(base + "/apercu", json={}, headers=on(self.shared)).status_code, 200)
        for path in ("/apercu", "/confirmer"):
            self.assertEqual(self.admin.post(base + path, json={}, headers=on(db.DEFAULT)).status_code, 409)
        self.assertEqual(self.admin.delete(base, headers=on(db.DEFAULT)).status_code, 409)
        with db.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM series WHERE title='Alpha'").fetchone()[0], 0)
        self.assertEqual(self.admin.post("/api/transfert/import/inconnu/apercu", json={}).status_code, 410)

    def test_too_big_file(self):
        with mock.patch("app.transfer_csv.MAX_MB", 0):
            self.assertEqual(self.admin.post("/api/transfert/import", content=b"abc").status_code, 413)


if __name__ == "__main__":
    unittest.main()
