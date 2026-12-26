"""Socle des collections séparées : un fichier par collection, contexte propagé, base historique inchangée."""
import tempfile
import threading
import unittest
from pathlib import Path

from app import config, db, registry


class CollectionCoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.saved = config.DATA_DIR, config.DB_PATH
        config.DATA_DIR = Path(self.directory.name)
        config.DB_PATH = config.DATA_DIR / "mangatrack.db"
        db.reset_for_tests()

    def tearDown(self):
        db.reset_for_tests()
        config.DATA_DIR, config.DB_PATH = self.saved
        self.directory.cleanup()

    def test_collections_do_not_share_rows(self):
        other = "a" * 16
        with db.session() as connection:
            connection.execute("INSERT INTO local_possessions VALUES('v1',1,NULL)")
            first = db.data_version(connection)
        with db.use(other), db.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM local_possessions").fetchone()[0], 0)
            self.assertNotEqual(db.data_version(connection), first)
        self.assertEqual(db.COLLECTION.get(), db.DEFAULT)
        self.assertTrue((config.DATA_DIR / "collections" / other / "mangatrack.db").is_file())

    def test_background_thread_keeps_the_collection(self):
        seen, done = [], threading.Event()

        def work():
            seen.append(db.COLLECTION.get())
            done.set()
        with db.use("b" * 16):
            db.spawn(work)
        self.assertTrue(done.wait(5))
        self.assertEqual(seen, ["b" * 16])

    def test_identifier_never_becomes_a_path(self):
        for bad in ("../x", "a" * 15, "A" * 16, "a" * 16 + "\n", ""):
            if bad:
                with self.subTest(bad), self.assertRaises(ValueError):
                    db.path(bad)

    def test_existing_base_becomes_the_owner_collection(self):
        with registry.session() as connection:
            row = connection.execute("SELECT c.id, u.role, u.kind FROM collections c JOIN users u ON u.id=c.owner_id").fetchall()
        self.assertEqual([tuple(r) for r in row], [(db.DEFAULT, "admin", "historique")])
        self.assertEqual(db.path(), config.DB_PATH)


if __name__ == "__main__":
    unittest.main()
