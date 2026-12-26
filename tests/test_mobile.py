"""Application Android : fiche publique, téléchargement de l'APK et cohérence du fichier livré."""
import hashlib
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import config, main, mobile
from tests.test_features import Base

ROOT = Path(__file__).resolve().parents[1]


class MobileApiTests(Base):
    def test_info_is_public_and_lists_offline_files(self):
        response = TestClient(main.app).get("/api/mobile")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body["app"], body["version"]), ("MangaTrack", config.APP_VERSION))
        self.assertEqual(body["shell"]["version"], main.ASSET_VERSION)
        self.assertIn("/assets/v4/core/android.js", body["shell"]["urls"])
        for url in body["shell"]["urls"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_page_version_is_readable_by_the_app(self):
        """Même motif que Shell.kt : sans lui, aucune copie hors ligne."""
        found = re.search(r'name="app-version" content="[^"]*· ([0-9a-f]{10})"', self.client.get("/").text)
        self.assertEqual(found.group(1), main.ASSET_VERSION)

    def test_apk_download_without_session(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(mobile, "DIRECTORY", Path(folder)):
            anonymous = TestClient(main.app)
            self.assertIsNone(anonymous.get("/api/mobile").json()["apk"])
            self.assertEqual(anonymous.get(mobile.APK_URL).status_code, 404)
            (Path(folder) / "MangaTrack.apk").write_bytes(b"apk")
            (Path(folder) / "MangaTrack.json").write_text('{"version": "0.10.0", "code": 1000, "sha256": "ab"}')
            self.assertEqual(anonymous.get("/api/mobile").json()["apk"],
                             {"version": "0.10.0", "code": 1000, "sha256": "ab", "size": 3, "url": "/telecharger/MangaTrack.apk"})
            response = anonymous.get(mobile.APK_URL)
            self.assertEqual(response.content, b"apk")
            self.assertEqual(response.headers["content-type"], "application/vnd.android.package-archive")


class DeliveredApkTests(unittest.TestCase):
    def test_apk_matches_its_sheet_and_the_sources(self):
        path = mobile.apk_path()
        self.assertIsNotNone(path, "app/apk/MangaTrack.apk manquant : lancer android/publier.ps1")
        sheet = json.loads((mobile.DIRECTORY / "MangaTrack.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sheet["sha256"])
        gradle = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn(f"versionCode = {sheet['code']}\n", gradle.replace("\r\n", "\n"))
        self.assertIn(f'versionName = "{sheet["version"]}"', gradle)
        self.assertIn("AndroidManifest.xml", zipfile.ZipFile(path).namelist())


if __name__ == "__main__":
    unittest.main()
