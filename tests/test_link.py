"""Synchronisation téléphone ⇄ serveur : deux bases distinctes, vraies routes, sans réseau."""
import contextlib
import io
import json
import random
import sqlite3
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, backup, config, covers, db, devices, ledger, library, link, main, migrations, purchases, records, registry

H = {"X-Requested-With": "fetch"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


class World:
    """Un appareil : sa base et sa configuration, installées le temps d'un bloc `with`."""

    def __init__(self, root, phone):
        self.values = {"DATA_DIR": root, "DB_PATH": root / "t.db", "PHONE": phone, "SESSION_SECRET": "k" * 40,
                       "COOKIE_SECURE": False, "ADMIN_HASH": "", "MANGACOLLEC_USER": ""}
        self.connections, self.generations, self.registry = {}, {}, (None, None)
        self.saved = []  # une pile : `sql` peut être appelé dans un bloc `with` déjà ouvert

    def __enter__(self):
        self.saved.append(({k: getattr(config, k) for k in self.values}, db._connections, db._generations,
                           (registry._connection, registry._opened)))
        for key, value in self.values.items():
            setattr(config, key, value)
        db._connections, db._generations = self.connections, self.generations
        registry._connection, registry._opened = self.registry
        return self

    def __exit__(self, *_):
        self.registry = registry._connection, registry._opened
        values, db._connections, db._generations, (registry._connection, registry._opened) = self.saved.pop()
        for key, value in values.items():
            setattr(config, key, value)

    def sql(self, query, *args):
        with self, db.session() as connection:
            return [tuple(r) for r in connection.execute(query, args)]


class Reply(io.BytesIO):
    def __init__(self, response):
        super().__init__(response.content)
        self.headers = {}


class LinkBase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.server, self.phone = World(root / "serveur", False), World(root / "telephone", True)
        self.offline = False
        self.requests = []
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(mock.patch.object(link, "_open", self.transport))
        self.stack.enter_context(mock.patch.object(link, "trigger", lambda: None))
        db.reset_for_tests()
        with self.server:
            auth.create_account("lecteur", "un-long-mot-de-passe")
            self.web = TestClient(main.app)
            self.web.cookies.set(auth.COOKIE, auth.issue("lecteur"))
        for key in ("error", "last_ok", "blocked", "apk"):
            link.state[key] = None
        link._last.update(covers=False)
        devices._failures.clear()

    def tearDown(self):
        self.stack.close()
        for world in (self.server, self.phone):
            with world:
                db.reset_for_tests()
        self.directory.cleanup()

    def transport(self, origin, path, ca=None, token=None, method="GET", body=None, headers=None, context=None, timeout=30):
        """Remplace le réseau : la requête du téléphone est traitée par la vraie route du serveur."""
        if self.offline:
            raise link.LinkError("Serveur injoignable.")
        self.requests.append((method, path, body or b""))
        with self.server:
            response = TestClient(main.app).request(method, path, content=body, headers={
                **H, **(headers or {}), **({"Authorization": f"Bearer {token}"} if token else {})})
        if response.status_code >= 300:
            error = urllib.error.HTTPError(origin + path, response.status_code, "refus", {}, None)
            with contextlib.suppress(ValueError):
                error.detail = response.json().get("detail")
            raise error
        return Reply(response)

    def pair(self):
        with self.server:
            code = self.web.post("/api/appareils/code", headers=H, json={}).json()["code"]
        with self.phone:
            link.pair("serveur.test", code)

    def sync(self, answer=None, ok=True):
        with self.phone:
            self.assertEqual(link.run(answer), ok, link.state["error"])

    def assert_same(self):
        """Aucune différence, et un nouvel échange ne transmet rien."""
        tables = []
        for world in (self.server, self.phone):
            with world, db.session() as connection:
                tables.append({t: v for t, v in records.build(connection).items() if t != "connectors"})
        self.assertEqual(*tables)
        self.requests.clear()
        self.sync()
        self.assertEqual([r[1] for r in self.requests], ["/api/appareils/echange/comparer"])

    def add(self, world, title, owned="1-3"):
        with world:
            return library.create_series(title=title, publisher="Éditeur fictif", released=int(owned.split("-")[1]), owned=owned)


class ExchangeTests(LinkBase):
    def seed(self, world, title="Série fictive"):
        """Série locale avec tomes possédés, achat reçu, note, exemplaire, prêt, liste."""
        self.add(world, title)
        volumes = [r[0] for r in world.sql("SELECT v.id FROM volumes v JOIN editions e ON e.id=v.edition_id JOIN series s"
                                           " ON s.id=e.series_id WHERE s.title=? ORDER BY v.number", title)]
        with world:
            with db.session() as connection:
                connection.execute("INSERT INTO volume_notes(volume_id, paid_price, updated_at) VALUES(?, 7.5, '2026-01-02')", (volumes[0],))
                ledger.sync_volume_note(connection, volumes[0])
                connection.execute("INSERT INTO loans(volume_id, borrower, lent_at) VALUES(?, 'Ami', '2026-02-01')", (volumes[0],))
                connection.execute("INSERT INTO lists(kind, name, position, created_at, updated_at) VALUES('collection','À relire',0,'2026','2026')")
                connection.execute("INSERT INTO list_items(list_id, ref_kind, ref_id) SELECT id, 'volume', ? FROM lists", (volumes[1],))
                connection.execute("""INSERT INTO todos(kind, ref_id, label, status, price, purchased_at, received_at, created_at, updated_at)
                    VALUES('volume', ?, 'Tome acheté', 'achete', 6.9, '2026-03-04', '2026-03-05', '2026', '2026')""", (volumes[2],))
                ledger.sync_todo(connection, connection.execute("SELECT MAX(id) FROM todos").fetchone()[0])
            purchases.add_copy(volumes[0], paid_price=3.0, purchase_date="2026-04-01")
        return volumes

    def test_first_exchange_fills_an_empty_phone(self):
        volumes = self.seed(self.server)
        self.pair()
        self.sync()
        self.assertEqual(self.phone.sql("SELECT title FROM series"), [("Série fictive",)])
        self.assertEqual(self.phone.sql("SELECT SUM(amount) FROM ledger"), self.server.sql("SELECT SUM(amount) FROM ledger"))
        self.assertEqual(self.phone.sql("SELECT ref_id FROM list_items"), [(volumes[1],)])
        self.assert_same()

    def test_both_sides_are_kept_when_they_differ(self):
        self.seed(self.server, "Du serveur")
        # Numéros automatiques décalés : ils désignent d'autres lignes sur le téléphone.
        self.phone.sql("INSERT INTO todos(kind, label, created_at, updated_at) VALUES('libre', 'a', '2026', '2026')")
        self.seed(self.phone, "Du téléphone")
        self.pair()
        self.sync()
        for world in (self.server, self.phone):
            self.assertEqual({r[0] for r in world.sql("SELECT title FROM series")}, {"Du serveur", "Du téléphone"})
            self.assertEqual(world.sql("SELECT COUNT(*) FROM loans"), [(2,)])
            self.assertEqual(world.sql("SELECT COUNT(*), COUNT(DISTINCT source || source_id || kind) FROM ledger"), [(6, 6)])
            self.assertEqual(world.sql("SELECT ROUND(SUM(amount), 2) FROM ledger"), [(34.8,)])
            # Même liste créée des deux côtés : une seule liste, les deux tomes.
            self.assertEqual(world.sql("SELECT COUNT(*) FROM lists"), [(1,)])
            self.assertEqual(world.sql("SELECT COUNT(*) FROM list_items i JOIN lists l ON l.id=i.list_id"), [(2,)])
            # Chaque achat reste rattaché au bon article.
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger l JOIN todos t ON l.source='todo' AND l.source_id=t.id AND t.ref_id=l.volume_id"), [(2,)])
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM sync_conflicts"), [(0,)])
        self.assert_same()

    def test_changes_and_deletions_travel_both_ways(self):
        volumes = self.seed(self.server)
        self.pair()
        self.sync()
        self.phone.sql("INSERT OR REPLACE INTO reads(volume_id, read_at, created_at) VALUES(?, '2026-05-01', '2026')", volumes[0])
        self.phone.sql("DELETE FROM loans")
        self.server.sql("UPDATE volume_notes SET location='Étagère'")
        self.server.sql("DELETE FROM list_items")
        self.server.sql("DELETE FROM lists")
        self.sync()
        self.assertEqual(self.server.sql("SELECT read_at FROM reads"), [("2026-05-01",)])
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM loans"), [(0,)])
        self.assertEqual(self.phone.sql("SELECT location FROM volume_notes"), [("Étagère",)])
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM lists"), [(0,)])
        self.assert_same()

    def test_deleted_purchase_keeps_its_expense_once(self):
        self.seed(self.server)
        self.pair()
        self.sync()
        self.phone.sql("DELETE FROM todos")  # la dépense reste (règle du registre)
        self.sync()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT COUNT(*) FROM todos"), [(0,)])
            self.assertEqual(world.sql("SELECT ROUND(SUM(amount), 2) FROM ledger"), [(17.4,)])
        self.assert_same()

    def test_price_corrected_on_one_side_updates_the_ledger_of_the_other(self):
        self.seed(self.server)
        self.pair()
        self.sync()
        with self.phone, db.session() as connection:
            connection.execute("UPDATE volume_notes SET paid_price=9.0")
            ledger.sync_volume_note(connection, connection.execute("SELECT volume_id FROM volume_notes").fetchone()[0])
        self.sync()
        self.assertEqual(self.server.sql("SELECT amount FROM ledger WHERE source='exemplaire'"), [(9.0,)])
        self.assert_same()

    def test_different_fields_merge_and_the_same_field_is_asked(self):
        self.seed(self.server)
        self.pair()
        self.sync()
        self.phone.sql("UPDATE volume_notes SET location='Salon'")
        self.server.sql("UPDATE volume_notes SET condition='neuf'")
        self.sync()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT location, condition FROM volume_notes"), [("Salon", "neuf")])
        for choice, expected in (("telephone", "Bureau"), ("serveur", "Cave")):
            self.phone.sql("UPDATE volume_notes SET location='Entrée'")
            self.sync()
            self.phone.sql("UPDATE volume_notes SET location='Bureau', note='du téléphone'")
            self.server.sql("UPDATE volume_notes SET location='Cave', special='du serveur'")
            self.sync()
            # Rien n'est écrasé tant que l'utilisateur n'a pas choisi.
            self.assertEqual(self.phone.sql("SELECT location FROM volume_notes"), [("Bureau",)])
            self.assertEqual(self.server.sql("SELECT location FROM volume_notes"), [("Cave",)])
            with self.phone:
                found = link.conflicts()
                self.assertEqual(found[0]["fields"], [{"name": "location", "mine": "Bureau", "theirs": "Cave"}])
                self.assertEqual(found[0]["label"], "Fiche du tome · Série fictive — tome 1")
                self.assertEqual(link.resolve(choice, found[0]["table"], found[0]["key"]), 1)
            self.sync()
            for world in (self.server, self.phone):
                self.assertEqual(world.sql("SELECT location, note, special FROM volume_notes"), [(expected, "du téléphone", "du serveur")])
            self.assert_same()

    def test_deleted_here_and_changed_there_is_asked(self):
        self.seed(self.server)
        self.pair()
        for deleted, choice, left in ((self.phone, "telephone", 0), (self.phone, "serveur", 1),
                                      (self.server, "serveur", 0), (self.server, "telephone", 1)):
            self.server.sql("DELETE FROM loans")
            self.server.sql("INSERT INTO loans(volume_id, borrower, lent_at) SELECT volume_id, 'Ami', '2026' FROM volume_notes")
            self.sync()
            changed = self.server if deleted is self.phone else self.phone
            deleted.sql("DELETE FROM loans")
            changed.sql("UPDATE loans SET returned_at='2026-06-01'")
            self.sync()
            with self.phone:
                self.assertEqual(link.conflicts()[0]["deleted"], "telephone" if deleted is self.phone else "serveur")
                link.resolve(choice)
            self.sync()
            for world in (self.server, self.phone):
                self.assertEqual(world.sql("SELECT COUNT(*) FROM loans"), [(left,)])
            self.assert_same()

    def test_mass_disappearance_waits_for_confirmation(self):
        self.add(self.server, "Longue série", owned="1-60")
        self.pair()
        self.sync()
        for table in ("local_possessions", "volumes"):
            self.server.sql(f"DELETE FROM {table}")  # serveur restauré depuis une vieille copie
        self.sync(ok=False)
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM local_possessions"), [(60,)])
        with self.phone:
            self.assertEqual(link.state["blocked"], {"direction": "recus", "count": 120})
        self.sync("garder")
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM local_possessions"), [(60,)])
        self.assert_same()
        self.phone.sql("DELETE FROM local_possessions")
        self.sync(ok=False)
        self.sync("suivre")
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM local_possessions"), [(0,)])
        self.assert_same()

    def test_index_sees_writes_from_another_program(self):
        """Intervention directe sur la base du serveur, sans le redémarrer."""
        self.add(self.server, "Série", owned="1-3")
        with self.server:
            self.assertEqual(len(records.index()["local_possessions"]), 3)
            with contextlib.closing(sqlite3.connect(config.DB_PATH)) as other, other:
                other.execute("DELETE FROM local_possessions")
            self.assertEqual(len(records.index()["local_possessions"]), 0)

    def test_change_during_the_exchange_is_never_overwritten(self):
        volumes = self.seed(self.server)
        self.pair()
        self.sync()
        self.phone.sql("UPDATE volume_notes SET location='Salon'")
        original, done = self.transport, []

        def meddle(origin, path, *args, **kwargs):
            if path.endswith("/ecrire") and not done:
                done.append(True)
                self.server.sql("UPDATE volume_notes SET note='pendant l''échange' WHERE volume_id=?", volumes[0])
            return original(origin, path, *args, **kwargs)
        with mock.patch.object(link, "_open", meddle):
            self.sync()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT location, note FROM volume_notes"), [("Salon", "pendant l'échange")])
        self.assert_same()

    def test_offline_then_back(self):
        self.seed(self.server)
        self.pair()
        self.sync()
        self.offline = True
        self.phone.sql("UPDATE volume_notes SET location='Train'")
        self.sync(ok=False)
        self.assertIn("injoignable", link.state["error"])
        self.offline = False
        self.sync()
        self.assertEqual(self.server.sql("SELECT location FROM volume_notes"), [("Train",)])

    def test_chosen_covers_follow(self):
        volumes = self.seed(self.server)
        with self.server:
            first = covers.store(volumes[0], PNG)["image"]
        self.pair()
        self.sync()
        with self.phone:
            self.assertEqual(covers.path_of(first.rsplit("/", 1)[1]).read_bytes(), PNG)
            second = covers.store(volumes[1], PNG + b"2")["image"]
        self.sync()
        with self.server:
            self.assertEqual(covers.path_of(second.rsplit("/", 1)[1]).read_bytes(), PNG + b"2")

    def test_mangacollec_catalogue_and_source_choices(self):
        with self.server, db.session() as connection:
            connection.execute("INSERT INTO series(id, title) VALUES('s1', 'Du site')")
            connection.execute("INSERT INTO editions(id, series_id) VALUES('e1', 's1')")
            connection.execute("INSERT INTO volumes(id, edition_id, number) VALUES('v1', 'e1', 1)")
            connection.execute("INSERT INTO possessions VALUES('v1', '2026')")
            connection.execute("INSERT INTO connectors(id, enabled) VALUES('anilist', 1), ('smtp', 1)")
            db.set_meta(connection, "mangacollec_user", "lecteur")
        self.phone.sql("INSERT INTO connectors(id, enabled) VALUES('openlibrary', 1)")
        self.pair()
        self.sync()
        self.assertEqual(self.phone.sql("SELECT volume_id FROM possessions"), [("v1",)])
        self.assertEqual(self.phone.sql("SELECT id FROM connectors ORDER BY id"), [("anilist",), ("openlibrary",)])
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM connectors WHERE id='openlibrary'"), [(0,)])
        self.assertEqual(self.phone.sql("SELECT value FROM meta WHERE key='mangacollec_user'"), [("lecteur",)])
        self.server.sql("DELETE FROM possessions")
        self.sync()
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM possessions"), [(0,)])

    def test_phone_follows_the_mangacollec_account_of_the_server(self):
        self.pair()
        for user in ("premier", "second"):
            with self.server, db.session() as connection:
                db.set_meta(connection, "mangacollec_user", user)
            self.sync()
            self.assertEqual(self.phone.sql("SELECT value FROM meta WHERE key='mangacollec_user'"), [(user,)])
        with self.phone:
            response = TestClient(main.app, cookies={auth.COOKIE: auth.issue(auth.PHONE_USER)}).put(
                "/api/account/integrations", json={"mangacollec_user": "troisieme"}, headers=H)
        self.assertEqual(response.status_code, 409)

    def test_random_edits_always_converge(self):
        """Modifications au hasard des deux côtés : après échange et choix, bases identiques, une dépense par achat."""
        chance = random.Random(26)
        volumes = self.seed(self.server) + self.seed(self.server, "Autre")
        self.pair()
        self.sync()
        actions = (
            lambda v: purchases.buy_volume(v, price=chance.randint(3, 20), purchased_at=f"2026-0{chance.randint(1, 9)}-11"),
            lambda v: purchases.add_copy(v, paid_price=chance.randint(1, 9)),
            lambda v: self.run_sql("INSERT OR REPLACE INTO local_possessions VALUES(?,?,'2026')", v, int(chance.random() < 0.5)),
            lambda v: self.run_sql("DELETE FROM todos WHERE ref_id=?", v),
            lambda v: [purchases.delete_copy(c["id"]) for c in purchases.copies(v)["extra"]],
            lambda v: self.run_sql("UPDATE volume_notes SET location=? WHERE volume_id=?", chance.choice("abc"), v),
            lambda v: self.run_sql("INSERT OR IGNORE INTO list_items(list_id, ref_kind, ref_id) SELECT id, 'volume', ? FROM lists", v),
        )
        for _ in range(25):
            for world in (self.server, self.phone):
                with world:
                    for _ in range(chance.randint(0, 4)):
                        with contextlib.suppress(ValueError, LookupError):
                            chance.choice(actions)(chance.choice(volumes))
            self.sync("suivre")
            with self.phone, contextlib.suppress(LookupError):
                link.resolve(chance.choice(("telephone", "serveur")))
            self.sync("suivre")
        self.assert_same()
        for world in (self.server, self.phone):
            self.assertEqual(world.sql("SELECT COUNT(*) FROM ledger WHERE source='copie' AND source_id NOT IN (SELECT id FROM copies)"), [(0,)])
        totals = [w.sql("SELECT ROUND(SUM(amount), 2) FROM ledger")[0] for w in (self.server, self.phone)]
        self.assertEqual(*totals)

    @staticmethod
    def run_sql(query, *args):
        with db.session() as connection:
            connection.execute(query, args)

    def test_private_values_never_travel(self):
        self.seed(self.server)
        self.pair()
        with self.phone, db.session() as connection:
            for key in ("discord_webhook", "github_token", "calendar_token", "preferences"):
                db.set_meta(connection, key, f"prive-{key}")
        with self.server, db.session() as connection:
            db.set_meta(connection, "smtp_password", "prive-serveur")
        self.requests.clear()
        self.sync()
        self.assertFalse([r for r in self.requests if b"prive-" in r[2]])
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM meta WHERE value LIKE 'prive-serveur%'"), [(0,)])


class PairingTests(LinkBase):
    def test_code_is_single_use_limited_and_expires(self):
        anonymous = TestClient(main.app)
        with self.server:
            def attempt(code):
                return anonymous.post("/api/appareils/associer", headers=H, json={"code": code, "name": "Tél"}).status_code
            self.assertEqual(anonymous.post("/api/appareils/code", headers=H, json={}).status_code, 401)
            self.assertEqual(attempt("AAAA-AAAA"), 403)
            code = devices.new_code()
            self.assertEqual(attempt(code.lower()), 201)
            self.assertEqual(attempt(code), 403)
            devices._failures.clear()
            code = devices.new_code()
            for _ in range(devices.MAX_TRIES):
                self.assertEqual(attempt("AAAA-AAAA"), 403)
            self.assertEqual(attempt(code), 429)  # même un bon code attend : sinon la limite ne servirait à rien
            # Une autre adresse n'est pas gênée, et le code de la première n'a pas été annulé.
            self.assertIsNotNone(devices._use_code(code, "203.0.113.9"))
            devices._failures.clear()
            code = devices.new_code()
            with mock.patch.object(devices.time, "time", return_value=devices.time.time() + devices.CODE_SECONDS + 1):
                self.assertEqual(attempt(code), 403)

    def test_tries_are_limited_by_address_then_for_the_whole_server(self):
        with self.server:
            code = devices.new_code()
            self.assertEqual((len(code), len(set(devices.ALPHABET))), (10, 31))
            for number in range(devices.MAX_TRIES):  # adresses d'un même /64 : une seule source
                self.assertIsNone(devices._use_code("AAAAAAAAAA", f"2001:db8:1:2::{number:x}"))
            with self.assertRaises(devices.TooManyTries):
                devices._use_code(code, "2001:db8:1:2:ffff::1")
            for number in range(devices.MAX_TRIES_ALL - devices.MAX_TRIES):
                self.assertIsNone(devices._use_code("AAAAAAAAAA", f"198.51.{number // 250}.{number % 250}"))
            for _ in range(20):
                with self.assertRaises(devices.TooManyTries):
                    devices._use_code(code, "203.0.113.9")
            self.assertEqual(len(devices._failures), devices.MAX_TRIES_ALL)  # rien de plus en mémoire
            later = devices.time.time() + devices.CODE_SECONDS + 1
            with mock.patch.object(devices.time, "time", return_value=later):
                code = devices.new_code()
                self.assertIsNotNone(devices._use_code(code, "203.0.113.9"))

    def test_token_opens_the_exchange_only_and_can_be_revoked(self):
        self.pair()
        token = json.loads(self.phone.sql("SELECT value FROM meta WHERE key='server_link'")[0][0])["token"]
        with self.server:
            anonymous = TestClient(main.app)
            bearer = {**H, "Authorization": f"Bearer {token}"}
            self.assertNotIn(token, str(self.server.sql("SELECT * FROM devices")))
            for path in ("/api/data", "/api/appareils", "/api/backup/full.sqlite", "/api/settings"):
                self.assertEqual(anonymous.get(path, headers=bearer).status_code, 401, path)
            self.assertEqual(anonymous.post("/api/appareils/echange/lire", headers=H, json={"keys": {}}).status_code, 401)
            self.assertEqual(anonymous.post("/api/appareils/echange/lire", headers=bearer, json={"keys": {"account": ["1"]}}).status_code, 422)
            for changes in ({"account": {"1": {"id": 1}}}, {"meta": {"session_secret": {"key": "session_secret", "value": "x"}}},
                            {"series": {"s": {"id": "s", "title) VALUES(1);--": 1}}}, {"series": {"s": {"id": "autre"}}}):
                answer = anonymous.post("/api/appareils/echange/ecrire", headers=bearer, json={"changes": changes, "expected": {}})
                self.assertEqual(answer.status_code, 422, changes)
            found = self.web.get("/api/appareils").json()
            self.assertEqual([d["name"] for d in found], ["Téléphone Android"])
            self.assertEqual(self.web.delete(f"/api/appareils/{found[0]['id']}", headers=H).status_code, 200)
        self.sync(ok=False)
        self.assertIn("associez-le de nouveau", link.state["error"])

    def test_leaving_keeps_the_collection_and_revokes_the_token(self):
        self.add(self.server, "Gardée")
        self.pair()
        self.sync()
        with self.phone:
            link.leave()
            self.assertFalse(link.linked())
        self.assertEqual(self.phone.sql("SELECT title FROM series"), [("Gardée",)])
        self.assertEqual(self.server.sql("SELECT COUNT(*) FROM devices"), [(0,)])

    def test_other_schema_is_refused_before_any_write(self):
        self.add(self.phone, "Du téléphone")
        self.pair()
        with self.phone, mock.patch.object(link.migrations, "LATEST", migrations.LATEST):
            answer = {"schema_version": migrations.LATEST - 1, "version": "0.1", "digests": {}}
            with self.assertRaisesRegex(link.LinkError, "mettez l'application à jour"):
                link._call(link.current(), "POST", "/api/appareils/echange/comparer", answer)

    def test_older_application_waits_for_its_update_without_losing_anything(self):
        self.add(self.server, "Du serveur")
        self.pair()
        self.sync()
        self.add(self.phone, "Saisie hors ligne")
        for shift, side, text in ((-1, "application", "mettez l'application à jour"), (1, "serveur", "mettez le serveur à jour")):
            with self.subTest(side), mock.patch.object(link, "migrations", mock.Mock(LATEST=migrations.LATEST + shift)):
                self.requests.clear()
                self.sync(ok=False)
                self.assertEqual([r[1] for r in self.requests], ["/api/appareils/echange/comparer", "/api/mobile"])  # rien d'envoyé
                with self.phone:
                    shown = link.link_state()
                self.assertEqual(shown["outdated"], side)
                self.assertIn(text, shown["error"])
                self.assertIn("Vos modifications restent sur ce téléphone", shown["error"])
                self.assertEqual({r[0] for r in self.phone.sql("SELECT title FROM series")}, {"Du serveur", "Saisie hors ligne"})
        self.sync()  # mise à jour faite : la saisie part
        self.assertIsNone(link.state["outdated"])
        self.assertEqual({r[0] for r in self.server.sql("SELECT title FROM series")}, {"Du serveur", "Saisie hors ligne"})

    def test_backup_without_secrets_drops_links_and_devices(self):
        self.pair()
        for world, table in ((self.phone, "meta WHERE key='server_link'"), (self.server, "devices")):
            with world:
                copy = Path(self.directory.name) / "copie.db"
                copy.write_bytes(backup.sqlite_bytes(include_secrets=False))
                import sqlite3
                with contextlib.closing(sqlite3.connect(copy)) as opened:
                    self.assertEqual(opened.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

    def test_addresses(self):
        self.assertEqual(link.normalize(" 192.168.1.10:10020/login "), "https://192.168.1.10:10020")
        self.assertEqual(link.normalize("https://Manga.example.org:443"), "https://manga.example.org")
        for bad in ("http://192.168.1.10", "https://a:b@c", "javascript:alert(1)", "https://", "ftp://x", "a b"):
            with self.assertRaises(link.LinkError, msg=bad):
                link.normalize(bad)


class LateWriteTests(LinkBase):
    def test_a_write_made_while_an_exchange_ends_leaves_at_once(self):
        """Pas à la vérification suivante, cinq minutes plus tard."""
        self.pair()
        self.add(self.phone, "Première")
        asked = mock.Mock()
        with mock.patch.object(link, "trigger", asked):
            with mock.patch.object(link, "_exchange_covers", lambda _link: library.create_series(title="Pendant l'échange", publisher="Éditeur fictif", released=1, owned="1-1")):
                self.sync()
            asked.assert_called_once()
            self.sync()
            self.sync()  # rien n'a changé : aucun échange de plus
            asked.assert_called_once()
        self.assert_same()


class PhoneModeTests(LinkBase):
    def test_no_account_but_nothing_without_the_session(self):
        with self.phone:
            anonymous = TestClient(main.app)
            for path in ("/", "/health", "/login", "/api/mobile", "/api/data", "/assets/style.css"):
                self.assertEqual(anonymous.get(path, follow_redirects=False).status_code, 403, path)
            self.assertFalse(auth.verify_password(auth.PHONE_USER, ""))
            anonymous.cookies.set(auth.COOKIE, auth.issue(auth.PHONE_USER))
            self.assertEqual(anonymous.get("/").status_code, 200)
            self.assertEqual(anonymous.get("/api/liaison").json()["linked"], False)
        with self.server:
            self.assertFalse(self.web.get("/api/liaison").json()["linked"])  # un serveur peut aussi se relier à un autre

    def test_uid_survives_a_personal_backup(self):
        self.phone.sql("INSERT INTO loans(volume_id, borrower, lent_at) VALUES('v', 'Ami', '2026')")
        before = self.phone.sql("SELECT uid FROM loans")
        self.assertRegex(before[0][0], "^[0-9a-f]{32}$")
        with self.phone:
            backup.restore_personal(json.loads(json.dumps(backup.personal_json())))
        self.assertEqual(self.phone.sql("SELECT uid FROM loans"), before)


if __name__ == "__main__":
    unittest.main()
