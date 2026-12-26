"""Prix « à partir de », alertes occasion, surveillance des prix et eBay (API officielle).
Aucun appel réseau : boutiques, eBay et Discord sont simulés."""
import json
from datetime import timedelta
from unittest import mock

from app import catalog as catalog_module, config, db, ebay, jobs, migrations, net, notify, price_watch, pricing, runtime, timeutil
from tests.test_features import Base, H


def item(title, price, shipping=None, currency="EUR", url="https://www.ebay.fr/itm/1?hash=x"):
    row = {"title": title, "price": {"value": str(price), "currency": currency}, "itemWebUrl": url, "seller": {"username": "quelquun"}}
    if shipping is not None:
        row["shippingOptions"] = [{"shippingCost": {"value": str(shipping), "currency": currency}}]
    return row


class PriceBase(Base):
    def setUp(self):
        super().setUp()
        with db.session() as connection:
            connection.executemany("INSERT OR REPLACE INTO connectors(id, enabled) VALUES(?, 1)", [("shops",), ("ebay",)])
        self.addCleanup(ebay._token.update, {"for": None, "value": None, "until": 0})

    def price(self, amount, shop="vinted", condition="occasion", volume="v-n1", total=None, days=0, stock=1, url="https://s.example/p", status="ok"):
        with db.session() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO prices(volume_id, shop, condition, price, total, in_stock, url, status, fetched_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (volume, shop, condition, amount, total, stock, url, status, (timeutil.now() - timedelta(days=days)).isoformat()))

    def buy_later(self, volume="v-n1", target=None):
        self.client.post("/api/todos", headers=H, json={"kind": "volume", "ref_id": volume, "label": volume})
        todo = next(t["id"] for t in self.client.get("/api/todos").json() if t["ref_id"] == volume)
        if target:
            self.assertEqual(self.client.put(f"/api/todos/{todo}/target", headers=H, json={"target_price": target}).status_code, 200)
        return todo

    def settings(self, **values):
        r = self.client.put("/api/settings", headers=H, json=values)
        self.assertEqual(r.status_code, 200, r.text)

    def keys(self):
        r = self.client.put("/api/account/integrations", headers=H, json={"ebay_client_id": "App-1", "ebay_client_secret": "PRD-secret-1"})
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def candidates(self):
        with db.session() as connection:
            return price_watch.candidates(connection, catalog_module.Catalog(connection))

    def unowned_series(self):
        """Une série sans aucun tome possédé, avec ses tomes parus."""
        with db.session() as connection:
            cat = catalog_module.Catalog(connection)
            today = timeutil.today()
            for series_id in cat.series:
                volumes = [v["id"] for e in cat.editions_by_series.get(series_id, []) for v in cat.volumes_by_edition.get(e["id"], [])
                           if v["release_date"] and v["release_date"] <= today and not v["not_sold"]]
                if volumes and not cat.owned_by_series.get(series_id):
                    return series_id, volumes
        made = self.client.post("/api/local/series/create", headers=H, json={"title": "Envie Test", "publisher": "Fictif", "released": 2, "total": 2, "owned": ""}).json()
        data = self.client.get("/api/data").json()
        series_id = next(e["series_id"] for e in data["editions"] if e["id"] == made["edition_id"])
        return series_id, [v["id"] for v in data["volumes"] if v["edition_id"] == made["edition_id"]]


class BestOffers(PriceBase):
    def best(self):
        return self.client.get("/api/volumes/v-n1/prices").json()["best"]

    def test_cheapest_shop_of_each_condition(self):
        self.price(7.2, "fnac", "neuf")
        self.price(7.0, "bdfugue", "neuf")
        self.price(2.5, "fnac")
        self.price(1.0, "vinted", total=3.2)      # port compris : FNAC reste devant
        best = self.best()
        self.assertEqual((best["neuf"]["price"], best["neuf"]["shop"]), (7.0, "bdfugue"))
        self.assertEqual((best["occasion"]["price"], best["occasion"]["name"]), (2.5, "FNAC"))

    def test_unavailable_or_failed_readings_are_not_offers_but_age_never_hides_a_price(self):
        self.price(2, days=400)
        self.assertEqual(self.best()["occasion"]["price"], 2)
        for case in ({"stock": 0}, {"status": "refuse"}, {"shop": "retiree"}):
            with self.subTest(case):
                self.price(2, **case)
                self.assertEqual(self.best(), {})

    def test_list_shows_it_only_while_to_buy(self):
        todo = self.buy_later()
        self.price(2.5)
        read = lambda: next(t for t in self.client.get("/api/todos").json() if t["id"] == todo)["best"]  # noqa: E731
        self.assertEqual(read()["occasion"]["price"], 2.5)
        self.client.post(f"/api/todos/{todo}/order", headers=H, json={"price": 2.5})
        self.assertEqual(read(), {})


class UsedAlerts(PriceBase):
    def hits(self):
        with db.session() as connection:
            return pricing.target_hits(connection)

    def test_new_copies_never_alert(self):
        self.buy_later(target=5)
        self.price(3, "fnac", "neuf")
        self.assertEqual(self.hits(), {})
        self.price(4)
        self.assertEqual(self.hits()["v-n1"]["condition"], "occasion")

    def test_series_threshold_covers_its_volumes_until_one_is_owned(self):
        series_id, volumes = self.unowned_series()
        self.client.put(f"/api/wishlist/series/{series_id}", headers=H, json={"wish": True})
        self.assertEqual(self.client.put(f"/api/wishlist/series/{series_id}/target", headers=H, json={"target_price": 3}).json()["used_target"], 3)
        self.price(2.5, volume=volumes[0])
        self.assertEqual(self.hits()[volumes[0]]["target"], 3)
        row = next(i for i in self.client.get("/api/wishlist").json()["items"] if i["kind"] == "series" and i["series_id"] == series_id)
        self.assertEqual((row["used_target"], row["target_hit"]["volume_id"], row["best"]["occasion"]["volume_id"]), (3, volumes[0], volumes[0]))
        self.assertIn(volumes[0], [t["id"] for t in row["tomes"]])
        self.client.put(f"/api/volumes/{volumes[-1]}/owned", headers=H, json={"owned": True})
        self.assertEqual(self.hits(), {})

    def test_threshold_is_validated(self):
        series_id, _ = self.unowned_series()
        address = f"/api/wishlist/series/{series_id}/target"
        for value in (0, -1, 10001, "x"):
            self.assertEqual(self.client.put(address, headers=H, json={"target_price": value}).status_code, 422)
        self.assertEqual(self.client.put("/api/wishlist/series/inconnue/target", headers=H, json={"target_price": 3}).status_code, 404)
        self.assertIsNone(self.client.put(address, headers=H, json={"target_price": None}).json()["used_target"])

    def test_another_listing_alerts_again_the_same_one_does_not(self):
        config.DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1/x"
        self.addCleanup(setattr, config, "DISCORD_WEBHOOK_URL", "")
        with db.session() as connection:
            connection.execute("INSERT OR REPLACE INTO connectors(id, enabled) VALUES('discord', 1)")
        self.buy_later(target=5)
        with mock.patch.object(notify, "post") as post:
            for url, expected in (("https://v.example/1?ref=a", 1), ("https://v.example/1?ref=b", 0), ("https://v.example/2", 1)):
                self.price(4, url=url)
                self.assertEqual(notify.notify_targets(self.hits()), expected, url)
            self.assertEqual(post.call_count, 2)


class Watch(PriceBase):
    def setUp(self):
        super().setUp()
        self.client.put("/api/volumes/v-n1/owned", headers=H, json={"owned": False})   # possédé dans les données d'essai

    def run_pass(self, answer):
        """Un passage avec des boutiques simulées ; `answer(boutique, tome)` → (offres, refus)."""
        calls = []

        def read(link, volume, get):
            calls.append((link["id"], volume["id"]))
            return answer(link["id"], volume["id"])
        with mock.patch.object(pricing, "_read_shop", side_effect=read), mock.patch.object(jobs, "_spawn", lambda target, name: target()):
            price_watch.start()
        return calls, self.client.get("/api/prices/watch").json()

    def test_only_what_is_to_buy_and_not_the_collection(self):
        self.assertEqual(self.candidates(), [])
        self.buy_later()
        self.assertEqual(self.candidates(), ["v-n1"])
        self.client.put("/api/volumes/v-n1/owned", headers=H, json={"owned": True})
        self.assertEqual(self.candidates(), [])

    def test_threshold_first_and_recent_readings_wait(self):
        series_id, volumes = self.unowned_series()
        self.buy_later()
        self.client.put(f"/api/wishlist/series/{series_id}/target", headers=H, json={"target_price": 3})
        self.assertEqual(self.candidates()[-1], "v-n1")
        self.assertEqual(set(self.candidates()), {"v-n1", *volumes})
        self.price(5, days=2)
        self.assertNotIn("v-n1", self.candidates())
        self.settings(price_cache_days=1)
        self.assertIn("v-n1", self.candidates())

    def test_pass_is_bounded_and_a_refusing_shop_is_left_alone(self):
        series_id, volumes = self.unowned_series()
        self.buy_later()
        self.client.put(f"/api/wishlist/series/{series_id}/target", headers=H, json={"target_price": 3})
        self.settings(price_watch_count=2)
        offer = {"condition": "occasion", "price": 2.0, "url": "https://s.example/1", "in_stock": 1, "offers": 1}
        calls, state = self.run_pass(lambda shop, volume: ([], {"status": "refuse", "detail": "403"}) if shop == "vinted" else ([dict(offer)], None))
        self.assertEqual(len([c for c in calls if c[0] == "vinted"]), 1)
        self.assertEqual((state["last"]["checked"], state["last"]["found"], state["last"]["refused"]), (2, 2, ["Vinted"]))
        self.assertEqual(state["waiting"], state["last"]["waiting"])
        self.assertNotIn("ebay", {c[0] for c in calls})     # sans clé : simple lien

    def test_every_shop_refusing_stops_the_pass(self):
        self.buy_later()
        series_id, _ = self.unowned_series()
        self.client.put(f"/api/wishlist/series/{series_id}/target", headers=H, json={"target_price": 3})
        _, state = self.run_pass(lambda shop, volume: ([], {"status": "refuse", "detail": "403"}))
        self.assertEqual((state["last"]["checked"], state["last"]["found"]), (1, 0))
        self.assertGreaterEqual(state["waiting"], 1)

    def test_planner_respects_the_interval_and_the_switch(self):
        with mock.patch.object(price_watch, "start") as start:
            self.assertTrue(price_watch.tick())
            self.assertFalse(price_watch.tick())
            with db.session() as connection:
                db.set_meta(connection, "price_watch_started", (timeutil.now() - timedelta(hours=25)).isoformat())
            self.settings(price_watch_enabled=False)
            self.assertFalse(price_watch.tick())
            self.settings(price_watch_enabled=True, price_watch_hours=48)
            self.assertFalse(price_watch.tick())
            self.settings(price_watch_hours=24)
            self.assertTrue(price_watch.tick())
            self.assertEqual(start.call_count, 2)

    def test_disabled_shops_are_never_read(self):
        with db.session() as connection:
            connection.execute("INSERT OR REPLACE INTO connectors(id, enabled) VALUES('shops', 0)")
        self.assertFalse(price_watch.tick())
        self.assertEqual(self.client.post("/api/prices/watch", headers=H).status_code, 409)

    def test_settings_are_bounded(self):
        for values in ({"price_watch_hours": 5}, {"price_watch_count": 31}, {"price_cache_days": 0}):
            self.assertEqual(self.client.put("/api/settings", headers=H, json=values).status_code, 422)


class Cache(PriceBase):
    """Un prix de moins de 72 h n'est relu par personne ; plus ancien, il reste affiché et peut être relu."""
    OFFER = {"condition": "occasion", "price": 2.0, "url": "https://s.example/1", "in_stock": 1, "offers": 1}

    def age(self, hours):
        at = (timeutil.now() - timedelta(hours=hours)).isoformat()
        with db.session() as connection:
            connection.execute("UPDATE prices SET fetched_at=?, tried_at=CASE WHEN tried_at IS NULL THEN NULL ELSE ? END", (at, at))

    def compare(self, answer=None):
        """« Comparer les prix » avec des boutiques simulées : (boutiques lues, réponse de GET …/prices)."""
        calls = []

        def read(link, volume, get):
            calls.append(link["id"])
            return answer(link["id"]) if answer else ([dict(self.OFFER)], None)
        with mock.patch.object(pricing, "_read_shop", side_effect=read), mock.patch.object(jobs, "_spawn", lambda target, name: target()):
            self.assertEqual(self.client.post("/api/volumes/v-n1/prices", headers=H).status_code, 202)
        return sorted(calls), self.state()

    def state(self):
        return self.client.get("/api/volumes/v-n1/prices").json()

    def test_nothing_is_read_again_before_72_hours(self):
        self.assertTrue(self.state()["refresh"]["due"])
        first, state = self.compare()
        self.assertGreater(len(first), 2)
        self.assertEqual((state["refresh"]["due"], state["refresh"]["possible"], state["refresh"]["hours"], state["refresh"]["shops"]), (False, False, 72, []))
        self.assertTrue(state["refresh"]["next_at"])
        self.age(71)
        self.assertEqual(self.compare()[0], [])
        self.age(73)
        self.assertEqual(self.state()["best"]["occasion"]["price"], 2.0)   # périmé mais toujours affiché
        self.assertTrue(self.state()["refresh"]["due"])
        self.assertEqual(self.compare()[0], first)

    def test_a_refusal_keeps_the_price_and_is_not_repeated(self):
        self.compare()
        self.age(80)
        refused = lambda shop: ([], {"status": "refuse", "detail": "403"})  # noqa: E731
        first, state = self.compare(refused)
        self.assertTrue(first)
        self.assertEqual(state["best"]["occasion"]["price"], 2.0)
        self.assertFalse(state["refresh"]["possible"])
        self.assertEqual(self.compare(refused)[0], [])
        with db.session() as connection:
            self.assertGreater(connection.execute("SELECT COUNT(*) FROM prices WHERE tried_status='refuse' AND status='ok'").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM prices WHERE status='ok' AND price=2").fetchone()[0], len(first))   # aucun prix perdu

    def test_an_error_can_be_retried_by_hand_only(self):
        _, state = self.compare(lambda shop: ([], {"status": "erreur", "detail": "panne"}))
        self.assertEqual((state["refresh"]["due"], state["refresh"]["possible"]), (False, True))
        self.assertTrue(self.compare()[0])

    def test_a_new_ebay_key_forgets_the_old_refusal(self):
        self.price(None, "ebay", status="refuse")
        self.price(4, "vinted")
        self.keys()
        with db.session() as connection:
            self.assertEqual([r[0] for r in connection.execute("SELECT shop FROM prices WHERE volume_id='v-n1'")], ["vinted"])

    def test_store_search_is_kept_72_hours_then_used_when_the_shop_fails(self):
        def answer(status):
            return mock.patch.object(pricing, "_search_one", side_effect=lambda shop, url, *a: {
                "shop": shop["id"], "name": shop["name"], "condition": "neuf", "url_recherche": url, "status": status, "detail": None,
                "results": [{"title": "x", "price": 7.2}] if status == "ok" else [], "checked_at": timeutil.now_iso(), "cached": False})
        with answer("ok"):
            pricing.search("Naruto 1")
        with answer("erreur") as read:
            pricing.search("Naruto 1")
            read.assert_not_called()
            with db.session() as connection:
                connection.execute("UPDATE shop_cache SET fetched_at=?", ((timeutil.now() - timedelta(hours=73)).isoformat(),))
            rows = pricing.search("Naruto 1")["results"]
            read.assert_called()
        self.assertTrue(rows and all(r["cached"] and r["results"][0]["price"] == 7.2 for r in rows))


class Migration20(PriceBase):
    def test_columns_are_added_and_prices_kept(self):
        self.price(4)
        with db.session() as connection:
            for column in ("tried_at", "tried_status"):
                connection.execute(f"ALTER TABLE prices DROP COLUMN {column}")
            connection.execute("UPDATE meta SET value='19' WHERE key='schema_version'")
            connection.commit()
            before = migrations.inventory(connection)
            self.assertEqual(migrations.apply(connection, config.DB_PATH)["applied"], list(range(20, migrations.LATEST + 1)))
            self.assertEqual(migrations.inventory(connection), before)
            migrations._v20(connection)
            self.assertEqual(connection.execute("SELECT price FROM prices WHERE volume_id='v-n1'").fetchone()[0], 4)
            self.assertEqual({r[1] for r in connection.execute("PRAGMA table_info(prices)")} & {"tried_at", "tried_status"}, {"tried_at", "tried_status"})


class Ebay(PriceBase):
    VOLUME = {"id": "v-n1", "isbn": "9782505088288", "series": "Naruto", "number": 1, "edition": None}

    def read(self, *answers, volume=None):
        """ebay.offers avec un jeton puis les réponses données ; renvoie aussi les requêtes parties."""
        sent, queue = [], [{"access_token": "jeton", "expires_in": 7200}, *answers]

        def fake(request, *args, **kwargs):
            sent.append(request)
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.object(net, "read_json", side_effect=fake):
            return ebay.offers(volume or self.VOLUME), sent

    def test_without_keys_it_is_a_link(self):
        with db.session() as connection:
            shop_list = db.get_setting(connection, "shops")
        self.assertIn("ebay", [s["id"] for s in shop_list])
        self.assertNotIn("ebay", [s["id"] for s in pricing.scanned_shops(shop_list)])
        self.keys()
        self.assertIn("ebay", [s["id"] for s in pricing.scanned_shops(shop_list)])

    def test_isbn_search_keeps_the_cheapest_with_shipping(self):
        self.keys()
        (offers, refusal), sent = self.read({"itemSummaries": [
            item("Naruto 1", 1, 6), item("Naruto tome 1", 3, 2.5, url="https://www.ebay.fr/itm/2?x=1"), item("Lot Naruto 1 à 10", 1, 0), item("Naruto 1", 2, 0, "USD")]})
        self.assertIsNone(refusal)
        self.assertEqual((offers[0]["price"], offers[0]["total"], offers[0]["url"], offers[0]["offers"], offers[0]["condition"]), (3.0, 5.5, "https://www.ebay.fr/itm/2", 2, "occasion"))
        self.assertNotIn("quelquun", json.dumps(offers))
        self.assertIn("gtin=9782505088288", sent[1].full_url)
        self.assertEqual(sent[1].get_header("Authorization"), "Bearer jeton")
        self.assertTrue(all(r.full_url.startswith("https://api.ebay.com/") for r in sent))

    def test_title_search_only_keeps_the_exact_volume(self):
        self.keys()
        (offers, _), sent = self.read({}, {"itemSummaries": [item("Naruto tome 12", 1), item("Manga Naruto tome 1", 3)]})
        self.assertEqual((offers[0]["price"], offers[0]["offers"]), (3.0, 1))
        self.assertIn("vérifier", offers[0]["detail"])
        self.assertEqual(len(sent), 3)

    def test_errors_are_explained_without_the_key(self):
        self.keys()
        for code, status, words in ((401, "refuse", "Clé eBay"), (429, "refuse", "Quota"), (500, "erreur", "500"), (None, "erreur", "injoignable")):
            with self.subTest(code):
                (offers, refusal), _ = self.read(net.NetError(code) if code else net.NetError())
                self.assertEqual((offers, refusal["status"]), ([], status))
                self.assertIn(words, refusal["detail"])
                self.assertNotIn("PRD-secret-1", json.dumps(refusal))

    def test_keys_are_never_returned(self):
        self.assertNotIn("PRD-secret-1", self.keys().text)
        for path in ("/api/status", "/api/connectors", "/api/settings"):
            self.assertNotIn("PRD-secret-1", self.client.get(path).text, path)
        self.assertEqual(runtime.secret("ebay_client_secret"), "PRD-secret-1")


class Migration19(PriceBase):
    def test_column_and_shop_are_added_once(self):
        with db.session() as connection:
            kept = [s for s in db.get_setting(connection, "shops") if s["id"] != "ebay"]
            connection.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('shops', ?)", (json.dumps(kept),))
            connection.execute("DELETE FROM meta WHERE key='shops_v19'")
            counts = lambda: {k: v for k, v in migrations.inventory(connection).items() if k != "meta"}  # noqa: E731
            before = counts()
            migrations._v19(connection)
            migrations._v19(connection)
            saved = json.loads(connection.execute("SELECT value FROM settings WHERE key='shops'").fetchone()[0])
            self.assertEqual([s["id"] for s in saved], [*[s["id"] for s in kept], "ebay"])
            self.assertIn("used_target", [r[1] for r in connection.execute("PRAGMA table_info(series_personal)")])
            self.assertEqual(counts(), before)
            # Retirée ensuite par l'utilisateur : elle ne revient pas.
            connection.execute("UPDATE settings SET value=? WHERE key='shops'", (json.dumps(kept),))
            migrations._v19(connection)
            self.assertNotIn("ebay", connection.execute("SELECT value FROM settings WHERE key='shops'").fetchone()[0])
