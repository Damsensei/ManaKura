"""Comparer les prix (audit 2026-12, lot 8) : lecture FNAC, AbeBooks et Vinted sur des extraits de pages
réelles (tests/fixtures, vendeurs fictifs), meilleure offre par état, migration v17, tâche par tome.
Aucun appel réseau."""
import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest import mock

from app import catalog, config, db, jobs, migrations, pricing, shops, timeutil
from tests.test_features import H
from tests.test_valuation import FakeWeb, Resp, ValuationBase

PAGES = Path(__file__).parent / "fixtures"
FNAC_ISBN, ABE_ISBN = "9782505117438", "9782723488525"


def page(name):
    return (PAGES / name).read_bytes()


def default_shop(shop_id, **changes):
    return {**next(s for s in db.DEFAULT_SETTINGS["shops"] if s["id"] == shop_id), **changes}


class Pages(FakeWeb):
    """Sert la page de recherche FNAC puis la fiche ; les autres boutiques, une page chacune."""

    def __call__(self, request, timeout):
        if "fnac.com/a18286291/" in request.full_url:
            self.calls.append((request.full_url, {}, timeout))
            return Resp(page("fnac_fiche.html"), request.full_url)
        return super().__call__(request, timeout)


WEB = {"www.fnac.com": page("fnac_recherche.html"), "www.abebooks.fr": page("abebooks_fiche.html"),
       "www.vinted.fr": page("vinted_catalogue.html")}


class Reading(ValuationBase):
    def scan(self, shop_id, volume, web=None):
        web = web or Pages(pages=WEB)
        link = shops.links(volume, [default_shop(shop_id)])[0]
        return pricing.scan_shop(link, volume, opener=web, polite=self.polite), web

    def test_fnac_reads_the_product_page_and_counts_offers(self):
        items, web = self.scan("fnac", {"isbn": FNAC_ISBN, "series": "Boruto", "number": 18})
        by = {i["condition"]: i for i in items}
        self.assertEqual((by["neuf"]["price"], by["neuf"]["seller"], by["neuf"]["marketplace"], by["neuf"]["offers"]),
                         (7.3, "FNAC.COM", 0, 4))
        self.assertEqual((by["occasion"]["price"], by["occasion"]["offers"], by["occasion"]["marketplace"]), (3.41, 5, 1))
        self.assertIn("/a18286291/", by["neuf"]["url"])
        self.assertEqual(len([u for u, _, _ in web.calls if not u.endswith("robots.txt")]), 2)

    def test_fnac_is_read_under_mangatrack_own_name(self):
        """La FNAC refuse « navigateur + MangaTrack » : MangaTrack s'y annonce seul, les autres gardent le navigateur."""
        phone = "Mozilla/5.0 (Linux; Android 15) Chrome/143.0 Mobile"
        for shop, isbn, own in (("fnac", FNAC_ISBN, True), ("abebooks", ABE_ISBN, False)):
            token = shops.VISITOR.set(shops.visitor_headers(phone))
            sent = []
            fetch = shops._fetch
            try:
                with mock.patch.object(shops, "_fetch", side_effect=lambda *a, **k: (sent.append(shops.request_headers(a[1])["User-Agent"]), fetch(*a, **k))[1]):
                    self.scan(shop, {"isbn": isbn, "series": "Boruto", "number": 1})
                self.assertEqual(shops.VISITOR.get()["User-Agent"], phone)  # rétabli pour la suite
            finally:
                shops.VISITOR.reset(token)
            self.assertTrue(sent)
            for agent in sent:
                self.assertIn("MangaTrack", agent)
                self.assertEqual("Mozilla" in agent, not own, shop)

    def test_fnac_other_book_is_never_kept(self):
        items, _ = self.scan("fnac", {"isbn": "9782505000001", "series": "Boruto", "number": 18})
        self.assertEqual([(i["status"], i["price"]) for i in items], [("introuvable", None)])

    def test_fnac_out_of_print_reseller_price_is_flagged(self):
        reseller = page("fnac_fiche.html").decode().replace('"name": "FNAC.COM"', '"name": "Vendeur X"').replace("4 neufs", "1 neuf")
        found = shops.parse_fnac(reseller, "https://www.fnac.com/x", FNAC_ISBN)
        self.assertEqual((found[0]["marketplace"], found[0]["offers"]), (1, 1))

    def test_abebooks_best_total_with_shipping_and_accents(self):
        items, _ = self.scan("abebooks", {"isbn": ABE_ISBN, "series": "One Piece", "number": 1})
        by = {i["condition"]: i for i in items}
        used = by["occasion"]   # 6,24 € port offert < 3,50 € + 2,99 € de port
        self.assertEqual((used["price"], used["shipping"], used["total"], used["offers"]), (6.24, 0.0, 6.24, 53))
        self.assertEqual(used["seller"], "Librairie Été 1")   # page ISO-8859-1 bien décodée
        self.assertEqual((by["neuf"]["price"], by["neuf"]["offers"], by["neuf"]["marketplace"]), (11.19, 1, 1))

    def test_abebooks_without_isbn_gives_no_link_and_no_request(self):
        volume = {"isbn": None, "series": "One Piece", "number": 1}
        self.assertEqual(shops.links(volume, [default_shop("abebooks")]), [])
        self.assertTrue(shops.links(volume, [default_shop("fnac")])[0]["url"].endswith("Search=One+Piece+tome+1"))

    def test_vinted_keeps_only_the_exact_single_volume(self):
        items, _ = self.scan("vinted", {"isbn": None, "series": "One Piece", "number": 5})
        self.assertEqual((items[0]["price"], items[0]["total"], items[0]["condition"]), (2.0, 2.8, "occasion"))
        self.assertGreater(items[0]["offers"], 5)

    def test_listing_titles(self):
        yes = ["One piece tome 5", "Tome 5 One Piece", "Manga One Piece T05", "One Piece, tome 5 : Pour qui sonne le glas - Oda",
               "One piece - Édition originale Vol.05 Pour qui sonne le glas (French Edition) (One Piece, 5)"]
        no = ["One piece tome 5 et 6", "One piece tomes 1 à 5", "5 mangas one piece", "One piece tome 13", "One piece", "Lot One Piece tome 5",
              "One Piece Magazine - Tome 05", "Manga One Piece Log – Tome 5", "One piece tome 5 collector", "One piece tome 5 en anglais",
              "One piece 1,16,104", "One Piece double tome 5", "Tome 5 One Piece Log"]
        self.assertEqual([t for t in yes if not shops.listing_matches(t, "One Piece", 5)], [])
        self.assertEqual([t for t in no if shops.listing_matches(t, "One Piece", 5)], [])
        self.assertFalse(shops.listing_matches("Dragon Ball Super tome 5", "Dragon Ball", 5))
        self.assertFalse(shops.listing_matches("Boruto Naruto tome 5", "Naruto", 5))
        self.assertTrue(shops.listing_matches("20th Century Boys tome 3", "20th Century Boys", 3))
        self.assertTrue(shops.listing_matches("One piece tome 5 collector", "One Piece", 5, "Édition Collector"))
        self.assertFalse(shops.listing_matches("One piece tome 5", "One Piece", 5, "Édition Collector"))
        self.assertTrue(shops.listing_matches("Naruto Perfect Edition tome 2", "Naruto", 2, "Perfect Edition"))
        self.assertFalse(shops.listing_matches("One Piece", "One Piece", None))


class Compare(ValuationBase):
    def setUp(self):
        super().setUp()
        self.volume_id = "v-n1"
        with db.session() as connection:
            db.set_setting(connection, "shops", [default_shop("fnac"), default_shop("abebooks"), default_shop("vinted"),
                                                 default_shop("amazon")])
            connection.execute("UPDATE volumes SET isbn=? WHERE id='v-n1'", (FNAC_ISBN,))

    def run_compare(self, web):
        with mock.patch.object(pricing, "_network", lambda request, timeout, redirects=False: web(request, timeout)), \
                mock.patch.object(pricing, "public_url", lambda url: True), mock.patch.object(jobs, "_spawn", lambda run, name: run()), \
                mock.patch.object(pricing, "POLITE", pricing.Polite(delay=0)):
            r = self.client.post(f"/api/volumes/{self.volume_id}/prices", headers=H)
        self.assertEqual(r.status_code, 202, r.text)
        return self.client.get(f"/api/volumes/{self.volume_id}/prices").json()

    def rows(self, data):
        return {(r["shop"], r["condition"]): r for r in data["shops"]}

    def test_compare_stores_each_shop_and_values_only_the_merchant_price(self):
        self.enable("shops")
        web = Pages(pages=WEB)
        data = self.run_compare(web)
        rows = self.rows(data)
        self.assertEqual((rows["fnac", "neuf"]["price"], rows["fnac", "neuf"]["offers"]), (7.3, 4))
        self.assertEqual(rows["fnac", "occasion"]["price"], 3.41)
        self.assertEqual(rows["abebooks", "occasion"]["status"], "introuvable")   # page d'un autre ISBN
        self.assertEqual(rows["vinted", "occasion"]["status"], "introuvable")
        self.assertNotIn("amazon", {shop for shop, _ in rows})     # non cochée : simple lien, jamais lue
        self.assertNotIn("www.amazon.fr", web.hosts())
        self.assertEqual((data["valuation"]["price"], data["valuation"]["offers"]), (7.3, 4))
        self.assertFalse(data["job"]["running"])
        # Deuxième clic dans l'heure : aucune requête.
        again = Pages(pages=WEB)
        self.run_compare(again)
        self.assertEqual(again.calls, [])

    def test_reseller_price_is_shown_but_never_values_the_collection(self):
        with db.session() as connection:
            pricing._store_shop(connection, "v-n1", {"shop": "fnac", "condition": "neuf", "price": 89.0, "in_stock": 1, "url": "u",
                                                     "status": "ok", "checked_at": timeutil.now_iso(), "marketplace": 1, "offers": 1})
            self.assertNotIn("v-n1", catalog.Catalog(connection).shop_new)

    def test_refusal_keeps_the_price_and_says_so_but_a_sold_listing_disappears(self):
        self.enable("shops")
        self.run_compare(Pages(pages=WEB))
        old = (timeutil.now() - timedelta(days=2)).isoformat()
        with db.session() as connection:
            connection.execute("UPDATE prices SET fetched_at=?", (old,))
            connection.execute("INSERT OR REPLACE INTO prices(volume_id, shop, condition, price, status, fetched_at) "
                               "VALUES('v-n1','vinted','occasion',2,'ok',?)", (old,))
        rows = self.rows(self.run_compare(FakeWeb(errors={"www.fnac.com": 403}, pages=WEB)))
        self.assertEqual((rows["fnac", "neuf"]["price"], rows["fnac", "neuf"]["checked_at"]), (7.3, old))
        self.assertIn("Accès refusé", rows["fnac", "neuf"]["detail"])
        self.assertEqual((rows["vinted", "occasion"]["status"], rows["vinted", "occasion"]["price"]), ("introuvable", None))

    def test_slow_shop_does_not_hide_the_others(self):
        self.enable("shops")

        def scan(link, volume, *args):
            if link["id"] == "vinted":
                timeutil_wait.wait(2)
            return [pricing._item(link, status="ok", price=5.0, offers=1)]
        import threading
        timeutil_wait = threading.Event()
        try:
            with mock.patch.object(pricing, "scan_shop", scan):
                rows = pricing.shop_prices({"id": "v-n1", "isbn": FNAC_ISBN, "series": "Naruto", "number": 1},
                                           [default_shop("fnac"), default_shop("vinted")], refresh=True, budget=0.3)
        finally:
            timeutil_wait.set()
        self.assertEqual([(r["shop"], r["status"], r["detail"]) for r in rows],
                         [("fnac", "ok", None), ("vinted", "erreur", "Délai dépassé.")])

    def test_one_job_per_volume(self):
        self.enable("shops")
        with mock.patch.object(jobs, "_spawn", lambda run, name: None):   # la tâche reste « en cours »
            try:
                self.assertEqual(self.client.post("/api/volumes/v-n1/prices", headers=H).status_code, 202)
                self.assertEqual(self.client.post("/api/volumes/v-n1/prices", headers=H).status_code, 409)
                self.assertEqual(self.client.post("/api/volumes/v-n2/prices", headers=H).status_code, 202)
                self.assertTrue(self.client.get("/api/volumes/v-n1/prices").json()["job"]["running"])
            finally:
                pricing._compare.clear()
        self.assertEqual(self.client.post("/api/volumes/inconnu/prices", headers=H).status_code, 404)

    def test_disabled_connector_refuses(self):
        self.assertEqual(self.client.post("/api/volumes/v-n1/prices", headers=H).status_code, 409)

    def test_series_refresh_skips_second_hand_shops(self):
        self.enable("shops")
        web = Pages(pages=WEB)
        pricing.refresh_volumes(["v-n1"], force=True, opener=web, polite=self.polite)
        self.assertEqual(web.hosts(), {"www.fnac.com"})


class MigrationV17(ValuationBase):
    def test_v16_base_keeps_prices_and_choices_and_is_idempotent(self):
        old_shops = [default_shop("fnac", preview="", auto=False, name="Ma FNAC"), default_shop("amazon"),
                     {"id": "perso", "name": "Perso", "condition": "neuf", "url": "https://p.example/s?q={isbn}", "auto": False}]
        with db.session() as connection:
            db.set_setting(connection, "shops", old_shops)
            connection.execute("INSERT INTO prices(volume_id, shop, condition, price, status, fetched_at) VALUES('v-n1','fnac','neuf',7,'ok','x')")
            for column in pricing.OFFER_FIELDS:
                connection.execute(f"ALTER TABLE prices DROP COLUMN {column}")
            connection.execute("DELETE FROM meta WHERE key='shops_v17'")
            connection.execute("UPDATE meta SET value='16' WHERE key='schema_version'")
            connection.commit()
            count = lambda: {k: v for k, v in migrations.inventory(connection).items() if k != "meta"}  # noqa: E731
            before = count()
            self.assertEqual(migrations.apply(connection, config.DB_PATH)["applied"], list(range(17, migrations.LATEST + 1)))
            self.assertEqual(count(), before)
            self.assertEqual(connection.execute("SELECT price FROM prices WHERE shop='fnac'").fetchone()[0], 7)
            saved = {s["id"]: s for s in json.loads(connection.execute("SELECT value FROM settings WHERE key='shops'").fetchone()[0])}
            self.assertEqual((saved["fnac"]["name"], saved["fnac"]["preview"], saved["fnac"]["auto"]), ("Ma FNAC", "fnac", True))
            self.assertEqual((saved["perso"]["auto"], saved["amazon"]["auto"], saved["abebooks"]["auto"]), (True, False, True))
            # Relancée après un choix de l'utilisateur : rien n'est repris.
            db.set_setting(connection, "shops", [{**saved["fnac"], "auto": False}])
            migrations._v17(connection)
            self.assertEqual([(s["id"], s["auto"]) for s in db.get_setting(connection, "shops")], [("fnac", False)])
        copy = next((config.DATA_DIR / "backups").glob("pre-migration-v16-*.db"))   # retour arrière
        with closing(sqlite3.connect(copy)) as old:
            self.assertNotIn("offers", {r[1] for r in old.execute("PRAGMA table_info(prices)")})
