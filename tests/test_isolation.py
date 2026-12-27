"""Relecture des droits de décembre 2026 : une régression par test. Aucun réseau : noms et connexions simulés."""
import io
import json
import smtplib
import socket
import sqlite3
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest import mock

from app import access, auth, backup, db, dbcopy, devices, exports, mangacollec, migrations, pricing, records, registry, shops
from tests.test_access import ISBN, PASSWORD, AccessBase, on

SERVER = {"host": "smtp.example.org", "port": 587, "security": "none", "sender": "moi@example.org"}


def resolves(*addresses):
    return lambda host, port, **_: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addresses]


class PoolTests(AccessBase):
    def setUp(self):
        super().setUp()
        _, lea = self.account("lea")
        self.collection = registry.visible(lea)[0]["id"]

    def test_pool_task_keeps_collection_read_only_and_visitor(self):
        def seen():
            return db.COLLECTION.get(), db.READ_ONLY.get(), shops.VISITOR.get()

        visitor, read_only = shops.VISITOR.set({"User-Agent": "Essai"}), db.READ_ONLY.set(True)
        try:
            with db.use(self.collection), ThreadPoolExecutor(2) as pool:
                found = [f.result() for f in [pool.submit(shops.bound(seen)) for _ in range(4)]]
        finally:
            db.READ_ONLY.reset(read_only)
            shops.VISITOR.reset(visitor)
        self.assertEqual(found, [(self.collection, True, {"User-Agent": "Essai"})] * 4)

    def test_tasks_run_at_the_same_time(self):
        together = threading.Barrier(2, timeout=5)
        with ThreadPoolExecutor(2) as pool:
            for future in [pool.submit(shops.bound(together.wait)) for _ in range(2)]:
                future.result()

    def test_every_price_pool_task_is_bound(self):
        """Toutes les tâches confiées à un pool par pricing.py passent par `bound`."""
        source = Path(pricing.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("pool.submit("), 2)
        self.assertEqual(source.count("pool.submit(shops.bound("), 2)


class PreMigrationCopyTests(AccessBase):
    STAMP = "20261201-120000"

    def copies(self, folder):
        return sorted(p.name for p in Path(folder).glob("pre-migration-*.db"))

    def test_same_second_copies_do_not_overwrite_each_other(self):
        other = self.new_collection(self.admin, "Autre")
        with tempfile.TemporaryDirectory() as nas, mock.patch.dict("os.environ", BACKUP_DIR=nas), \
                mock.patch.object(migrations.timeutil, "now") as now:
            now.return_value.strftime.return_value = self.STAMP
            for collection in (db.DEFAULT, other, other):
                with db.use(collection), db.session() as connection:
                    db.set_meta(connection, "essai", collection)
                    target = migrations.backup_before(connection, db.path(), 21)
                with closing(sqlite3.connect(target)) as copy:
                    self.assertEqual(copy.execute("SELECT value FROM meta WHERE key='essai'").fetchone(), (collection,))
            start = f"pre-migration-v21-{self.STAMP}-"
            self.assertEqual(self.copies(nas), sorted([f"{start}principale.db", f"{start}{other}.db", f"{start}{other}-2.db"]))

    def test_each_collection_purges_its_own_copies(self):
        ids = ["a" * 16, "1" * 16]
        with tempfile.TemporaryDirectory() as nas:
            old = [f"pre-migration-v9-202611{d:02d}-120000.db" for d in range(1, 8)]
            named = {c: [f"pre-migration-v21-202612{d:02d}-120000-{c}.db" for d in range(1, 8)] for c in (*ids, db.DEFAULT)}
            for name in [*old, *(n for names in named.values() for n in names)]:
                (Path(nas) / name).write_bytes(b"x")
            dbcopy.purge_pre_migration(nas, ids[0])
            self.assertEqual(self.copies(nas), sorted([*old, *named[ids[0]][-5:], *named[ids[1]], *named[db.DEFAULT]]))
            with db.use(ids[1]), mock.patch.dict("os.environ", BACKUP_DIR=nas):
                backup.run_scheduled()
            self.assertEqual(self.copies(nas), sorted([*old, *named[ids[0]][-5:], *named[ids[1]][-5:], *named[db.DEFAULT]]))
            dbcopy.purge_pre_migration(nas)  # collection par défaut : ses copies et les anciens noms, plus anciens
            self.assertEqual(self.copies(nas), sorted(n for names in named.values() for n in names[-5:]))


class PairingCodeTests(AccessBase):
    def test_code_dies_with_the_account_even_if_reactivated(self):
        client, lea = self.account("lea")
        made = client.post("/api/appareils/code", json={})
        self.assertLess(made.status_code, 300, made.text)
        mine = devices.new_code()  # celui de l'administrateur n'est pas touché
        for disabled in (True, False):
            self.assertEqual(self.admin.patch(f"/api/comptes/{lea}", json={"disabled": disabled}).status_code, 200)
        pair = lambda code: self.connect().post("/api/appareils/associer", json={"code": code, "name": "Tél"}).status_code  # noqa: E731
        self.assertEqual(pair(made.json()["code"]), 403)
        self.assertEqual(pair(mine), 201)


class SetupTests(AccessBase):
    def test_nothing_about_the_account_once_installed(self):
        with db.session() as connection:
            db.set_meta(connection, "mangacollec_user", "pseudo-fictif")
        self.assertEqual(self.connect().get("/api/setup").json(), {"needed": False})


class PasswordAttemptsTests(AccessBase):
    def test_limited_like_the_login(self):
        lea, _ = self.account("lea")
        for client in (self.admin, lea):
            attempt = lambda current: client.post("/api/account/password", json={"current": current, "new": "un-nouveau-mot-de-passe"})  # noqa: B023,E731
            codes = [attempt("faux").status_code for _ in range(auth.MAX_FAILURES + 1)]
            self.assertEqual(codes, [403] * auth.MAX_FAILURES + [429])
            self.assertEqual(attempt(PASSWORD).status_code, 429)
        auth._failures.clear()
        self.assertEqual(attempt(PASSWORD).status_code, 200)


class PrivateMailServerTests(AccessBase):
    def setUp(self):
        super().setUp()
        self.lea, lea = self.account("lea")
        self.collection = registry.visible(lea)[0]["id"]

    def save(self, client, host, *addresses):
        with mock.patch.object(socket, "getaddrinfo", resolves(*addresses)):
            return client.put("/api/account/smtp", json={**SERVER, "host": host})

    def test_member_cannot_save_a_private_server(self):
        for host, address in (("127.0.0.1", "127.0.0.1"), ("relais.example.org", "192.168.1.5"), ("a.example.org", "169.254.169.254"),
                              ("b.example.org", "240.0.0.1"), ("c.example.org", "::1"), ("nas.lan", "93.184.216.34")):
            self.assertEqual(self.save(self.lea, host, address).status_code, 422, host)
        self.assertEqual(self.save(self.lea, "mixte.example.org", "93.184.216.34", "10.0.0.1").status_code, 422)
        self.assertEqual(self.save(self.lea, "smtp.example.org", "93.184.216.34").status_code, 200)

    def test_admin_keeps_the_local_relay(self):
        self.assertEqual(self.save(self.admin, "127.0.0.1", "127.0.0.1").status_code, 200)
        with mock.patch.object(smtplib, "SMTP") as opened:
            exports.send_mail(["a@example.org"], "Objet", "Texte")
        self.assertEqual(opened.call_args.args, ("127.0.0.1", 587))

    def test_name_is_checked_again_when_connecting(self):
        """Le nom enregistré était public, il répond maintenant une adresse interne."""
        reached = []

        def connect(address, *_args, **_kwargs):
            reached.append(address)
            raise ConnectionRefusedError

        for security in ("none", "ssl"):
            with db.use(self.collection), db.session() as connection:
                db.set_meta(connection, "smtp_settings", json.dumps({**SERVER, "security": security}))
            for address, error, expected in (("10.0.0.1", RuntimeError, []), ("93.184.216.34", ConnectionRefusedError, [("93.184.216.34", 587)])):
                reached.clear()
                with self.subTest(security, address=address), db.use(self.collection), mock.patch.object(socket, "create_connection", connect), \
                        mock.patch.object(socket, "getaddrinfo", resolves(address)):
                    with self.assertRaises(error):
                        exports.send_mail(["a@example.org"], "Objet", "Texte")
                    self.assertEqual(reached, expected)


    def test_server_without_ipv6_reaches_the_next_address(self):
        tried = []

        def connect(address, *_args, **_kwargs):
            tried.append(address[0])
            raise OSError(101, "Network is unreachable") if ":" in address[0] else ConnectionRefusedError()

        for security in ("none", "ssl"):
            tried.clear()
            with db.use(self.collection), db.session() as connection:
                db.set_meta(connection, "smtp_settings", json.dumps({**SERVER, "security": security}))
            with self.subTest(security), db.use(self.collection), mock.patch.object(socket, "create_connection", connect), \
                    mock.patch.object(socket, "getaddrinfo", resolves("2606:2800:220:1::1", "93.184.216.34")), self.assertRaises(ConnectionRefusedError):
                exports.send_mail(["a@example.org"], "Objet", "Texte")
            self.assertEqual(tried, ["2606:2800:220:1::1", "93.184.216.34"])


class SourceProfileTests(AccessBase):
    """Le profil lu chez la source peut contenir une adresse e-mail : elle ne sort d'aucune lecture."""
    EMAIL = "marque-email@example.org"

    def setUp(self):
        super().setUp()
        self.volumes = self.fill(db.DEFAULT)
        with db.session() as connection:  # profil entier, comme l'enregistraient les versions précédentes
            db.set_meta(connection, "user", json.dumps({"username": "pseudo", "email": self.EMAIL}))
            db.set_meta(connection, "gift_token", "cadeaux")
            db.set_meta(connection, "calendar_token", "calendrier")

    def test_no_reading_gives_it_to_anyone(self):
        reader, contributor = self.account("lea"), self.account("tom")
        for (_, who), role in ((reader, "lecteur"), (contributor, "contributeur")):
            self.assertEqual(self.admin.put(f"/api/collections/{db.DEFAULT}/membres/{who}", json={"role": role}).status_code, 200)
        # Copie de sa propre base, demandée par le propriétaire.
        backups = {"GET /api/backup/full.sqlite"}
        for role, client in (("lecteur", reader[0]), ("contributeur", contributor[0]), ("proprietaire", self.admin)):
            shown = client.get("/api/data", headers=on(db.DEFAULT))
            self.assertEqual((shown.status_code, len(shown.json()["volumes"])), (200, 3))
            self.assertNotIn("user", shown.json())
            found = set()
            for route in access.ROUTES:
                method, path = route.split(" ")
                if method != "GET" and "diagnostics" not in path:
                    continue
                path = path.replace("{volume_id}", self.volumes[0]).replace("{isbn}", ISBN).replace("{kind}", "md")
                path = path.replace("{token}", "cadeaux" if "gift" in path else "calendrier")
                response = client.request(method, path, headers=on(db.DEFAULT), json=None if method == "GET" else {})
                bodies = [response.content]
                if response.content[:2] == b"PK":
                    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                        bodies = [archive.read(n) for n in archive.namelist()]
                if any(self.EMAIL.encode() in body for body in bodies):
                    found.add(route)
            self.assertEqual(found, backups if role == "proprietaire" else set(), role)

    def test_phone_receives_the_name_only(self):
        with db.session() as connection:
            sent = records.read(connection, {"meta": ["user"]})["meta"]["user"]["value"]
        self.assertEqual(json.loads(sent), {"username": "pseudo"})

    def test_a_new_sync_keeps_the_name_only(self):
        store = {"publicCollection": {"p": [[[], []]]}, "publicUser": {"p": {"username": "p", "email": self.EMAIL}}}
        self.assertEqual(mangacollec.parse_collection(store, "p")["user"], {"username": "p"})
