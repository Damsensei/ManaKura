"""Fichiers et requêtes sous l'ancien nom du projet (app/legacy.py) : relus sans perte, plus jamais écrits."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from starlette.datastructures import Headers

from app import access, legacy, transfer_csv, vault
from tests.test_features import Base

ROOT = Path(__file__).resolve().parent.parent


class LegacyTests(unittest.TestCase):
    def test_former_csv_is_ours(self):
        for mark in (legacy.CSV_MARK, transfer_csv.MARK):
            headers, rows, _ = transfer_csv.read(f"{mark};Identifiant;Série\r\nserie;s1;Lame\r\n".encode())
            self.assertTrue(transfer_csv.is_ours(headers))
            self.assertEqual((headers[0], len(rows)), (transfer_csv.MARK, 1))

    def test_oldest_files_go_first_whatever_their_name(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("mangatrack-20261201-0300.db", "mangatrack-20261202-0300.db", "manakura-20261203-0300.db", "autre.db"):
                (Path(folder) / name).touch()
            found = sorted(legacy.glob(folder, "manakura-*.db"), key=lambda p: p.name.split("-", 1)[1])
            self.assertEqual([p.name for p in found], ["mangatrack-20261201-0300.db", "mangatrack-20261202-0300.db", "manakura-20261203-0300.db"])
            self.assertEqual(len(legacy.glob(folder, "*")), 4)  # jamais deux fois le même

    def test_former_header(self):
        request = lambda **h: SimpleNamespace(headers=Headers({k.replace("_", "-"): v for k, v in h.items()}))
        self.assertEqual(legacy.header(request(x_mangatrack_collection="a"), access.HEADER), "a")
        self.assertEqual(legacy.header(request(x_mangatrack_collection="a", x_manakura_collection="b"), access.HEADER), "b")
        self.assertIsNone(legacy.header(request(), access.HEADER))

    def test_the_former_name_lives_in_one_place(self):
        """Tout le reste du dépôt porte le nom actuel."""
        listed = subprocess.run(["git", "grep", "-Ili", "mangatrack"], cwd=ROOT, capture_output=True, text=True, check=False)
        if listed.returncode > 1:
            self.skipTest("dépôt Git absent")
        self.assertLessEqual(set(listed.stdout.split()), {"app/legacy.py", "tests/test_legacy.py"})


class FormerArchiveTests(Base):
    def test_former_archive_format_is_opened(self):
        self.assertIn(legacy.VAULT_FORMAT, vault.FORMATS)
