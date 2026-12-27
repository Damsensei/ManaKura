"""Lot 6 de l'audit 2026-12 : sauvegardes automatiques sans secrets, purge des copies d'avant
migration, refus d'une base plus récente que le code, proxy de confiance, calendrier typé."""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timezone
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


class FailingMigration(Base):
    """Migration qui échoue à chaque démarrage : la copie d'origine reste, la base n'est pas recopiée pour rien."""

    def setUp(self):
        super().setUp()
        self.fill()
        with db.session() as connection:
            db.set_meta(connection, "schema_version", str(migrations.LATEST - 3))
        db.reset_for_tests()

    def names(self):
        return sorted(p.name for p in self.nas.iterdir())

    def start(self, broken=True, stamp=None, action=lambda: db.session().__enter__()):
        def fail(_connection):
            raise RuntimeError("panne")
        steps = [(n, fail if broken and n == migrations.LATEST else f) for n, f in migrations.MIGRATIONS]
        db.reset_for_tests()
        with mock.patch.object(migrations, "MIGRATIONS", steps), mock.patch.object(migrations.timeutil, "now") as now:
            now.return_value = datetime.strptime(stamp or "20261227-120000", "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
            if not broken:
                with db.session() as connection:
                    return migrations.current_version(connection)
            with self.assertLogs("mangatrack.migrations", "ERROR"), self.assertRaises(RuntimeError):
                action()

    def test_unchanged_base_is_copied_once(self):
        for second in range(8):
            self.start(stamp=f"20261227-12000{second}")
        old, middle = migrations.LATEST - 3, migrations.LATEST - 1
        self.assertEqual(self.names(), [f"pre-migration-v{old}-20261227-120000-principale.db", f"pre-migration-v{middle}-20261227-120001-principale.db"])
        self.assertEqual(self.start(broken=False), migrations.LATEST)
        self.assertEqual(len(self.names()), 2)

    def test_origin_survives_even_if_the_base_changes_every_time(self):
        origin = f"pre-migration-v{migrations.LATEST - 3}-20261227-120000-principale.db"
        for second in range(9):
            self.start(stamp=f"20261227-12000{second}")
            with closing(sqlite3.connect(config.DB_PATH)) as connection, connection:
                connection.execute("INSERT OR REPLACE INTO meta VALUES('essai', ?)", (str(second),))
            self.start(stamp=f"20261227-12000{second}", action=backup.run_scheduled)  # la purge de nuit non plus
            self.assertIn(origin, self.names())
        self.assertLessEqual(len([n for n in self.names() if n.startswith("pre-migration")]), dbcopy.PRE_MIGRATION_KEEP + 2)
        self.start(broken=False, stamp="20261227-120100")
        backup.run_scheduled()  # aboutie : règle ordinaire
        self.assertNotIn(origin, self.names())

    def test_truncated_copy_is_neither_reused_nor_left(self):
        self.start()
        good = self.nas / self.names()[0]
        size = good.stat().st_size
        with closing(sqlite3.connect(config.DB_PATH)) as connection, connection:
            connection.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(migrations.LATEST - 3),))
        good.write_bytes(good.read_bytes()[:size // 2])
        self.start(stamp="20261227-120009")
        self.assertIn(f"pre-migration-v{migrations.LATEST - 3}-20261227-120009-principale.db", self.names())
        self.assertFalse([n for n in self.names() if n.endswith(".part")])


class InterruptedCopy(Base):
    """Dossier copie-xxxxxxxx laissé par un arrêt brutal : il contient la base avec ses secrets."""

    def setUp(self):
        super().setUp()
        self.fill()
        self.data = Path(config.DB_PATH).parent

    def folder(self, name, *files, age=0):
        path = self.data / name
        path.mkdir()
        for file in files:
            (path / file).write_bytes(b"")
        if age:
            for item in (*path.iterdir(), path):
                os.utime(item, (time.time() - age,) * 2)
        return path

    def restart(self):
        db.reset_for_tests()
        with db.session():
            pass

    def test_only_an_abandoned_one_is_erased(self):
        erased = [self.folder("copie-abcd1234", "verrou.db", "copy.db", "copy.db-journal"), self.folder("copie-abcd_234", "copy.db", age=7200)]
        kept = [self.folder("copie-abcd1235", "copy.db"),                    # sans verrou et récent : peut-être en cours
                self.folder("copie-abcd1236", "verrou.db", "photo.png"),     # contenu inconnu
                self.folder("copie-de-la-base", "verrou.db", "copy.db"),     # nom choisi par quelqu'un
                self.folder("Copie-abcd1237x", "verrou.db"), self.data / "copie-abcd1238"]
        kept[-1].write_bytes(b"un fichier")
        self.restart()
        self.assertEqual([p.exists() for p in erased], [False, False])
        self.assertEqual([p.exists() for p in kept], [True] * len(kept))

    def test_real_stop_during_the_copy(self):
        """Un autre processus copie : son dossier est respecté tant qu'il vit, effacé après son arrêt brutal."""
        code = ("import sys, time; from pathlib import Path; from app import migrations\n"
                "with migrations._staging(Path(sys.argv[1])) as folder:\n"
                "    (folder / 'copy.db').write_bytes(b'secret'); print(folder.name, flush=True); time.sleep(60)")
        with subprocess.Popen([sys.executable, "-c", code, str(self.data)], stdout=subprocess.PIPE, text=True,
                              cwd=Path(__file__).resolve().parents[1]) as other:
            try:
                folder = self.data / other.stdout.readline().strip()
                self.assertTrue((folder / "copy.db").is_file())
                self.restart()
                self.assertTrue((folder / "copy.db").is_file())
            finally:
                other.kill()
                other.wait()
        self.restart()
        self.assertFalse(folder.exists())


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
