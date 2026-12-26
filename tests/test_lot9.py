"""Lot 9 (audit 2026-12) : alerte prix cible, annulation, rééditions, jeton d'API personnel, migration v18.
Aucun appel réseau : Discord est simulé."""
import json
from contextlib import closing
from datetime import timedelta
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, backup, config, db, main, migrations, new_editions, notify, pricing, runtime, sync, timeutil
from tests import fixtures as fx
from tests.test_features import Base, H, Response


class Lot9(Base):
    def setUp(self):
        super().setUp()
        self.posts = []
        config.DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1/x"
        self.addCleanup(setattr, config, "DISCORD_WEBHOOK_URL", "")
        with db.session() as connection:
            connection.execute("INSERT OR REPLACE INTO connectors(id, enabled) VALUES('discord', 1)")

    def opener(self, request, timeout):
        self.posts.append(json.loads(request.data))
        return Response(b"")

    def data(self):
        return self.client.get("/api/data").json()

    def state(self, volume_id):
        return next(v for v in self.data()["volumes"] if v["id"] == volume_id)["state"]


class TargetPrice(Lot9):
    def setUp(self):
        super().setUp()
        self.client.post("/api/todos", headers=H, json={"kind": "volume", "ref_id": "v-n1", "label": "Naruto 1"})
        self.todo = self.client.get("/api/todos").json()[0]["id"]

    def target(self, value):
        self.client.put(f"/api/todos/{self.todo}/target", headers=H, json={"target_price": value})

    def price(self, amount, total=None, stock=1, days=0, shop="fnac", condition="occasion"):
        with db.session() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO prices(volume_id, shop, condition, price, total, in_stock, url, status, fetched_at) "
                "VALUES('v-n1',?,?,?,?,?,'https://s.example/p','ok',?)",
                (shop, condition, amount, total, stock, (timeutil.now() - timedelta(days=days)).isoformat()))

    def hits(self):
        with db.session() as connection:
            return pricing.target_hits(connection)

    def test_alert_once_per_target_and_label_in_the_list(self):
        self.target(5)
        self.price(4.5)
        self.assertEqual(notify.notify_targets(self.hits(), self.opener), 1)
        text = self.posts[0]["embeds"][0]["description"]
        self.assertIn("4,50 €", text)
        self.assertIn("5,00 €", text)
        self.assertEqual(notify.notify_targets(self.hits(), self.opener), 0)   # dédoublonnée
        self.target(4.6)                                                       # nouveau seuil : réarmée
        self.assertEqual(notify.notify_targets(self.hits(), self.opener), 1)
        hit = self.client.get("/api/todos").json()[0]["target_hit"]
        self.assertEqual((hit["price"], hit["name"], hit["condition"]), (4.5, "FNAC", "occasion"))

    def test_only_a_recent_available_offer_with_fees_counts(self):
        self.target(5)
        for case in ({"amount": 5.01}, {"amount": 4, "total": 6.99}, {"amount": 4, "stock": 0}, {"amount": 4, "days": 8},
                     {"amount": 4, "shop": "retiree"}, {"amount": 4, "condition": "neuf"}):
            with self.subTest(case):
                self.price(**case)
                self.assertEqual(self.hits(), {})
        self.price(5)
        self.price(4, total=4.8, shop="vinted", condition="occasion")
        self.assertEqual((self.hits()["v-n1"]["price"], self.hits()["v-n1"]["shop"]), (4.8, "vinted"))

    def test_reading_triggers_the_check_and_settings_or_failures_never_break_it(self):
        self.target(5)
        self.price(4.5)
        with mock.patch.object(notify, "post", side_effect=notify.NotifyError("refus")):
            self.assertEqual(pricing.refresh_volumes(["v-n1"])["total"], 1)
        self.client.put("/api/settings", headers=H, json={"notify_target_price": False})
        with mock.patch.object(notify, "post") as post:
            pricing.refresh_volumes(["v-n1"])
            post.assert_not_called()
        self.client.put("/api/settings", headers=H, json={"notify_target_price": True})
        with mock.patch.object(notify, "post") as post:
            pricing.refresh_volumes(["v-n1"])
            pricing.refresh_volumes(["v-n1"])
            post.assert_called_once()


class Undo(Lot9):
    def setUp(self):
        super().setUp()
        self.client.put("/api/settings", headers=H, json={"tools": [
            {"id": "autre", "name": "Autre", "url": "https://autre.example/?q={query}", "active": True}]})

    def outbox(self):
        with db.session() as connection:
            return [(r["action"], r["detail"]) for r in connection.execute("SELECT action, detail FROM outbox WHERE closed=0 ORDER BY action")]

    def local(self):
        with db.session() as connection:
            return {r["volume_id"]: (r["owned"], r["updated_at"]) for r in connection.execute("SELECT * FROM local_possessions")}

    def undo(self, response):
        r = self.client.post("/api/owned/undo", headers=H, json=response.json()["undo"])
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["restored"]

    def owned(self, volume_id, value):
        return self.client.put(f"/api/volumes/{volume_id}/owned", headers=H, json={"owned": value})

    def test_volume_owned_then_undone_leaves_no_trace(self):
        missing = next(v["id"] for v in self.data()["volumes"] if v["state"] == "manquant")
        done = self.owned(missing, True)
        self.assertEqual(self.state(missing), "possede")
        self.assertEqual(self.undo(done), 1)
        self.assertEqual((self.state(missing), self.local(), self.outbox()), ("manquant", {}, []))

    def test_removal_undone_restores_the_original_date(self):
        owned = next(v["id"] for v in self.data()["volumes"] if v["state"] == "possede")
        with db.session() as connection:
            connection.execute("INSERT INTO local_possessions VALUES(?,1,'2020-02-03T10:00:00+01:00')", (owned,))
        removed = self.owned(owned, False)
        self.assertEqual(self.state(owned), "manquant")
        self.undo(removed)
        self.assertEqual(self.local(), {owned: (1, "2020-02-03T10:00:00+01:00")})
        self.assertEqual(self.state(owned), "possede")

    def test_range_undo_keeps_earlier_choices_and_follow(self):
        with db.session() as connection:
            connection.execute("DELETE FROM follows WHERE edition_id='e-naruto'")
            ids = {r["number"]: r["id"] for r in connection.execute("SELECT id, number FROM volumes WHERE edition_id='e-naruto'")}
        self.owned(ids[1], True)
        before = self.local()
        done = self.client.post("/api/editions/e-naruto/owned-range", headers=H, json={"numbers": "1-3", "owned": True})
        self.assertEqual(done.json()["undo"]["unfollow"], "e-naruto")
        self.assertEqual(self.outbox(), [("possede", "t.1, t.1-3")])
        self.undo(done)
        self.assertEqual((self.local(), self.outbox()), (before, [("possede", "t.1")]))
        with db.session() as connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM local_follows WHERE edition_id='e-naruto'").fetchone())

    def test_undo_rejects_bad_input(self):
        for body in ({"items": []}, {"items": [{"volume_id": "v-n1", "owned": True, "at": "hier"}]}):
            self.assertEqual(self.client.post("/api/owned/undo", headers=H, json=body).status_code, 422)


class NewEditions(Lot9):
    def page(self, *editions, volumes=()):
        store = fx.series_store("s-naruto")
        for e in editions:
            store["editions"]["data"][e["id"]] = e
        for v in volumes:
            store["volumes"]["data"][v["id"]] = v
        return fx.FakeClient(series_pages={"s-naruto": store})

    def resync(self, client):
        self.assertTrue(sync.run("force", client=client, on_editions=lambda: notify.notify_new_editions(self.opener)))

    def shown(self):
        return [e["id"] for e in self.data()["new_editions"]]

    def test_first_sync_announces_nothing(self):
        self.assertEqual(self.shown(), [])
        self.resync(fx.FakeClient())
        self.assertEqual((self.shown(), self.posts), ([], []))

    def test_new_edition_is_shown_and_announced_once_then_dismissed(self):
        client = self.page(fx.edition("e-deluxe", "s-naruto", 1, title="Édition Deluxe"),
                           volumes=[fx.volume("v-dx1", "e-deluxe", 1, fx.day(40))])
        self.resync(client)
        found = self.data()["new_editions"]
        self.assertEqual([(e["id"], e["edition"], e["release_date"]) for e in found], [("e-deluxe", "Édition Deluxe", fx.day(40))])
        self.assertEqual([p["embeds"][0]["title"] for p in self.posts], ["Naruto — Édition Deluxe"])
        self.resync(client)
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.client.post("/api/new-editions/e-deluxe/dismiss", headers=H).status_code, 200)
        self.assertEqual(self.shown(), [])
        self.assertEqual(self.client.post("/api/new-editions/inconnue/dismiss", headers=H).status_code, 404)

    def test_false_positives_are_left_out(self):
        # Édition ancienne ajoutée tardivement au catalogue ; édition que l'on suit déjà.
        self.resync(self.page(fx.edition("e-vieille", "s-naruto", 1, title="France Loisirs"), fx.edition("e-suivie", "s-naruto", 1, title="Collector"),
                              volumes=[fx.volume("v-old", "e-vieille", 1, fx.day(-2000)), fx.volume("v-sui", "e-suivie", 1, fx.day(10))]))
        self.client.put("/api/editions/e-suivie/follow", headers=H, json={"following": True})
        self.assertEqual(self.shown(), [])
        # Série dont on ne possède rien.
        with db.session() as connection:
            new_editions.remember(connection, [("e-boruto", "s-boruto")])
        self.assertEqual(self.shown(), [])

    def test_series_never_read_in_full_is_ignored(self):
        with db.session() as connection:
            connection.execute("UPDATE series SET fetched_at=NULL WHERE id='s-naruto'")
            self.assertEqual(new_editions.detect(connection, [fx.edition("e-x", "s-naruto", 1)]), [])
            connection.execute("UPDATE series SET fetched_at='2026-01-01' WHERE id='s-naruto'")
            self.assertEqual(new_editions.detect(connection, [fx.edition("e-x", "s-naruto", 1)]), [("e-x", "s-naruto")])

    def test_migration_v18_keeps_data(self):
        with db.session() as connection:
            connection.execute("DROP TABLE new_editions")
            connection.execute("UPDATE meta SET value='17' WHERE key='schema_version'")
            connection.commit()
            before = migrations.inventory(connection)
            self.assertEqual(migrations.apply(connection, config.DB_PATH)["applied"], list(range(18, migrations.LATEST + 1)))
            self.assertEqual({k: v for k, v in migrations.inventory(connection).items() if k != "new_editions"}, before)
            migrations._v18(connection)
        self.assertTrue(list((config.DATA_DIR / "backups").glob("pre-migration-v17-*.db")))


class ApiToken(Lot9):
    READ = ("/api/data", "/api/todos", "/api/stats", "/api/wishlist", "/api/ledger", "/api/valuation", "/api/budget/overview",
            "/api/reading", "/api/isbn/9782505088288", "/api/volumes/v-n1/prices")

    def create(self):
        r = self.client.post("/api/account/api-token", headers=H)
        self.assertEqual(r.status_code, 201)
        return r.json()["token"]

    def outside(self, token):
        """Client sans session : seul le jeton l'identifie."""
        return TestClient(main.app, headers={"Authorization": f"Bearer {token}"})

    def test_reads_the_listed_addresses_only(self):
        script = self.outside(self.create())
        for path in self.READ:
            self.assertEqual(script.get(path).status_code, 200, path)
        modules = [main.app, *(m.router for m in vars(main).values() if hasattr(m, "router") and hasattr(m, "__file__"))]
        opened = {route.path for m in modules for route in m.routes
                  if "GET" in (getattr(route, "methods", None) or ()) and auth.TOKEN_PATHS.fullmatch(route.path)}
        self.assertEqual(len(opened), len(self.READ))   # aucune autre route ouverte par le motif
        for path in ("/api/status", "/api/gift", "/api/preferences", "/api/isbn/9782505088288/identify", "/api/data/", "/api/backup/personal"):
            self.assertIn(script.get(path, follow_redirects=False).status_code, (307, 403, 404), path)

    def test_never_writes_even_with_the_csrf_header(self):
        script = self.outside(self.create())
        calls = [("PUT", "/api/volumes/v-n1/owned", {"owned": False}), ("POST", "/api/todos", {"label": "x"}),
                 ("POST", "/api/volumes/v-n1/prices", {}), ("POST", "/api/account/api-token", {}), ("DELETE", "/api/account/api-token", None)]
        for method, path, body in calls:
            self.assertEqual(script.request(method, path, headers=H, json=body).status_code, 403, path)

    def test_replaced_revoked_and_invalid_tokens_are_refused(self):
        first = self.create()
        second = self.create()
        self.assertEqual(self.outside(first).get("/api/stats").status_code, 401)
        self.assertEqual(self.outside(second).get("/api/stats").status_code, 200)
        for bad in ("", "mt_faux", second + "x", "é"):
            headers = {"Authorization": f"Bearer {bad}".encode()}
            self.assertEqual(TestClient(main.app).get("/api/stats", headers=headers).status_code, 401, bad)
        self.client.delete("/api/account/api-token", headers=H)
        self.assertEqual(self.outside(second).get("/api/stats").status_code, 401)
        self.assertIsNone(self.client.get("/api/status").json()["account"]["api_token_created"])

    def test_token_is_never_stored_nor_copied(self):
        token = self.create()
        self.assertIn("api_token", runtime.SECRET_KEYS)
        self.assertTrue(self.client.get("/api/status").json()["account"]["api_token_created"])
        self.assertNotIn(token.encode(), backup.sqlite_bytes(True))
        target = config.DATA_DIR / "copie.db"
        target.write_bytes(backup.sqlite_bytes(False))
        import sqlite3
        with closing(sqlite3.connect(target)) as copy:
            self.assertIsNone(copy.execute("SELECT value FROM meta WHERE key='api_token'").fetchone())
