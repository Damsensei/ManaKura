"""Sauvegarde de nuit chiffrée (app/vault.py, app/sealed.py) : phrase jamais gardée, échec jamais en clair, rotation,
droits, ancienne phrase, et restauration sur un serveur neuf avec le fichier et la phrase seulement."""
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import backup, config, db, main, migrations, registry, sealed, vault
from tests.test_access import AccessBase
from tests.test_features import H
from tests.test_vault import PHRASE, VaultBase, owned

OTHER = "la neige tombe encore en janvier"
HEAD = 136  # signature 8, paramètres 8, sel 16, clé scellée 80, en-tête 24


class NightBase(VaultBase):
    def setUp(self):
        super().setUp()
        nas = tempfile.TemporaryDirectory()
        self.addCleanup(nas.cleanup)
        self.nas = Path(nas.name)
        for patch in (mock.patch.dict(os.environ, BACKUP_DIR=nas.name), mock.patch.object(sealed, "MEMORY", 8 * 1024 * 1024)):
            patch.start()
            self.addCleanup(patch.stop)

    def define(self, phrase=PHRASE):
        response = self.client.post("/api/coffre/nuit/phrase", json={"phrase": phrase}, headers=H)
        self.assertEqual(response.status_code, 200, response.text)

    def check(self, phrase=PHRASE):
        return self.client.post("/api/coffre/nuit/verifier", json={"phrase": phrase}, headers=H)

    def night(self, day=1):
        with mock.patch.object(vault.timeutil, "now", return_value=vault.timeutil.now().replace(year=2030, month=1, day=day)):
            return backup.run_scheduled()

    def names(self, pattern="*"):
        return sorted(p.name for p in self.nas.glob(pattern))

    def state(self):
        return self.client.get("/api/coffre").json()["night"]


class NightTests(NightBase):
    def test_only_one_sealed_file_is_left_and_the_phrase_nowhere(self):
        self.define()
        self.assertIsNotNone(self.night())
        self.assertEqual(self.names(), [self.names()[0]])
        self.assertRegex(self.names()[0], r"^mangatrack-complet-20300101-\d{6}\.zip\.chiffre$")
        content = (self.nas / self.names()[0]).read_bytes()
        self.assertEqual((content[:8], b"PK\x03\x04" in content[:HEAD + 64], b"Bureau" in content), (b"MTCOFFR2", False, False))
        lock = json.loads(registry.get_meta("nightly_lock"))
        self.assertEqual(set(lock), {"operations", "memory", "salt", "public", "check", "since"})
        self.assertNotIn(bytes.fromhex(lock["public"]), content)  # sans elle, on ne fabrique pas une autre archive
        seed = sealed._key(PHRASE, bytes.fromhex(lock["salt"]), lock["operations"], lock["memory"])
        private = bytes(sealed.PrivateKey.from_seed(seed))
        forbidden = [PHRASE.encode(), *(form for key in (seed, private) for form in (key, key.hex().encode()))]
        registry.close()
        for root in (Path(config.DATA_DIR), self.nas):
            for path in (p for p in root.rglob("*") if p.is_file()):
                found = path.read_bytes()
                self.assertFalse(any(f in found for f in forbidden), path)
        self.assertEqual(list((vault.home() / "envoi").glob("*")), [])
        state = self.state()
        self.assertEqual((state["last"]["current"], state["error"], state["readable"], state["broken"]), (True, None, 0, False))
        self.assertTrue(self.client.get("/api/coffre").json()["last_nightly"])

    def test_without_a_phrase_the_night_goes_on_in_clear_and_says_so(self):
        self.assertIsNotNone(self.night())
        self.assertEqual({n.rsplit(".", 1)[1] for n in self.names()}, {"db", "json", "zip"})
        state = self.state()
        self.assertEqual((state["since"], state["last"], state["readable"]), (None, None, 3))
        self.assertIn("Aucune archive chiffrée", self.check().json()["detail"])

    def test_a_failure_is_reported_and_never_falls_back_to_clear(self):
        self.define()
        for target, error in (("app.sealed.seal_for", ValueError("Mémoire insuffisante")), ("app.sealed.SealedBox", sealed.CryptoError("non")),
                              ("app.sealed.unseal", sealed.Damaged("Fichier tronqué.")), ("app.vault.shutil.copyfile", OSError("disque plein"))):
            registry.set_meta("nightly_error", "")
            with self.subTest(target), mock.patch(target, side_effect=error), self.assertLogs("mangatrack.backup", "ERROR"):
                self.assertIsNone(self.night())
                self.assertEqual(self.names(), [])
                self.assertTrue(self.state()["error"]["message"])
        with mock.patch("app.vault.create", side_effect=RuntimeError("imprévu")), self.assertLogs("mangatrack.backup", "ERROR"):
            self.assertRaises(RuntimeError, self.night)
        self.assertEqual((self.names(), "inattendue" in self.state()["error"]["message"]), ([], True))
        self.assertIsNotNone(self.night())
        self.assertIsNone(self.state()["error"])

    def test_a_damaged_lock_stops_the_night_until_it_is_defined_again(self):
        self.define()
        lock = json.loads(registry.get_meta("nightly_lock"))
        for damaged in ("{", "[]", "{}", json.dumps({**lock, "public": "00" * 32}), json.dumps({**lock, "salt": "ab" * 16})):
            registry.set_meta("nightly_lock", damaged)
            with self.subTest(damaged), self.assertLogs("mangatrack.backup", "ERROR"):
                self.assertIsNone(self.night())
                self.assertEqual((self.names(), self.state()["broken"]), ([], True))
        self.define()
        self.assertEqual((self.state()["broken"], self.state()["error"]), (False, None))
        self.assertIsNotNone(self.night())

    def test_a_missing_folder_is_reported(self):
        with mock.patch.dict(os.environ, BACKUP_DIR=str(self.nas / "absent")):
            self.assertIsNone(backup.run_scheduled())
            self.assertIn("introuvable", self.state()["error"]["message"])

    def test_former_archives_leave_one_night_at_a_time(self):
        kinds = ("mangatrack-*.db", "mangatrack-*.json", "mangatrack-complet-*.zip")
        with mock.patch.object(backup, "KEEP", 3):
            for day in (1, 2, 3):
                self.night(day)
            (self.nas / "pre-migration-v5-20290101-000000-principale.db").write_bytes(b"ancienne")
            (self.nas / "notes.txt").write_text("à moi", encoding="utf-8")
            self.define()
            self.assertEqual([len(self.names(k)) for k in kinds], [3, 3, 3])  # définir n'efface rien
            self.assertEqual((self.state()["readable"], self.state()["readable_migrations"]), (9, 1))
            for day, left in ((4, 2), (5, 1), (6, 0), (7, 0)):
                self.night(day)
                self.assertEqual([len(self.names(k)) for k in kinds], [left] * 3)
            self.assertEqual((len(self.names("*.chiffre")), self.state()["readable"]), (3, 0))
            self.assertIn("notes.txt", self.names())
            self.assertEqual(self.state()["readable_migrations"], 1)

    def test_partial_nights_evict_nothing_complete(self):
        with mock.patch.object(backup, "KEEP", 1):
            self.night(1)
            before = self.names()
            self.define()
            db.close("b" * 16)
            db.path("b" * 16).write_bytes(b"abime" * 2000)
            for day in (2, 3):
                self.night(day)
        self.assertEqual([n for n in self.names() if "partiel" not in n], before)
        self.assertEqual(len(self.names("mangatrack-partiel-*.chiffre")), 1)
        self.assertEqual(self.check().status_code, 200)

    def test_changed_phrase(self):
        self.define()
        self.night(1)
        first = self.names()[0]
        self.assertEqual((self.check().status_code, self.check().json()), (200, {"name": first}))
        self.assertEqual(self.check(OTHER).status_code, 422)
        self.assertNotIn("changement", self.check(OTHER).json()["detail"])
        self.define(OTHER)
        self.assertFalse(self.state()["last"]["current"])
        self.assertIn("dernier changement de phrase", self.check(OTHER).json()["detail"])
        self.assertEqual(self.check(PHRASE).status_code, 200)  # l'ancienne archive garde l'ancienne
        self.night(2)
        self.assertEqual((self.check(OTHER).status_code, self.check(PHRASE).status_code, self.state()["last"]["current"]), (200, 422, True))
        for name, phrase in ((first, PHRASE), (self.names()[1], OTHER)):
            token = self.deposit((self.nas / name).read_bytes()).json()["id"]
            self.assertEqual(self.client.post(f"/api/coffre/depot/{token}/ouvrir", json={"phrase": phrase}, headers=H).status_code, 200)
        self.assertEqual(self.client.post("/api/coffre/nuit/phrase", json={"phrase": "court"}, headers=H).status_code, 422)

    def test_damaged_archives_are_refused_without_any_change(self):
        self.define()
        self.night()
        path = self.nas / self.names()[0]
        good, before = path.read_bytes(), owned()

        def flipped(place):
            return good[:place] + bytes([good[place] ^ 1]) + good[place + 1:]
        places = {"opérations": 11, "mémoire": 13, "sel": 20, "clé scellée": 40, "en-tête": 120, "premier bloc": HEAD + 5, "fin": len(good) - 1}
        cases = {n: flipped(p) for n, p in places.items()}
        cases |= {"tronquée": good[:-1], "coupée tôt": good[:HEAD], "en-tête coupé": good[:60], "allongée": good + b"x", "autre signature": b"MTCOFFR1" + good[8:]}
        for name, content in cases.items():
            with self.subTest(name):
                path.write_bytes(content)
                self.assertEqual(self.check().status_code, 422)
                found = self.deposit(content).json()
                opened = self.client.post(f"/api/coffre/depot/{found['id']}/ouvrir", json={"phrase": PHRASE}, headers=H)
                self.assertEqual(opened.status_code, 422, opened.text)
                self.assertEqual(self.client.post(f"/api/coffre/depot/{found['id']}/restaurer", json={"whole": True}, headers=H).status_code, 422)
                self.assertEqual(owned(), before)

    def test_leftover_of_a_killed_copy_is_removed(self):
        for name, age in ((".mangatrack-complet-20290101-000000.zip.part", 1), (".mangatrack-complet-20300101-000000.zip.part", None)):
            (self.nas / name).write_bytes(b"PK")
            if age:
                os.utime(self.nas / name, (age, age))
        self.define()
        self.assertEqual(self.state()["readable"], 2)
        self.night()
        self.assertEqual(self.names(".*.part"), [".mangatrack-complet-20300101-000000.zip.part"])  # peut-être en cours ailleurs

    def test_copies_before_an_update_stay_next_to_the_database(self):
        local = Path(config.DB_PATH).parent / "backups"
        self.assertEqual(migrations._backup_directory(config.DB_PATH), self.nas)
        self.define()
        self.assertEqual(migrations._backup_directory(config.DB_PATH), local)
        registry.close()
        registry.path().write_bytes(b"abime" * 2000)  # impossible de savoir : pas de copie en clair
        self.assertEqual(migrations._backup_directory(config.DB_PATH), local)

    def test_the_phone_has_no_night(self):
        with mock.patch.object(config, "PHONE", True):
            self.assertIsNone(vault.status(True)["night"])
            for work in (vault.set_night_phrase, vault.check_night_phrase):
                self.assertRaises(LookupError, work, PHRASE)

    def test_opening_without_the_application(self):
        self.define()
        self.night()
        source, target = self.nas / self.names()[0], self.nas / "ouverte.zip"
        with mock.patch("app.sealed.getpass.getpass", return_value=OTHER), self.assertRaisesRegex(SystemExit, "incorrecte"):
            sealed.main([str(source), str(target)])
        self.assertEqual(self.names("ouverte*"), [])
        with mock.patch("app.sealed.getpass.getpass", return_value=PHRASE), mock.patch("builtins.print"):
            sealed.main([str(source), str(target)])
            self.assertRaisesRegex(SystemExit, "existe déjà", sealed.main, [str(source), str(target)])
        with zipfile.ZipFile(target) as archive:
            self.assertTrue(archive.read("collections/principale/base.db").startswith(b"SQLite format 3"))

    def test_real_strength_and_every_size(self):
        """Paramètres réels d'Argon2id, et tailles autour d'un bloc."""
        with mock.patch.object(sealed, "MEMORY", 128 * 1024 * 1024):
            lock = sealed.make_lock("  les cerisie\u0301s fleurissent en avril ")
        self.assertEqual((lock["operations"], lock["memory"]), (4, 134217728))
        clear, crypted, back = (self.nas / n for n in "abc")
        for size in (0, 1, sealed.CHUNK - 1, sealed.CHUNK, sealed.CHUNK + 1, 3 * sealed.CHUNK):
            clear.write_bytes(os.urandom(size))
            key = sealed.seal_for(clear, crypted, lock)
            sealed.unseal(crypted, back, key=key)
            self.assertEqual(back.read_bytes(), clear.read_bytes())
        sealed.unseal(crypted, back, "les cerisi\u00e9s fleurissent en avril")
        self.assertEqual(back.read_bytes(), clear.read_bytes())
        self.assertNotEqual(key, sealed.seal_for(clear, crypted, lock))


class NightRightsTests(AccessBase):
    def test_only_the_administrator(self):
        for path in ("phrase", "verifier"):
            url = f"/api/coffre/nuit/{path}"
            self.assertEqual(TestClient(main.app).post(url, json={"phrase": PHRASE}, headers=H).status_code, 401)
        self.assertIn("night", self.admin.get("/api/coffre").json())
        member = self.account("lea")[0]
        for path in ("phrase", "verifier"):
            self.assertEqual(member.post(f"/api/coffre/nuit/{path}", json={"phrase": PHRASE}).status_code, 403)
        self.assertIsNone(member.get("/api/coffre").json()["night"])
        self.assertFalse(registry.get_meta("nightly_lock"))


NEW_SERVER = """
import json, sys
from pathlib import Path
from fastapi.testclient import TestClient
from app import db, main, registry
content, phrase = Path(sys.argv[1]).read_bytes(), sys.argv[2]
H = {"X-Requested-With": "fetch"}
with TestClient(main.app, headers=H, client=("127.0.0.1", 50000)) as client:
    made = client.post("/api/setup", json={"username": "neuf", "password": "motdepasse-neuf"})
    assert made.status_code == 201, made.text
    client.post("/api/login", json={"username": "neuf", "password": "motdepasse-neuf"})
    night = client.get("/api/coffre").json()["night"]
    token = client.post("/api/coffre/depot", content=content).json()["id"]
    wrong = client.post(f"/api/coffre/depot/{token}/ouvrir", json={"phrase": phrase + "x"}).status_code
    opened = client.post(f"/api/coffre/depot/{token}/ouvrir", json={"phrase": phrase})
    assert opened.status_code == 200, opened.text
    done = client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True})
    assert done.status_code == 200, done.text
    owned = {}
    for c in ("principale", "b" * 16):
        with db.use(c), db.session() as connection:
            owned[c] = [r[0] for r in connection.execute("SELECT volume_id FROM local_possessions WHERE owned=1")]
    again = client.post("/api/login", json={"username": "neuf", "password": "motdepasse-neuf"}).status_code
    print("RESULTAT" + json.dumps([night["since"], wrong, owned, again, registry.get_meta("nightly_lock")]))
"""


class NewServerTests(NightBase):
    def test_file_and_phrase_are_enough(self):
        """Autre processus, dossier de données vide : rien d'autre ne passe de l'ancien serveur au nouveau."""
        self.define()
        self.night()
        with tempfile.TemporaryDirectory() as fresh:
            script = Path(fresh) / "neuf.py"
            script.write_text(NEW_SERVER, encoding="utf-8")
            data = Path(fresh) / "donnees"
            data.mkdir()
            env = {k: v for k, v in os.environ.items() if k not in ("BACKUP_DIR", "MANGACOLLEC_USER", "ADMIN_PASSWORD", "ADMIN_HASH")}
            env.update(DATA_DIR=str(data), SCHEDULER_ENABLED="false", COOKIE_SECURE="false", PYTHONPATH=str(Path(main.__file__).parents[1]), PYTHONIOENCODING="utf-8")
            done = subprocess.run([sys.executable, str(script), str(self.nas / self.names()[0]), PHRASE], env=env, cwd=fresh,
                                  capture_output=True, text=True, encoding="utf-8", timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        found = json.loads(next(line for line in done.stdout.splitlines() if line.startswith("RESULTAT"))[8:])
        self.assertEqual(found, [None, 422, {"principale": ["maison-1"], "b" * 16: ["bureau-1"]}, 200, None])
