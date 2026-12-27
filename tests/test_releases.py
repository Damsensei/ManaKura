"""Versions de l'application Android (app/releases.py, app/apkfile.py) : GitHub simulé, aucun appel réseau."""
import hashlib
import http.client
import io
import json
import re
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, config, connectors, main, migrations, mobile, phone, registry, releases
from tests.test_features import Base, H

try:
    from app import apkfile
    from tests.apk_factory import Signer, apk
    EDITOR, STRANGER = Signer("Éditeur"), Signer("Inconnu")
except ImportError:  # dépendances de l'application Android : là-bas, c'est PackageManager qui vérifie
    apkfile = None

DOWNLOADS = f"https://github.com/{config.UPDATE_REPO}/releases/download/"


class Reply(io.BytesIO):
    status = 200
    cut = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size=-1):
        if self.cut is not None and self.tell() >= self.cut:
            raise http.client.IncompleteRead(b"")
        return super().read(size)


class GitHub:
    """Faux dépôt : `releases` = [(étiquette, contenu de l'APK, options)]."""

    def __init__(self, *published, **options):
        self.published, self.options, self.calls, self.ranges = published, options, [], []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.calls.append(url)
        if self.options.get("offline"):
            raise urllib.error.URLError("hors ligne")
        if self.options.get("status"):
            raise urllib.error.HTTPError(url, self.options["status"], "", self.options.get("headers", {}), None)
        if url.startswith("https://api.github.com/"):
            return Reply(json.dumps([self.entry(*p) for p in self.published]).encode())
        for tag, content, _ in self.published:
            if url == f"{DOWNLOADS}{tag}/MangaTrack.apk":
                content = self.options.get("served", content)
                asked = request.get_header("Range")
                self.ranges.append(asked)
                reply = Reply(content[int(asked[6:-1]):] if asked else content)
                reply.status = 206 if asked else 200
                reply.cut = self.options.pop("cut", None)
                return reply
            if url == f"{DOWNLOADS}{tag}/MangaTrack.json":
                return Reply(json.dumps(self.options["sheet"]).encode())
        raise urllib.error.HTTPError(url, 404, "", {}, None)

    def entry(self, tag, content, options):
        assets = [{"name": "MangaTrack.apk", "size": len(content), "digest": "sha256:" + hashlib.sha256(content).hexdigest(),
                   "browser_download_url": options.get("url", f"{DOWNLOADS}{tag}/MangaTrack.apk")}]
        if "sheet" in self.options:
            assets.append({"name": "MangaTrack.json", "size": 9, "browser_download_url": f"{DOWNLOADS}{tag}/MangaTrack.json"})
        return {"tag_name": tag, "name": f"MangaTrack {tag}", "body": "Nouveautés", "published_at": "2026-12-30T10:00:00Z",
                "draft": options.get("draft", False), "prerelease": options.get("prerelease", False), "assets": [] if options.get("bare") else assets}


@unittest.skipUnless(apkfile, "cryptography absent (application Android)")
class ApkFileTests(unittest.TestCase):
    def identify(self, content):
        path = self.enterContext(__import__("tempfile").TemporaryDirectory()) + "/x.apk"
        with open(path, "wb") as file:
            file.write(content)
        return apkfile.identify(path)

    def test_delivered_apk_has_the_editor_signature(self):
        path = mobile._bundled()["path"]
        found = apkfile.identify(path)
        self.assertEqual((found["package"], found["signer"]), (releases.PACKAGE, releases.SIGNER))
        self.assertEqual(found["code"], mobile._bundled()["code"])

    def test_identity(self):
        self.assertEqual(self.identify(apk(EDITOR, 1234, "0.12.3", 22)),
                         {"package": "fr.mangatrack.app", "code": 1234, "version": "0.12.3", "schema": 22, "signer": EDITOR.fingerprint})

    def test_any_change_breaks_the_signature(self):
        good = apk(EDITOR)
        for at in (100, len(good) // 2, len(good) - 30, len(good) - 4):
            with self.subTest(at), self.assertRaises(apkfile.BadApk):
                self.identify(good[:at] + bytes([good[at] ^ 1]) + good[at + 1:])
        for broken in (good[:-1], good[:len(good) // 2], good + b"x", b"", b"PK\x05\x06" + b"\0" * 18):
            with self.assertRaises(apkfile.BadApk):
                self.identify(broken)

    def test_certificate_of_the_editor_with_another_key(self):
        """Joindre le vrai certificat ne suffit pas : la signature doit venir de sa clé."""
        thief = Signer("Voleur")
        thief.certificate = EDITOR.certificate
        with self.assertRaises(apkfile.BadApk):
            self.identify(apk(thief))


@unittest.skipUnless(apkfile, "cryptography absent (application Android)")
class ServerTests(Base):
    def setUp(self):
        super().setUp()
        for target, name, value in ((releases, "SIGNER", EDITOR.fingerprint), (mobile, "DIRECTORY", config.DATA_DIR / "image")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        releases.progress.update(running=False, done=0, total=0, error=None)
        self.good = apk(EDITOR, 2000, "0.20.0", migrations.LATEST)

    def get(self, github, **options):
        state = releases.check(github)
        self.assertIsNone(state["error"])
        return releases.fetch(opener=github, **options)

    def refused(self, content, text, tag="v0.20.0", **options):
        kept = releases.ready()
        with self.assertRaises(releases.ReleaseError) as caught:
            self.get(GitHub((tag, content, {}), **options))
        self.assertIn(text, str(caught.exception))
        self.assertEqual(releases.ready(), kept)
        self.assertEqual(list(releases.directory().glob("*.part")), [])

    def test_no_apk_at_all_does_not_stop_the_server(self):
        anonymous = TestClient(main.app)
        self.assertEqual(anonymous.get("/health").status_code, 200)
        self.assertIsNone(anonymous.get("/api/mobile").json()["apk"])
        response = anonymous.get(mobile.APK_URL)
        self.assertEqual(response.status_code, 404)
        self.assertIn("GitHub", response.json()["detail"])

    def test_verified_apk_is_served_at_the_usual_address(self):
        self.get(GitHub(("v0.20.0", self.good, {})))
        anonymous = TestClient(main.app)
        sheet = anonymous.get("/api/mobile").json()["apk"]
        self.assertEqual((sheet["code"], sheet["version"], sheet["schema"], sheet["url"]), (2000, "0.20.0", migrations.LATEST, "/telecharger/MangaTrack.apk"))
        served = anonymous.get(mobile.APK_URL).content
        self.assertEqual((served, hashlib.sha256(served).hexdigest()), (self.good, sheet["sha256"]))

    def test_drafts_previews_and_foreign_addresses_are_ignored(self):
        github = GitHub(("v0.23.0", self.good, {"draft": True}), ("v0.22.0", self.good, {"prerelease": True}), ("v0.21.0", self.good, {"bare": True}),
                        ("v0.24.0", self.good, {"url": "https://exemple.invalid/MangaTrack.apk"}), ("v0.9.0", self.good, {}), ("v0.20.0", self.good, {}))
        self.assertEqual(releases.check(github)["latest"]["version"], "0.20.0")
        self.assertIsNone(releases.check(GitHub())["latest"])

    def test_wrong_files(self):
        self.get(GitHub(("v0.20.0", self.good, {})))
        self.refused(apk(STRANGER, 2100, "0.21.0", migrations.LATEST), "pas signé par l'éditeur", "v0.21.0")
        self.refused(apk(EDITOR, 2100, "0.21.0", migrations.LATEST, package="fr.autre"), "ce n'est pas l'application", "v0.21.0")
        self.refused(b"pas un apk" * 100, "Fichier refusé", "v0.21.0")
        better = apk(EDITOR, 2100, "0.21.0", migrations.LATEST)
        self.refused(better, "ne correspond pas", "v0.21.0", served=better[:5000] + b"\0" + better[5001:])
        # Étiquette plus récente, mais versionCode réel antérieur : c'est lui qui compte.
        self.refused(apk(EDITOR, 1999, "0.21.0", migrations.LATEST), "pas plus récente", "v0.21.0")

    def test_other_data_version_is_not_served(self):
        future = apk(EDITOR, 2100, "0.21.0", migrations.LATEST + 1)
        self.refused(future, "mettez d'abord le serveur à jour", "v0.21.0")
        github = GitHub(("v0.21.0", future, {}), sheet={"code": 2100, "schema": migrations.LATEST + 1})
        self.assertIn("serveur", releases.check(github)["latest"]["problem"])  # connu par la fiche, sans télécharger
        with self.assertRaises(releases.ReleaseError):
            releases.fetch(opener=github)
        self.assertEqual(github.ranges, [])

    def test_lying_sheet_changes_nothing(self):
        future = apk(EDITOR, 2100, "0.21.0", migrations.LATEST + 1)
        self.refused(future, "mettez d'abord", "v0.21.0", sheet={"code": 2100, "schema": migrations.LATEST})

    def test_interrupted_download_resumes(self):
        github = GitHub(("v0.20.0", self.good, {}), cut=131072)
        with self.assertRaises(releases.ReleaseError) as caught:
            self.get(github)
        self.assertIn("reprendra", str(caught.exception))
        self.assertIsNone(releases.ready())
        self.assertEqual(releases.fetch(opener=github)["code"], 2000)
        self.assertEqual(github.ranges, [None, "bytes=131072-"])

    def test_github_limit_and_no_network_keep_the_last_apk(self):
        connectors.set_enabled("github", True)
        self.get(GitHub(("v0.20.0", self.good, {})))
        reset = int(time.time()) + 1800
        limited = GitHub(status=403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)})
        state = releases.check(limited)
        self.assertIn("limite", state["error"])
        self.assertEqual(datetime.fromisoformat(state["retry_at"]).timestamp(), reset)
        self.assertEqual(state["latest"]["version"], "0.20.0")
        releases._update(checked_at=None, attempted_at=None)
        later = GitHub(("v0.20.0", self.good, {}))
        releases.tick(later)
        self.assertEqual(later.calls, [])  # GitHub a demandé d'attendre
        self.assertIn("injoignable", releases.check(GitHub(offline=True))["error"])
        self.assertEqual(TestClient(main.app).get(mobile.APK_URL).content, self.good)

    def test_periodic_check_follows_the_connector_and_runs_once_a_day(self):
        github = GitHub(("v0.20.0", self.good, {}))
        releases.tick(github)
        self.assertEqual(github.calls, [])
        connectors.set_enabled("github", True)
        self.assertEqual(releases.tick(github)["code"], 2000)
        count = len(github.calls)
        releases.tick(github)
        self.assertEqual(len(github.calls), count)
        releases._update(**dict.fromkeys(("checked_at", "attempted_at"), (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()))
        releases.tick(github)
        self.assertEqual(len(github.calls), count + 1)  # relu, pas retéléchargé

    def test_two_downloads_at_once_and_readers(self):
        github = GitHub(("v0.20.0", self.good, {}))
        releases.check(github)
        gate, results = threading.Event(), []
        real = releases.identify

        def slow(path):
            gate.wait(5)
            return real(path)

        def run():
            try:
                results.append(releases.fetch(opener=github)["code"])
            except releases.ReleaseError as error:
                results.append(str(error))
        with mock.patch.object(releases, "identify", slow):
            first = threading.Thread(target=run)
            first.start()
            while not releases._lock.locked():
                time.sleep(0.01)
            run()
            self.assertIsNone(mobile.apk_info())  # rien de visible avant la vérification
            gate.set()
            first.join()
        self.assertEqual(results, ["Un téléchargement est déjà en cours.", 2000])
        # Lecture pendant de nombreux remplacements de la fiche : toujours entière.
        stop, seen = threading.Event(), []

        def read():
            while not stop.is_set():
                seen.append(releases.ready())
        reader = threading.Thread(target=read)
        reader.start()
        sheet = {k: v for k, v in releases.ready().items() if k != "path"}
        for _ in range(50):
            try:
                releases._write("fiche.json", sheet)
            except PermissionError:  # Windows refuse de remplacer un fichier ouvert ; Linux et Android non
                pass
        stop.set()
        reader.join()
        self.assertEqual({s["code"] if s else None for s in seen} - {None}, {2000})

    def test_newest_between_image_and_cache(self):
        self.get(GitHub(("v0.20.0", self.good, {})))
        mobile.DIRECTORY.mkdir()
        (mobile.DIRECTORY / "MangaTrack.apk").write_bytes(b"image")
        (mobile.DIRECTORY / "MangaTrack.json").write_text(json.dumps({"version": "0.30.0", "code": 3000, "sha256": "x"}))
        self.assertEqual(mobile.apk_info()["code"], 3000)
        (mobile.DIRECTORY / "MangaTrack.json").write_text(json.dumps({"version": "0.10.0", "code": 1000, "sha256": "x"}))
        self.assertEqual(mobile.apk_info()["code"], 2000)

    def test_routes(self):
        with mock.patch("urllib.request.urlopen", GitHub(("v0.20.0", self.good, {}))):
            state = self.client.post("/api/versions/application/verifier", json={}, headers=H).json()
            self.assertTrue(state["latest"]["newer"])
            self.assertNotIn("url", state["latest"])
            self.assertEqual(self.client.post("/api/versions/application/telecharger", json={}, headers=H).status_code, 202)
            for _ in range(100):
                state = self.client.get("/api/versions/application").json()
                if not state["progress"]["running"]:
                    break
                time.sleep(0.05)
        self.assertIsNone(state["progress"]["error"])
        self.assertEqual((state["ready"]["code"], state["served"]["code"]), (2000, 2000))
        self.assertTrue(self.client.put("/api/versions/application", json={"auto": True}, headers=H).json()["auto"])
        self.assertTrue(connectors.is_enabled("github"))
        self.assertEqual(TestClient(main.app).get("/api/versions/application").status_code, 401)

    def test_owner_of_a_collection_cannot_change_the_served_apk(self):
        registry.create_user("lea", auth.hash_password("motdepasse-lea"))
        lea = TestClient(main.app)
        self.assertEqual(lea.post("/api/login", json={"username": "lea", "password": "motdepasse-lea"}, headers=H).status_code, 200)
        self.assertEqual(lea.get("/api/versions/application").status_code, 200)
        base = "/api/versions/application"
        for method, path in (("PUT", base), ("POST", base + "/verifier"), ("POST", base + "/telecharger")):
            self.assertEqual(lea.request(method, path, json={}, headers=H).status_code, 403, path)


class PhoneTests(Base):
    """Sur un téléphone, la signature est lue par Android : `identify` est simulé ici, éprouvé sur l'émulateur."""

    def setUp(self):
        super().setUp()
        self.content = b"apk" * 50_000
        self.identity = {"package": releases.PACKAGE, "code": 2000, "version": "0.20.0", "schema": 22, "trusted": True}
        for patch in (mock.patch.object(config, "PHONE", True), mock.patch.dict("os.environ", MANGATRACK_CODE="1100"),
                      mock.patch.object(releases, "identify", lambda _path: dict(self.identity))):
            patch.start()
            self.addCleanup(patch.stop)
        self.github = GitHub(("v0.20.0", self.content, {}))

    def test_real_code_and_signature_decide(self):
        releases.check(self.github)
        for change, text in (({"trusted": False}, "pas signé"), ({"code": 1100}, "pas plus récente"), ({"package": "autre"}, "ce n'est pas")):
            saved = dict(self.identity)
            self.identity.update(change)
            with self.assertRaises(releases.ReleaseError) as caught:
                releases.fetch(opener=self.github)
            self.assertIn(text, str(caught.exception))
            self.identity = saved
        self.assertEqual(releases.fetch(opener=self.github)["code"], 2000)
        self.assertEqual(releases.status()["ready"]["code"], 2000)
        with mock.patch.dict("os.environ", MANGATRACK_CODE="2000"):
            self.assertIsNone(releases.status()["ready"])  # installée depuis

    def test_linked_server_with_other_data_needs_a_confirmation(self):
        with mock.patch.object(releases, "_linked", return_value=({"origin": "https://s"}, {"schema": 21, "apk": None})):
            releases.check(self.github)
            with self.assertRaises(releases.ReleaseError):
                releases.fetch(opener=self.github)
            self.assertIn("synchronisation attendrait", releases.status()["latest"]["problem"])
            self.assertEqual(releases.fetch(force=True, opener=self.github)["code"], 2000)

    def test_server_offer_is_used_without_github(self):
        apk_sheet = {"version": "0.21.0", "code": 2100, "sha256": "a" * 64, "size": 10, "schema": 22}
        with mock.patch.object(releases, "_linked", return_value=({"origin": "https://s"}, {"schema": 22, "apk": apk_sheet})):
            latest = releases.check(GitHub(offline=True))["latest"]
        self.assertEqual((latest["source"], latest["code"], latest["problem"]), ("serveur", 2100, None))

    def test_settings_and_automatic_download(self):
        connectors.set_enabled("github", True)
        releases.configure(download=False)
        self.assertIsNone(releases.tick(self.github))
        self.assertEqual(self.github.ranges, [])
        self.assertTrue(releases.status()["latest"]["newer"])
        releases.configure(download=True, postpone=7)
        self.assertTrue(releases.status()["postponed"])
        releases._update(checked_at=None, attempted_at=None)
        self.assertEqual(releases.tick(self.github)["code"], 2000)
        self.assertFalse(releases.configure(postpone=0)["postponed"])

    def test_phone_tasks(self):
        """Ce que Jobs.kt et Updates.kt demandent au moteur."""
        connectors.set_enabled("github", True)
        self.assertEqual(json.loads(phone.update_settings()), {"auto": True, "wifi": True})
        self.assertEqual(phone.apk(), "null")
        with mock.patch.object(releases, "tick"):
            releases.directory().mkdir(parents=True)
            path = releases.directory() / "MangaTrack-9999.apk"
            path.write_bytes(b"verifie")
            releases._write("fiche.json", {"code": 9999, "version": "9.9.9", "size": 7, "sha256": hashlib.sha256(b"verifie").hexdigest()})
            self.assertEqual(json.loads(phone.update()), {"install": False})
            releases.configure(install=True)
            self.assertEqual(json.loads(phone.update()), {"install": True})
            releases.configure(postpone=7)
            self.assertEqual(json.loads(phone.update()), {"install": False})
        self.assertEqual(json.loads(phone.apk()), {"path": str(path), "code": 9999, "size": 7, "silent": True})
        releases.forget_installed()
        self.assertTrue(path.exists())
        with mock.patch.dict("os.environ", MANGATRACK_CODE="9999"):
            releases.forget_installed()
        self.assertFalse(path.exists())
        path.write_bytes(b"altere!")  # même taille : seule la relecture avant installation le voit
        self.assertEqual(phone.apk(), "null")
        self.assertFalse(path.exists())

    def test_gradle_reads_the_same_schema(self):
        """android/app/build.gradle.kts inscrit la version des données dans l'APK, par la même lecture que celle-ci."""
        text = Path(migrations.__file__).read_text(encoding="utf-8").split("\nMIGRATIONS = [", 1)[1].split("LATEST", 1)[0]
        self.assertEqual(max(int(n) for n in re.findall(r"\((\d+), _v", text)), migrations.LATEST)
