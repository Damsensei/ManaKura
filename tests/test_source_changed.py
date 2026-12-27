"""Source connectée devenue illisible : arrêt immédiat, données protégées, continuité sans elle. Pages fictives, aucun réseau."""
import contextlib
import copy
import io
import json
import unittest
from datetime import timedelta
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, catalog, config, connectors, creators, db, diagnostics, library, main, mangacollec, notify, scheduler, sync, timeutil
from tests import fixtures as fx
from tests.test_core import DatabaseCase

H = {"X-Requested-With": "fetch"}
EMPTY_SHELL = '<!doctype html><html><head><title>Collection</title><script type="module" src="/assets/app.js"></script></head><body><div id="root"></div></body></html>'


class Site:
    """Remplace urlopen : `pages` = {début de chemin: store ou HTML}."""

    def __init__(self, **pages):
        self.pages, self.calls = pages, []

    def __call__(self, request, timeout=None):
        path = request.full_url.removeprefix(config.MANGACOLLEC_BASE)
        self.calls.append(path)
        kind = path.split("/")[1]
        page = self.pages.get(kind, EMPTY_SHELL)
        page = page(path.split("/")[2]) if callable(page) else page
        return contextlib.closing(io.BytesIO((page if isinstance(page, str) else fx.page(page)).encode()))


def working(collection=None):
    return Site(user=collection or fx.collection_store(), series=fx.series_store, authors=lambda _: fx.author_store())


class SourceCase(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.now = timeutil.now()
        self.enterContext(mock.patch.object(timeutil, "now", lambda: self.now))
        self.enterContext(mock.patch.object(config, "SYNC_DELAY_SECONDS", 0))
        self.told = self.enterContext(mock.patch.object(notify, "notify_source_changed"))

    def read(self, site, mode="complet", **options):
        """Une synchronisation par le vrai client. → erreur affichée, ou None."""
        with mock.patch("urllib.request.urlopen", site):
            self.assertTrue(sync.run(mode, **options))
        return sync.state["error"]

    def lists(self):
        with db.session() as connection:
            return {t: {r[0] for r in connection.execute(f"SELECT * FROM {t}")} for t in ("possessions", "follows", "box_possessions")}

    def rows(self, sql):
        with db.session() as connection:
            return [tuple(r) for r in connection.execute(sql)]


class ChangedTests(SourceCase):
    def test_message_is_plain_and_the_cause_stays_in_the_diagnostic(self):
        self.assertIsNone(self.read(working()))
        before = self.payload()["volumes"]
        error = self.read(Site())
        self.assertIn("collection est intacte", error)
        self.assertIn("nouveaux tomes", error)
        for word in ("DATA_STORE", "publicCollection", "tester"):
            self.assertNotIn(word, error)
            self.assertNotIn(word, self.rows("SELECT detail FROM sync_log ORDER BY id DESC LIMIT 1")[0][0])
        self.assertIn("DATA_STORE absent", "".join(str(x) for x in diagnostics.build().values()))
        self.assertEqual(self.payload()["volumes"], before)

    def test_a_missing_profile_or_a_failure_is_not_a_change(self):
        store = fx.collection_store()
        store["publicCollection"] = {}
        self.assertIn("introuvable", self.read(Site(user=store)))
        self.assertIn("HTTP", self.read(mock.Mock(side_effect=mangacollec.urllib.error.HTTPError("x", 503, "", {}, None))))
        self.assertIn("coupé", self.read(mock.Mock(side_effect=ConnectionResetError("coupé"))))
        self.assertIsNone(mangacollec.changed())
        self.told.assert_not_called()

    def test_first_unreadable_page_stops_everything(self):
        self.assertIsNone(self.read(working()))
        site = Site(user=fx.collection_store())  # la collection se lit, plus les séries
        self.read(site, "force")
        self.assertEqual([c.split("/")[1] for c in site.calls], ["user", "series"])
        config.MANGACOLLEC_USER = ""  # sans pseudo : seules les séries suivies ici seraient demandées, une par une
        with db.session() as connection:
            connection.execute("DELETE FROM meta WHERE key='user'")
        connectors.set_enabled("mangacollec", True)
        library.adopt_mangacollec()
        site = Site()
        self.assertIn("a changé ses pages", self.read(site, "force"))
        self.assertEqual(len(site.calls), 1)

    def test_one_automatic_try_a_day_one_notice_and_normal_recovery(self):
        self.assertIsNone(self.read(working()))
        site = Site()
        self.read(site, auto=True)
        self.read(site, auto=True)
        with mock.patch("urllib.request.urlopen", site):
            self.assertEqual(creators._fetch_all(["mangacollec:a-1", "mangacollec:a-2"], auto=True)[0]["source"], "MangaCollec")
        self.assertEqual(len(site.calls), 1)
        self.read(site)  # à la demande : toujours possible
        self.assertEqual(len(site.calls), 2)
        since = mangacollec.changed()["since"]
        self.now += timedelta(days=1)
        self.read(site, auto=True)
        self.assertEqual((len(site.calls), mangacollec.changed()["since"]), (3, since))
        self.told.assert_called_once()
        self.now += timedelta(days=1)
        self.assertIsNone(self.read(working(), auto=True))
        self.assertIsNone(mangacollec.changed())
        self.assertEqual(self.rows("SELECT status FROM sync_log ORDER BY id DESC LIMIT 1"), [("ok",)])

    def test_scheduler_never_repeats_a_failed_first_reading(self):
        site = Site()
        with mock.patch("urllib.request.urlopen", site), mock.patch.object(scheduler, "enrich"), mock.patch.object(scheduler, "bnf"), \
                mock.patch.object(scheduler, "price_watch"), mock.patch.object(scheduler.notify, "notify_releases", return_value=0):
            for _ in range(5):
                scheduler._tick()
            self.assertEqual(len(site.calls), 1)
            self.now += timedelta(days=1)
            scheduler._tick()
        self.assertEqual(len(site.calls), 2)

    def test_same_shape_error_each_day_is_told_once(self):
        store = fx.collection_store()
        store["publicCollection"]["tester"][0][1] = {"nouvelle": "forme"}
        for _ in range(3):
            self.assertIn("a changé ses pages", self.read(Site(user=store), auto=True))
            self.now += timedelta(days=1)
        self.told.assert_called_once()


class ProtectionTests(SourceCase):
    def big(self, count=40, boxes=8):
        store = fx.collection_store()
        lists = store["publicCollection"]["tester"]
        lists[0][1] = [{"volume_id": f"v-{i}", "created_at": "2026-01-01"} for i in range(count)]
        lists[1][1] = [{"box_id": f"b-{i}", "created_at": "2026-01-01"} for i in range(boxes)]
        return store

    def test_empty_missing_or_unexpected_lists_erase_nothing(self):
        self.assertIsNone(self.read(working(self.big())))
        before, known = self.lists(), self.rows("SELECT * FROM volumes ORDER BY id")
        cases = {}
        for name, change in {
            "possessions vides": lambda s, p: p[0].__setitem__(1, []), "tout vide": lambda s, p: p.__setitem__(slice(None), [[[], []], [[], []]]),
            "suivis vides": lambda s, p: p[0].__setitem__(0, []), "coffrets vides": lambda s, p: p[1].__setitem__(1, []),
            "forme de la collection": lambda s, p: s["publicCollection"].__setitem__("tester", {"volumes": 3}),
            "collection absente": lambda s, p: s.pop("publicCollection"), "possessions en texte": lambda s, p: p[0].__setitem__(1, "x"),
            "identifiant numérique": lambda s, p: p[0].__setitem__(1, [{"volume_id": 5}]), "tomes en liste": lambda s, p: s["volumes"].__setitem__("data", [1]),
            "tome sans identifiant": lambda s, p: s["volumes"].__setitem__("data", {"x": {"title": "?"}}),
            "titre en objet": lambda s, p: s["series"]["data"]["s-naruto"].__setitem__("title", {"fr": "Naruto"}),
        }.items():
            cases[name] = copy.deepcopy(self.big())
            change(cases[name], cases[name]["publicCollection"].get("tester"))
        for name, store in cases.items():
            with self.subTest(name):
                self.assertIsNotNone(self.read(Site(user=store, series=fx.series_store, authors=lambda _: fx.author_store())))
                self.assertEqual((self.lists(), self.rows("SELECT * FROM volumes ORDER BY id")), (before, known))

    def test_absent_box_list_keeps_the_boxes(self):
        self.read(working(self.big()))
        store = self.big()
        del store["publicCollection"]["tester"][1:]
        self.assertIsNone(self.read(working(store)))
        self.assertEqual(len(self.lists()["box_possessions"]), 8)

    def test_strong_drop_waits_for_a_confirmation(self):
        self.read(working(self.big()))
        self.assertIsNone(self.read(working(self.big(35))))  # quelques ventes : rien à confirmer
        self.assertIsNotNone(self.read(working(self.big(10)), accept=True))  # accord donné avant d'avoir vu la baisse
        self.assertIn("10 au lieu de 35", sync.state["error"])
        self.assertEqual(len(self.lists()["possessions"]), 35)
        self.assertIsNotNone(self.read(working(self.big(0)), accept=True))  # pire que ce qui a été montré
        self.assertEqual(len(self.lists()["possessions"]), 35)
        self.assertIsNotNone(self.read(working(self.big(10))))
        self.assertIsNone(self.read(working(self.big(10)), accept=True))
        self.assertEqual(len(self.lists()["possessions"]), 10)
        self.assertEqual(len(list((config.DATA_DIR / "backups").glob("pre-source*"))), 1)
        with db.session() as connection:
            self.assertIsNone(sync.shrunk(connection))

    def copies(self):
        return len(list((config.DATA_DIR / "backups").glob("pre-source*")))

    def test_small_collection_and_small_losses(self):
        self.read(working(self.big(5, 0)))
        self.assertIsNotNone(self.read(working(self.big(1, 0))))
        self.assertEqual((len(self.lists()["possessions"]), self.copies()), (5, 0))
        self.assertIsNone(self.read(working(self.big(3, 0))))  # deux tomes : une vente, rien à demander ni à copier
        self.assertEqual(self.copies(), 0)
        self.read(working(self.big(20, 0)))
        self.assertIsNone(self.read(working(self.big(17, 0))))
        self.assertEqual(self.copies(), 1)

    def test_slow_erosion_is_asked_against_the_accepted_level(self):
        self.read(working(self.big(100)))
        self.assertIsNone(self.read(working(self.big(76))))
        self.assertIn("57 au lieu de 100", self.read(working(self.big(57))))
        self.assertEqual(len(self.lists()["possessions"]), 76)
        self.assertIsNone(self.read(working(self.big(57)), accept=True))
        self.assertIsNone(self.read(working(self.big(50))))  # nouveau niveau : 57
        with db.session() as connection:  # liste changée autrement (échange, restauration) : le niveau repart d'elle
            connection.execute("DELETE FROM possessions WHERE volume_id NOT IN ('v-1', 'v-2', 'v-3', 'v-4', 'v-5', 'v-6')")
        self.assertIsNone(self.read(working(self.big(7))))

    def test_name_returned_by_the_site_does_not_lift_the_protection(self):
        def renamed(count):
            store = self.big(count)
            store["publicUser"] = {"tester": {"username": "Nouveau-Nom"}}
            return store
        for _ in range(2):
            self.assertIsNone(self.read(working(renamed(40))))
        self.assertIsNotNone(self.read(working(renamed(3))))
        with db.session() as connection:  # collection lue par une version antérieure : pseudo demandé pas encore mémorisé
            connection.execute("DELETE FROM meta WHERE key=?", (sync.LEVEL,))
        self.assertIsNotNone(self.read(working(renamed(3))))
        self.assertEqual(len(self.lists()["possessions"]), 40)

    def test_another_profile_replaces_but_never_with_nothing(self):
        self.read(working(self.big()))
        for size, expected in ((0, 40), (3, 3)):
            store = self.big(size)
            store["publicCollection"]["autre"] = store["publicCollection"].pop("tester")
            store["publicUser"] = {"autre": {"username": "autre"}}
            with mock.patch.object(sync.runtime, "mangacollec_user", return_value="autre"):
                self.assertEqual(self.read(working(store)) is None, size == 3)
            self.assertEqual(len(self.lists()["possessions"]), expected)

    def test_partial_page_never_blanks_a_known_field(self):
        self.read(working())
        tables = ("types", "kinds", "publishers", "authors", "jobs", "tasks", "series", "editions", "volumes")
        before = {t: self.rows(f"SELECT * FROM {t} ORDER BY id") for t in tables}

        def bare(store):
            store = copy.deepcopy(store)
            for table in tables:
                for number, row in enumerate(((store.get(table) or {}).get("data") or {}).values()):
                    for key in set(row) - {"id"}:
                        row[key] = "" if number % 2 else None
            return store
        self.assertIsNone(self.read(Site(user=bare(fx.collection_store()), series=lambda s: bare(fx.series_store(s)), authors=lambda _: bare(fx.author_store())), "force"))
        for table in ("series", "authors"):  # seule la date de lecture bouge
            before[table] = [r[:3] for r in before[table]]
        after = {t: self.rows(f"SELECT * FROM {t} ORDER BY id") for t in tables}
        after.update({t: [r[:3] for r in after[t]] for t in ("series", "authors")})
        self.assertEqual(after, before)
        changed = copy.deepcopy(fx.collection_store())  # les tomes de fx sont partagés par tous les tests
        changed["volumes"]["data"]["v-o3"]["release_date"] = fx.day(60)
        self.read(working(changed), "rapide")
        self.assertEqual(self.rows("SELECT release_date FROM volumes WHERE id='v-o3'"), [(fx.day(60),)])


class ContinuityTests(SourceCase):
    """La réponse à « puis-je me passer de cette source ? », vérifiée."""

    def setUp(self):
        super().setUp()
        self.read(working())
        with db.session() as connection:  # choix faits ici : un tome retiré, une édition abandonnée
            connection.execute("INSERT INTO local_possessions VALUES('v-n3',0,'2026')")
            connection.execute("INSERT INTO local_follows VALUES('e-ongoing',0,'2026')")
        self.read(Site())

    def effective(self):
        with db.session() as connection:
            cat = catalog.Catalog(connection)
            return dict(cat.possessions), dict(cat.follows), dict(cat.box_possessions), sorted(cat.collection_editions)

    def test_adopting_then_disabling_keeps_everything_and_is_reversible(self):
        before = self.effective()
        self.assertTrue(before[0] and before[1] and before[2])
        connectors.set_enabled("mangacollec", False)  # sans adopter : tout ce qui venait de la source disparaît…
        self.assertEqual((self.effective()[0], self.effective()[2]), ({}, {}))
        connectors.set_enabled("mangacollec", True)   # … et revient, sans aucune lecture
        self.assertEqual(self.effective(), before)
        library.adopt_mangacollec()
        self.assertEqual(self.effective(), before)
        connectors.set_enabled("mangacollec", False)
        self.assertEqual(self.effective(), before)
        connectors.set_enabled("mangacollec", True)
        self.assertEqual(self.effective(), before)
        self.assertIsNone(self.read(working()))  # la source revient : les choix faits ici restent
        self.assertEqual(self.effective(), before)

    def test_the_application_works_while_the_source_is_unreadable(self):
        self.enterContext(mock.patch.multiple(config, ADMIN_HASH=auth.hash_password("motdepasse"), SESSION_SECRET="z" * 40, COOKIE_SECURE=False))
        auth._failures.clear()
        client = TestClient(main.app, headers=H)
        self.assertEqual(client.post("/api/login", json={"username": "admin", "password": "motdepasse"}).status_code, 200)
        site = Site()
        with mock.patch("urllib.request.urlopen", site):
            status = client.get("/api/status").json()
            self.assertTrue(status["source_changed"])
            shown = client.get("/api/sources").json()["mangacollec"]
            self.assertEqual(set(shown["changed"]), {"since", "tried"})
            self.assertNotIn("DATA_STORE", json.dumps([status, shown, client.get("/api/connectors").json()]))
            self.assertEqual(client.put("/api/catalog/volume/v-o3", json={"field": "release_date", "value": "2027-03-01"}).status_code, 200)
            made = client.post("/api/local/series/create", json={"title": "Série maison", "released": 3, "owned": "1-2"})
            self.assertEqual(made.status_code, 201, made.text)
            self.assertEqual(site.calls, [])
            link = client.post("/api/local/series", json={"reference": "https://www.mangacollec.com/series/" + "0" * 8 + "-0000-0000-0000-" + "0" * 12})
        self.assertEqual((link.status_code, "à la main" in link.json()["detail"], "DATA_STORE" in link.text), (502, True, False))
        volumes = {v["id"]: v for v in client.get("/api/data").json()["volumes"]}
        self.assertEqual(volumes["v-o3"]["release_date"], "2027-03-01")
        self.assertEqual(volumes["v-n1"]["state"], "possede")


if __name__ == "__main__":
    unittest.main()
