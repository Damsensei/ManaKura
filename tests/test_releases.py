"""Versions de l'application Android (app/releases.py, app/apkfile.py) : GitHub simulé, aucun appel réseau."""
import contextlib
import hashlib
import http.client
import io
import json
import os
import random
import re
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, config, connectors, main, migrations, mobile, phone, registry, releases
from tests.test_features import Base, H

try:
    from app import apkfile
    from tests.apk_factory import Signer, apk, join, unsigned
    EDITOR, STRANGER, BARE = Signer("Éditeur"), Signer("Inconnu"), unsigned()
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
            if url == f"{DOWNLOADS}{tag}/ManaKura.apk":
                content = self.options.get("served", content)
                asked = request.get_header("Range")
                self.ranges.append(asked)
                reply = Reply(content[int(asked[6:-1]):] if asked else content)
                reply.status = 206 if asked else 200
                reply.cut = self.options.pop("cut", None)
                return reply
            if url == f"{DOWNLOADS}{tag}/ManaKura.json":
                return Reply(json.dumps(self.options["sheet"]).encode())
        raise urllib.error.HTTPError(url, 404, "", {}, None)

    def entry(self, tag, content, options):
        assets = [{"name": "ManaKura.apk", "size": len(content), "digest": "sha256:" + hashlib.sha256(content).hexdigest(),
                   "browser_download_url": options.get("url", f"{DOWNLOADS}{tag}/ManaKura.apk")}]
        if "sheet" in self.options:
            assets.append({"name": "ManaKura.json", "size": 9, "browser_download_url": f"{DOWNLOADS}{tag}/ManaKura.json"})
        return {"tag_name": tag, "name": f"ManaKura {tag}", "body": "Nouveautés", "published_at": "2026-12-30T10:00:00Z",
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
                         {"package": "fr.manakura.app", "code": 1234, "version": "0.12.3", "schema": 22, "signer": EDITOR.fingerprint})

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


    def test_blocks_read_differently_elsewhere_are_refused(self):
        """Android retient le premier bloc v3 et suit la v3.1 : ne vérifier que l'autre laisserait passer un inconnu."""
        V2, V3, V31 = apkfile.V2, apkfile.V3, apkfile.V31
        ours, theirs = (s.block(BARE, v3=True) for s in (EDITOR, STRANGER))
        both = [(V2, EDITOR.block(BARE)), (V3, ours)]
        self.assertEqual(self.identify(join(BARE, both))["signer"], EDITOR.fingerprint)
        self.assertEqual(self.identify(join(BARE, both[1:]))["signer"], EDITOR.fingerprint)
        for text, blocks in (("en double", [(V3, theirs), *both]), ("en double", [*both, (V3, ours)]), ("en double", [both[0], *both]),
                             ("v3.1", [*both, (V31, theirs)]), ("signataires différents", [both[0], (V3, theirs)])):
            with self.subTest(text), self.assertRaisesRegex(apkfile.BadApk, text):
                self.identify(join(BARE, blocks))

    def test_removed_signature_is_noticed(self):
        announced = EDITOR.block(BARE, attributes=[(0xBEEFF00D, 3)])
        self.assertEqual(self.identify(join(BARE, [(apkfile.V2, announced), (apkfile.V3, EDITOR.block(BARE, v3=True))]))["signer"], EDITOR.fingerprint)
        rotated = EDITOR.block(BARE, v3=True, attributes=[(0x559F8B02, 33)])
        for blocks in ([(apkfile.V2, announced)], [(apkfile.V3, rotated)]):
            with self.assertRaisesRegex(apkfile.BadApk, "retirée"):
                self.identify(join(BARE, blocks))

    def test_unreadable_blocks_are_a_refusal_never_a_crash(self):
        good, rnd = apk(EDITOR, filler=2000), random.Random(1)
        start = good.index(b"APK Sig Block 42") - 1700
        for _ in range(400):
            broken = bytearray(good)
            for _ in range(rnd.choice((1, 2, 6))):
                broken[rnd.randrange(start, start + 1700)] = rnd.randrange(256)
            with contextlib.suppress(apkfile.BadApk):
                self.identify(bytes(broken))


@unittest.skipUnless(apkfile, "cryptography absent (application Android)")
class ServerTests(Base):
    def setUp(self):
        super().setUp()
        for target, name, value in ((releases, "SIGNER", EDITOR.fingerprint), (config, "APP_VERSION", "0.19.0"), (mobile, "DIRECTORY", config.DATA_DIR / "image")):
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
        self.assertEqual((sheet["code"], sheet["version"], sheet["schema"], sheet["url"]), (2000, "0.20.0", migrations.LATEST, "/telecharger/ManaKura.apk"))
        served = anonymous.get(mobile.APK_URL).content
        self.assertEqual((served, hashlib.sha256(served).hexdigest()), (self.good, sheet["sha256"]))

    def test_drafts_previews_and_foreign_addresses_are_ignored(self):
        github = GitHub(("v0.23.0", self.good, {"draft": True}), ("v0.22.0", self.good, {"prerelease": True}), ("v0.21.0", self.good, {"bare": True}),
                        ("v0.24.0", self.good, {"url": "https://exemple.invalid/ManaKura.apk"}), ("v0.9.0", self.good, {}), ("v0.20.0", self.good, {}))
        self.assertEqual(releases.check(github)["latest"]["version"], "0.20.0")
        self.assertIsNone(releases.check(GitHub())["latest"])

    def test_only_complete_stable_tags(self):
        github = GitHub(("v0.20.0", self.good, {}), *((t, self.good, {}) for t in ("v0.21.0-rc1", "v0.21.0-beta", "nightly-20261227", "v0.21", "V0.21.0", "0.21.0.1", "v0.21.0 ")))
        self.assertEqual(releases.check(github)["latest"]["version"], "0.20.0")
        self.assertIsNone(releases.check(GitHub(("v0.21.0-rc1", self.good, {})))["latest"])

    def test_malformed_answers(self):
        entry = GitHub().entry("v0.21.0", self.good, {})
        asset = entry["assets"][0]
        for body in ({}, [1], [None], [{**entry, "assets": [1]}], [{**entry, "assets": 3}], [{**entry, "tag_name": []}], [{**entry, "assets": [{**asset, "name": []}]}],
                     *([{**entry, "assets": [{**asset, "size": s}]}] for s in ("x", True, -1, None, 1e9, 10 ** 15)), "[" * 200_000):
            content = body if isinstance(body, str) else json.dumps(body)
            with self.subTest(content[:60]):
                state = releases.check(lambda _request, timeout=None, c=content: Reply(c.encode()))
                self.assertIsNone(state["latest"])

    def test_redirections_stay_on_github(self):
        request = urllib.request.Request(f"{DOWNLOADS}v0.20.0/ManaKura.apk")
        follow = releases._Redirects().redirect_request
        self.assertEqual(follow(request, None, 302, "", {}, "https://release-assets.githubusercontent.com/x?y").host, "release-assets.githubusercontent.com")
        for target in ("http://github.com/x", "https://exemple.invalid/x", "http://127.0.0.1:8000/x", "https://githubusercontent.com.exemple.invalid/x", "https://github.com@exemple.invalid/x"):
            with self.subTest(target), self.assertRaises(releases.ReleaseError):
                follow(request, None, 302, "", {}, target)
        self.assertTrue(any(isinstance(h, releases._Redirects) for h in releases._github.handlers))

    def test_file_changed_on_disk_is_not_served(self):
        self.get(GitHub(("v0.20.0", self.good, {})))
        path, anonymous = releases.ready()["path"], TestClient(main.app)
        with mock.patch.object(releases.hashlib, "file_digest", side_effect=AssertionError("relu sans raison")):
            self.assertEqual(anonymous.get(mobile.APK_URL).status_code, 200)
        before = path.stat()
        path.write_bytes(self.good[:-1] + b"X")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1000))
        self.assertEqual(anonymous.get(mobile.APK_URL).status_code, 404)
        path.write_bytes(self.good)
        self.assertEqual(anonymous.get(mobile.APK_URL).status_code, 200)
        path.write_bytes(b"M" * len(self.good))
        releases._known.clear()  # nouveau démarrage
        self.assertIsNone(releases.ready())
        self.assertEqual(releases.fetch(opener=GitHub(("v0.20.0", self.good, {})))["code"], 2000)  # retéléchargé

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
        self.assertTrue(releases.status()["latest"]["started"])
        self.assertEqual(releases.fetch(opener=github)["code"], 2000)
        self.assertFalse(releases.status()["latest"]["started"])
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

    def test_refused_file_is_not_downloaded_again_every_day(self):
        connectors.set_enabled("github", True)
        github = GitHub(("v0.20.0", apk(STRANGER, 2000, "0.20.0", migrations.LATEST), {}))
        for _ in range(2):
            self.assertIsNone(releases.tick(github))
            self.assertIn("pas signé", releases.status()["error"])
            releases._update(checked_at=None, attempted_at=None)
        self.assertEqual(len(github.ranges), 1)
        with self.assertRaises(releases.ReleaseError):
            releases.fetch(opener=github)  # demande explicite : toujours possible
        self.assertEqual(len(github.ranges), 2)
        self.assertEqual(releases.tick(GitHub(("v0.20.0", self.good, {})))["code"], 2000)  # fichier republié

    def test_damaged_transfer_is_tried_again(self):
        connectors.set_enabled("github", True)
        releases.tick(GitHub(("v0.20.0", self.good, {}), served=self.good[:5000] + b"\0" + self.good[5001:]))
        self.assertIn("ne correspond pas", releases.status()["error"])
        releases._update(checked_at=None, attempted_at=None)
        self.assertEqual(releases.tick(GitHub(("v0.20.0", self.good, {})))["code"], 2000)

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
        (mobile.DIRECTORY / "ManaKura.apk").write_bytes(b"image")
        (mobile.DIRECTORY / "ManaKura.json").write_text(json.dumps({"version": "0.30.0", "code": 3000, "sha256": "x"}))
        self.assertEqual(mobile.apk_info()["code"], 3000)
        (mobile.DIRECTORY / "ManaKura.json").write_text(json.dumps({"version": "0.10.0", "code": 1000, "sha256": "x"}))
        self.assertEqual(mobile.apk_info()["code"], 2000)

    def test_routes(self):
        with mock.patch.object(releases._github, "open", GitHub(("v0.20.0", self.good, {}))):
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
        registry.create_collection(registry.create_user("lea", auth.hash_password("motdepasse-lea")), "La sienne")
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
        # Version installée fixe : les versions fictives proposées ici (0.20.0, 0.21.0) restent à venir quel que soit le numéro réel.
        for patch in (mock.patch.object(config, "PHONE", True), mock.patch.object(config, "APP_VERSION", "0.19.0"), mock.patch.dict("os.environ", MANAKURA_CODE="1100"),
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
        with mock.patch.dict("os.environ", MANAKURA_CODE="2000"):
            self.assertIsNone(releases.status()["ready"])  # installée depuis

    def test_old_error_goes_away_once_installed(self):
        self.identity["trusted"] = False
        connectors.set_enabled("github", True)
        releases.tick(self.github)
        self.assertFalse(releases.status()["latest"]["started"])  # refusé : rien à reprendre
        releases.forget_installed()
        self.assertIn("pas signé", releases.status()["error"])
        with mock.patch.object(config, "APP_VERSION", "0.20.0"):  # installée autrement
            releases.forget_installed()
        self.assertIsNone(releases.status()["error"])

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

    def test_server_offer_with_an_absurd_size_is_ignored(self):
        for size in (0, -1, 10 ** 15, True, 1.5, "10", None, releases.MAX_SIZE + 1):
            offer = releases._from_server({"origin": "https://s"}, {"apk": {"version": "9.0.0", "sha256": "a" * 64, "size": size}})
            self.assertIsNone(offer, size)
        offer = releases._from_server({"origin": "https://s"}, {"apk": {"version": "9.0.0", "sha256": "a" * 64, "size": 10, "code": True}})
        self.assertEqual((offer["size"], offer["code"]), (10, None))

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

    def test_download_follows_a_search_made_by_the_home_page(self):
        """L'accueil a cherché il y a deux heures : la tâche télécharge sans redemander, puis ne refait rien."""
        connectors.set_enabled("github", True)
        releases.check(self.github)
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        releases._update(checked_at=old, attempted_at=old)
        with mock.patch.object(releases, "check") as check:
            self.assertEqual(releases.tick(self.github)["code"], 2000)
            asked = len(self.github.ranges)
            releases.tick(self.github)
            check.assert_not_called()
        self.assertEqual(len(self.github.ranges), asked)

    def test_phone_tasks(self):
        """Ce que Jobs.kt et Updates.kt demandent au moteur."""
        connectors.set_enabled("github", True)
        self.assertEqual(json.loads(phone.update_settings()), {"auto": True, "wifi": True})
        self.assertEqual(phone.apk(), "null")
        with mock.patch.object(releases, "tick"):
            releases.directory().mkdir(parents=True)
            path = releases.directory() / "ManaKura-9999.apk"
            path.write_bytes(b"verifie")
            releases._write("fiche.json", {"code": 9999, "version": "9.9.9", "size": 7, "sha256": hashlib.sha256(b"verifie").hexdigest()})
            told = {"version": "9.9.9", "ready": True}
            self.assertEqual(json.loads(phone.update()), {"install": False, "notify": told})
            releases.configure(install=True)
            self.assertEqual(json.loads(phone.update()), {"install": True, "notify": told})
            releases.configure(notify=False)
            self.assertEqual(json.loads(phone.update()), {"install": True, "notify": None})
            releases.configure(notify=True, postpone=7)
            self.assertEqual(json.loads(phone.update()), {"install": False, "notify": None})
        self.assertEqual(json.loads(phone.apk()), {"path": str(path), "code": 9999, "size": 7, "silent": True})
        releases.forget_installed()
        self.assertTrue(path.exists())
        with mock.patch.dict("os.environ", MANAKURA_CODE="9999"):
            releases.forget_installed()
        self.assertFalse(path.exists())
        path.write_bytes(b"altere!")  # même taille
        self.assertEqual(phone.apk(), "null")

    def test_what_the_phone_announces(self):
        """Une version publiée mais pas téléchargée s'annonce aussi ; pas celle que le serveur associé ne peut pas encore suivre."""
        connectors.set_enabled("github", True)
        offer = {"version": "9.9.9", "code": 9999, "schema": migrations.LATEST, "size": 7, "sha256": "a" * 64, "url": "https://github.com/x"}
        for problem, expected in ((None, {"version": "9.9.9", "ready": False}), ("Votre serveur est plus ancien.", None)):
            releases._update(latest={**offer, "problem": problem})
            with mock.patch.object(releases, "tick"):
                self.assertEqual(json.loads(phone.update())["notify"], expected)
        self.assertTrue(releases.settings()["notify"])

    def test_gradle_reads_the_same_schema(self):
        """android/app/build.gradle.kts inscrit la version des données dans l'APK, par la même lecture que celle-ci."""
        text = Path(migrations.__file__).read_text(encoding="utf-8").split("\nMIGRATIONS = [", 1)[1].split("LATEST", 1)[0]
        self.assertEqual(max(int(n) for n in re.findall(r"\((\d+), _v", text)), migrations.LATEST)
