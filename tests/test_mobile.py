"""Application Android : fiche publique, téléchargement de l'APK et cohérence du fichier livré."""
import hashlib
import json
import subprocess
import sys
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
    def test_info_is_public_and_says_it_can_sync(self):
        response = TestClient(main.app).get("/api/mobile")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body["app"], body["version"]), ("ManaKura", config.APP_VERSION))
        self.assertIs(body["sync"], True)

    def test_every_offline_file_of_the_service_worker_is_served(self):
        for url in main.shell_urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_portrait_styles_are_precached(self):
        for style in ("masculin", "feminin"):
            for family in ("combat", "protection", "soin", "soutien", "magie", "exploration", "agilite", "tactique", "savoir", "aucune"):
                url = f"/assets/v4/portraits/{style}/{family}.webp"
                self.assertIn(url, main.shell_urls())
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["content-type"], "image/webp")
                self.assertEqual(response.content[8:12], b"WEBP")

    def test_brand_assets_are_public_and_precached(self):
        anonymous = TestClient(main.app)
        self.assertIn('class="brand-house" src="/assets/brand-house.webp"', (Path(main.__file__).parent / "static" / "index.html").read_text(encoding="utf-8"))
        for url in ("/assets/brand-full.webp", "/assets/brand-full-dark.webp", "/assets/brand-house.webp",
                    "/assets/v4/fonts/inter-latin.woff2", "/assets/v4/fonts/nunito-latin.woff2"):
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertIn(url, main.shell_urls())
            if url.endswith(".woff2"):
                self.assertEqual(response.headers["content-type"], "font/woff2")
                self.assertTrue(response.content.startswith(b"wOF2"))
            else:
                self.assertEqual((response.headers["content-type"], response.content[:4]), ("image/webp", b"RIFF"))
        self.assertEqual(anonymous.get("/assets/v4/fonts/unknown.woff").status_code, 404)
        self.assertEqual(anonymous.get("/assets/v4/main.js").status_code, 401)

    def test_browser_and_ios_icons_are_public_and_precached(self):
        anonymous = TestClient(main.app)
        for url, magic in (("/assets/favicon.ico", b"\x00\x00\x01\x00"), ("/assets/apple-touch-icon.png", b"\x89PNG")):
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertTrue(response.headers["content-type"].startswith("image/"), url)
            self.assertTrue(response.content.startswith(magic), url)
            self.assertIn(url, main.shell_urls())
            for name in ("index.html", "login.html", "setup.html"):
                self.assertIn(url, (main.STATIC / name).read_text(encoding="utf-8"))

    def test_apk_download_without_session(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(mobile, "DIRECTORY", Path(folder)):
            anonymous = TestClient(main.app)
            self.assertIsNone(anonymous.get("/api/mobile").json()["apk"])
            self.assertEqual(anonymous.get(mobile.APK_URL).status_code, 404)
            (Path(folder) / "ManaKura.apk").write_bytes(b"apk")
            (Path(folder) / "ManaKura.json").write_text('{"version": "0.10.0", "code": 1000, "sha256": "ab"}')
            self.assertEqual(anonymous.get("/api/mobile").json()["apk"],
                             {"version": "0.10.0", "code": 1000, "sha256": "ab", "size": 3, "schema": None, "url": "/telecharger/ManaKura.apk"})
            response = anonymous.get(mobile.APK_URL)
            self.assertEqual(response.content, b"apk")
            self.assertEqual(response.headers["content-type"], "application/vnd.android.package-archive")


class DeliveredApkTests(unittest.TestCase):
    def test_apk_matches_its_sheet_and_the_sources(self):
        path = mobile.apk_path()
        self.assertIsNotNone(path, "app/apk/ManaKura.apk manquant : lancer android/publier.ps1")
        sheet = json.loads((mobile.DIRECTORY / "ManaKura.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sheet["sha256"])
        gradle = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn(f"versionCode = {sheet['code']}\n", gradle.replace("\r\n", "\n"))
        self.assertIn(f'versionName = "{sheet["version"]}"', gradle)
        self.assertEqual(sheet["version"], config.APP_VERSION)  # même code des deux côtés : même version
        names = zipfile.ZipFile(path).namelist()
        self.assertIn("AndroidManifest.xml", names)
        self.assertTrue([n for n in names if n.startswith("lib/arm64-v8a/libpython")], "moteur absent de l'APK")


class PhoneEngineTests(unittest.TestCase):
    def test_no_access_rule_reads_the_rebuilt_url(self):
        """`request.url` dépend de l'en-tête Host dans la version de Starlette embarquée (CVE-2026-48710)."""
        for path in (ROOT / "app").glob("*.py"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\brequest\.(url|base_url|form)\b(?!open)", path.name)

    def test_engine_starts_answers_its_owner_only_and_keeps_its_port(self):
        """Vrai démarrage du moteur embarqué (app/phone.py), dans un processus à part."""
        script = """
import json, sys, urllib.error, urllib.request
from app import phone
state = json.loads(phone.start(sys.argv[1]))
def get(path, cookie=None):
    request = urllib.request.Request(state["origin"] + path, headers={"Cookie": cookie} if cookie else {})
    try:
        return urllib.request.urlopen(request, timeout=10).status
    except urllib.error.HTTPError as error:
        return error.code
print(json.dumps([state["origin"], get("/"), get("/", state["cookie"]), get("/api/data", state["cookie"])]))
phone.stop()
"""
        with tempfile.TemporaryDirectory() as folder:
            seen = []
            for _ in range(2):
                done = subprocess.run([sys.executable, "-c", script, folder], cwd=ROOT, capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr[-2000:])
                seen.append(json.loads(done.stdout))
            self.assertEqual(seen[0][1:], [403, 200, 200])
            self.assertEqual(seen[0], seen[1])  # même adresse au second lancement


if __name__ == "__main__":
    unittest.main()
