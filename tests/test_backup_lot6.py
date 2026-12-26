"""Lot 6 de l'audit 2026-12 : sauvegardes automatiques sans secrets, purge des copies d'avant
migration, refus d'une base plus récente que le code, proxy de confiance, calendrier typé."""
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, backup, config, db, dbcopy, migrations, runtime
from app import main as app_main

H = {"X-Requested-With": "fetch"}
SECRET = "valeur-secrete-fictive"


class Base(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.nas = root / "nas"
        self.nas.mkdir()
        self.saved = {k: getattr(config, k) for k in ("DATA_DIR", "DB_PATH", "SESSION_SECRET", "COOKIE_SECURE", "ADMIN_HASH", "ADMIN_USER")}
        config.DATA_DIR, config.DB_PATH = root / "data", root / "data" / "test.db"
        config.SESSION_SECRET, config.COOKIE_SECURE, config.ADMIN_HASH = "k" * 40, False, ""
        self.env = mock.patch.dict(os.environ, {"BACKUP_DIR": str(self.nas)})
        self.env.start()
        db.reset_for_tests()

    def tearDown(self):
        db.reset_for_tests()
        self.env.stop()
        for key, value in self.saved.items():
            setattr(config, key, value)
        self.directory.cleanup()

    def fill(self):
        with db.session() as connection:
            for key in runtime.SECRET_KEYS:
                db.set_meta(connection, key, "3" if key == "session_version" else f"{SECRET}-{key}")
            connection.execute("INSERT INTO series(id, title) VALUES('local-1', 'Série fictive')")
        auth.create_account("lecteur", "un-long-mot-de-passe")

    def install(self, path):
        """Restauration de la procédure documentée : application arrêtée, fichier remplacé."""
        db.reset_for_tests()
        for suffix in ("-wal", "-shm"):
            Path(str(config.DB_PATH) + suffix).unlink(missing_ok=True)
        Path(config.DB_PATH).write_bytes(Path(path).read_bytes())

    def assert_clean(self, path):
        self.assertNotIn(SECRET.encode(), Path(path).read_bytes())
        with closing(sqlite3.connect(path)) as copy:
            self.assertEqual(copy.execute("SELECT COUNT(*) FROM account").fetchone()[0], 0)
            self.assertEqual(copy.execute("SELECT title FROM series").fetchone()[0], "Série fictive")


class AutomaticBackups(Base):
    def test_nightly_backup_has_no_secret_and_live_database_keeps_them(self):
        self.fill()
        stamp = backup.run_scheduled()
        self.assert_clean(self.nas / f"mangatrack-{stamp}.db")
        self.assertNotIn(SECRET, (self.nas / f"mangatrack-{stamp}.json").read_text(encoding="utf-8"))
        self.assertEqual(runtime.github_token(), f"{SECRET}-github_token")
        self.assertFalse(auth.setup_needed())

    def test_pre_migration_backup_has_no_secret_and_leaves_no_working_copy(self):
        self.fill()
        with db.session() as connection:
            connection.execute("UPDATE meta SET value='15' WHERE key='schema_version'")
            connection.commit()
            report = migrations.apply(connection, config.DB_PATH)
        self.assertEqual(Path(report["backup"]).parent, self.nas)
        self.assert_clean(report["backup"])
        self.assertEqual(list(config.DATA_DIR.glob("copie-*")), [])
        self.assertFalse(auth.setup_needed())

    def test_restored_copy_gets_new_secret_and_setup_assistant(self):
        self.fill()
        stamp = backup.run_scheduled()
        self.install(self.nas / f"mangatrack-{stamp}.db")
        config.SESSION_SECRET = ""
        auth.ensure_session_secret()
        self.assertGreaterEqual(len(config.SESSION_SECRET), 48)
        self.assertNotIn(SECRET, config.SESSION_SECRET)
        self.assertTrue(auth.setup_needed())

    def test_restore_with_mounted_secret_does_not_revive_revoked_sessions(self):
        config.ADMIN_USER, config.ADMIN_HASH = "admin", auth.hash_password("un-long-mot-de-passe")
        with db.session():
            pass
        cookie = auth.issue("admin")
        self.assertEqual(auth.read(cookie), "admin")
        auth.revoke_sessions()
        self.assertIsNone(auth.read(cookie))
        stamp = backup.run_scheduled()
        self.install(self.nas / f"mangatrack-{stamp}.db")
        auth.ensure_session_secret()
        self.assertIsNone(auth.read(cookie))
        fresh = auth.issue("admin")
        auth.ensure_session_secret()  # redémarrage suivant : les sessions sont conservées
        self.assertEqual(auth.read(fresh), "admin")

    def test_old_backup_with_secrets_is_still_accepted(self):
        self.fill()
        old = self.nas / "ancienne.db"
        old.write_bytes(backup.sqlite_bytes(include_secrets=True))
        self.install(old)
        auth.ensure_session_secret()
        self.assertFalse(auth.setup_needed())
        self.assertEqual(auth.session_version(), 3)


class PreMigrationPurge(Base):
    def test_keeps_latest_by_date_and_ignores_other_files(self):
        names = [f"pre-migration-v{v}-202612{d:02d}-120000.db" for v, d in ((9, 1), (10, 2), (8, 3), (11, 4), (12, 5), (9, 6), (13, 7))]
        others = ["pre-migration-a-garder.db", "mangatrack-20261201-0400.db", "pre-restore-20261201-120000-000000.db"]
        for name in names + others:
            (self.nas / name).write_bytes(b"x")
        dbcopy.purge_pre_migration(self.nas)
        self.assertEqual({p.name for p in self.nas.iterdir()}, set(names[2:] + others))

    def test_nightly_run_purges_both_folders(self):
        local = config.DATA_DIR / "backups"
        local.mkdir(parents=True)
        for folder in (self.nas, local):
            for day in range(1, 9):
                (folder / f"pre-migration-v9-202611{day:02d}-120000.db").write_bytes(b"x")
        backup.run_scheduled()
        for folder in (self.nas, local):
            self.assertEqual(len(list(folder.glob("pre-migration-*.db"))), dbcopy.PRE_MIGRATION_KEEP)


class NewerDatabase(Base):
    def test_newer_database_is_refused_and_untouched(self):
        self.fill()
        with db.session() as connection:
            connection.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(migrations.LATEST + 1),))
            connection.execute("DROP TABLE bug_reports")  # serait recréée par SCHEMA si l'ouverture écrivait
        db.reset_for_tests()
        with self.assertLogs("mangatrack.migrations", "CRITICAL"), self.assertRaises(migrations.DatabaseTooRecent):
            with TestClient(app_main.app):
                pass
        with closing(sqlite3.connect(config.DB_PATH)) as raw:
            self.assertEqual(raw.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='bug_reports'").fetchone()[0], 0)
            self.assertEqual(raw.execute("SELECT COUNT(*) FROM series").fetchone()[0], 1)


class ProxyAndCalendar(Base):
    def test_only_private_addresses_are_trusted_proxies(self):
        from uvicorn.middleware.proxy_headers import _TrustedHosts
        dockerfile = (Path(__file__).parents[1] / "Dockerfile").read_text(encoding="utf-8")
        self.assertNotIn("--forwarded-allow-ips", dockerfile)
        trusted = _TrustedHosts(re.search(r'FORWARDED_ALLOW_IPS="([^"]+)"', dockerfile).group(1))
        for address in ("127.0.0.1", "172.18.0.3", "192.168.32.2", "10.1.2.3"):
            self.assertIn(address, trusted)
        for address in ("203.0.113.9", "172.32.0.1", "2001:db8::1"):
            self.assertNotIn(address, trusted)

    def test_calendar_action_is_validated(self):
        auth.create_account("lecteur", "un-long-mot-de-passe")
        client = TestClient(app_main.app)
        client.cookies.set(auth.COOKIE, auth.issue("lecteur"))
        token = client.post("/api/calendar", headers=H, json={}).json()["token"]
        self.assertTrue(token)
        # Avant : toute action inconnue régénérait l'adresse et cassait les abonnements.
        for bad in ({"action": "disabled"}, {"action": 1}, []):
            self.assertEqual(client.post("/api/calendar", headers=H, json=bad).status_code, 422)
        self.assertEqual(client.get("/api/calendar").json()["token"], token)
        self.assertIsNone(client.post("/api/calendar", headers=H, json={"action": "disable"}).json()["token"])


if __name__ == "__main__":
    unittest.main()
