"""Sauvegarde complète et restauration (app/vault.py, app/sealed.py) : contenu, secrets, refus, retour arrière, coupure."""
import asyncio
import contextlib
import contextvars
import errno
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from fastapi.testclient import TestClient

from app import auth, backup, config, covers, creators, db, dbcopy, jobs, main, migrations, phone, pricing, registry, runtime, scheduler, sealed, sync, vault
from tests.test_access import PASSWORD, AccessBase
from tests.test_features import Base, H

PHRASE = "les cerisiers fleurissent en avril"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
COVER = "ab" * 16 + ".png"


def owned(collection=db.DEFAULT):
    with db.use(collection), db.session() as connection:
        return {r[0] for r in connection.execute("SELECT volume_id FROM local_possessions WHERE owned=1")}


def own(volume, collection=db.DEFAULT):
    with db.use(collection), db.session() as connection:
        connection.execute("INSERT OR REPLACE INTO local_possessions(volume_id, owned) VALUES(?,1)", (volume,))


class VaultBase(Base):
    def setUp(self):
        super().setUp()
        own("bureau-1", "b" * 16)  # le fichier d'abord : une collection inscrite sans fichier est refusée (app/db.py)
        with registry.session() as connection:
            connection.execute("INSERT INTO users(id, username, hash, kind, created_at) VALUES('u2','lea','sel:hachage','compte','2026')")
            connection.execute("INSERT INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)", ("b" * 16, "Bureau", "u2", "2026"))
        own("maison-1")
        with db.use("b" * 16):
            covers.receive(COVER, PNG)
        with db.session() as connection:
            for key in runtime.SECRET_KEYS:
                connection.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, f"SECRET-{key}" if key != "session_version" else "0"))
            connection.execute("INSERT INTO devices(id, name, token_hash, created_at) VALUES('d','tel','SECRET-appareil','2026')")
        self.client.post("/api/login", json={"username": "admin", "password": "motdepasse"}, headers=H)

    def archive(self, **values):
        response = self.client.post("/api/coffre/archive", json={"whole": True, **values}, headers=H)
        self.assertEqual(response.status_code, 200, response.text)
        return response.content

    def deposit(self, content):
        return self.client.post("/api/coffre/depot", content=content, headers=H)

    def bring_back(self, content, whole=True, **values):
        found = self.deposit(content)
        self.assertEqual(found.status_code, 201, found.text)
        return self.client.post(f"/api/coffre/depot/{found.json()['id']}/restaurer", json={"whole": whole, **values}, headers=H)

    def refused(self, content, text):
        before = owned()
        response = self.deposit(content)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn(text, response.json()["detail"])
        self.assertEqual(owned(), before)
        self.assertEqual(list((vault.home() / "depots").iterdir()), [])


class ContentTests(VaultBase):
    def test_manifest_and_no_secret(self):
        with zipfile.ZipFile(io.BytesIO(self.archive())) as archive:
            manifest = json.loads(archive.read("manifeste.json"))
            blobs = {n: archive.read(n) for n in archive.namelist()}
        self.assertEqual((manifest["format"], manifest["version"], manifest["schema"]), ("mangatrack/coffre", 1, migrations.LATEST))
        self.assertEqual({c["name"] for c in manifest["collections"]}, {"Ma collection", "Bureau"})
        office = next(c for c in manifest["collections"] if c["name"] == "Bureau")
        self.assertEqual((office["volumes"], office["covers"]), (1, 1))
        for name, sheet in manifest["files"].items():
            self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(), sheet["sha256"])
        for name, blob in blobs.items():
            for secret in (b"SECRET-", b"hachage", auth.credentials()[1].encode()):
                self.assertNotIn(secret, blob, name)
        self.assertEqual(list((vault.home() / "envoi").iterdir()), [])  # rien ne reste après l'envoi

    def test_whole_archive_restores_on_an_empty_instance(self):
        content = self.archive(phrase=PHRASE)
        self.assertNotIn(b"manifeste", content)
        with tempfile.TemporaryDirectory() as folder:
            saved = config.DATA_DIR, config.DB_PATH, config.PHONE
            db.reset_for_tests()
            config.DATA_DIR, config.PHONE = Path(folder), True  # téléphone neuf, sans serveur ; base d'un autre nom
            config.DB_PATH = config.DATA_DIR / "mangatrack.db"
            try:
                token, target = vault.new_deposit("moi")
                target.write_bytes(content)
                self.assertEqual(vault.inspect(token), {"id": token, "encrypted": True})
                preview = vault.inspect(token, PHRASE)
                self.assertEqual({c["name"]: c["volumes"] for c in preview["collections"]}["Bureau"], 1)
                vault.restore(token)
                self.assertIn("maison-1", owned())
                self.assertEqual(owned("b" * 16), {"bureau-1"})
                with db.use("b" * 16):
                    self.assertEqual(covers.path_of(COVER).read_bytes(), PNG)
                with registry.session() as connection:
                    self.assertEqual(tuple(connection.execute("SELECT kind, hash FROM users WHERE id='u2'").fetchone()), ("local", None))
                with db.session() as connection:
                    self.assertIsNone(db.get_meta(connection, "server_link"))
            finally:
                db.reset_for_tests()
                config.DATA_DIR, config.DB_PATH, config.PHONE = saved

    def test_restore_keeps_the_account_and_the_session_then_can_go_back(self):
        content = self.archive()
        own("apres")
        self.assertEqual(self.bring_back(content).status_code, 200)
        self.assertNotIn("apres", owned())
        state = self.client.get("/api/coffre")  # même cookie : la session a survécu
        self.assertEqual(state.status_code, 200, state.text)
        with db.session() as connection:
            self.assertEqual(db.get_meta(connection, "discord_webhook"), "SECRET-discord_webhook")
            self.assertIsNone(db.get_meta(connection, dbcopy.RESTORED_MARK))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM devices").fetchone()[0], 0)
        with registry.session() as connection:
            self.assertEqual(connection.execute("SELECT hash FROM users WHERE id='u2'").fetchone()[0], "sel:hachage")
        point = state.json()["returns"][0]
        self.assertEqual(self.client.post(f"/api/coffre/retour/{point['name']}", json={}, headers=H).status_code, 200)
        self.assertIn("apres", owned())

    def test_one_collection_never_touches_the_others(self):
        content = self.archive(whole=False)
        own("bureau-2", "b" * 16)
        own("apres")
        self.assertEqual(self.bring_back(content, whole=True).status_code, 422)
        self.assertEqual(self.bring_back(content, whole=False).status_code, 200)
        self.assertNotIn("apres", owned())
        self.assertEqual(owned("b" * 16), {"bureau-1", "bureau-2"})
        # Une collection choisie dans une archive complète.
        whole = self.archive()
        self.assertEqual(self.bring_back(whole, whole=False).status_code, 422)
        self.assertEqual(self.bring_back(whole, whole=False, source="b" * 16).status_code, 200)
        self.assertEqual(owned(), {"bureau-1", "bureau-2"})
        with db.session():
            self.assertIsNotNone(covers.path_of(COVER))

    def test_complete_backup_is_for_the_administrator(self):
        with registry.session() as connection:
            connection.execute("UPDATE users SET hash=? WHERE id='u2'", (auth.hash_password("motdepasse-lea"),))
        lea = TestClient(main.app)
        self.assertEqual(lea.post("/api/login", json={"username": "lea", "password": "motdepasse-lea"}, headers=H).status_code, 200)
        self.assertEqual(lea.post("/api/coffre/archive", json={"whole": True}, headers=H).status_code, 403)
        mine = lea.post("/api/coffre/archive", json={"whole": False}, headers=H)
        self.assertEqual(mine.status_code, 200, mine.text)
        with zipfile.ZipFile(io.BytesIO(mine.content)) as archive:
            self.assertEqual([c["name"] for c in json.loads(archive.read("manifeste.json"))["collections"]], ["Bureau"])
        self.assertEqual(lea.get("/api/coffre").json()["collections"], [])
        token = self.deposit(self.archive()).json()["id"]
        self.assertEqual(lea.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": False}, headers=H).status_code, 404)
        self.assertEqual(TestClient(main.app).get("/api/coffre").status_code, 401)

    def test_deposit_opened_in_a_collection_is_refused_in_another(self):
        with db.use("c" * 16), db.session():
            pass
        own("grenier-1", "c" * 16)
        with registry.session() as connection:
            connection.execute("INSERT INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)", ("c" * 16, "Grenier", registry.OWNER, "2099"))  # après la principale : pas la collection par défaut
        token = self.deposit(self.archive()).json()["id"]
        other = {**H, "X-MangaTrack-Collection": "c" * 16}
        for whole in (False, True):
            response = self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": whole, "source": "b" * 16}, headers=other)
            self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.client.post(f"/api/coffre/depot/{token}/ouvrir", json={"phrase": "x"}, headers=other).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/coffre/depot/{token}", headers=other).status_code, 404)
        self.assertEqual(owned("c" * 16), {"grenier-1"})
        self.assertEqual(self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H).status_code, 200)

    def test_phone_task_saves_without_engine_then_cleans(self):
        for phrase in (None, PHRASE):
            made = json.loads(phone.save(phrase))
            self.assertEqual(made["encrypted"], bool(phrase))
            self.assertEqual(hashlib.sha256(Path(made["path"]).read_bytes()).hexdigest(), made["sha256"])
            phone.saved()
            self.assertFalse(Path(made["path"]).exists())

    def test_two_backups_at_once_do_not_erase_each_other(self):
        first, real = vault.create(), vault._write

        def write(*args):
            real(*args)
            vault.clear(first["path"])  # le téléchargement de la première finit pendant l'écriture de la seconde
        with mock.patch.object(vault, "_write", write):
            second = vault.create()
        self.assertEqual((Path(first["path"]).exists(), Path(second["path"]).exists()), (False, True))
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(vault.nightly(folder, 3), [])
            self.assertEqual(len(list(Path(folder).glob("mangatrack-complet-*.zip"))), 1)
        self.assertTrue(Path(second["path"]).exists())
        old = Path(second["path"]).parent  # téléchargement jamais fini
        os.utime(old, (1, 1))
        vault.clear(vault.create()["path"])
        self.assertFalse(old.exists())
        vault.clear(Path(config.DB_PATH))  # jamais autre chose qu'une archive de travail
        self.assertIn("maison-1", owned())

    def test_nightly_backup_holds_every_collection(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, BACKUP_DIR=folder), mock.patch.object(backup, "KEEP", 1):
            (Path(folder) / "mangatrack-complet-20200101-000000.zip").write_bytes(b"ancienne")
            self.assertIsNotNone(backup.run_scheduled())
            names = sorted(p.name for p in Path(folder).iterdir())
            self.assertEqual([n.rsplit(".", 1)[1] for n in names if "complet" not in n], ["db", "json"])
            whole = [n for n in names if "complet" in n]
            self.assertEqual(len(whole), 1)
            self.assertNotIn("20200101", whole[0])
            with db.use("b" * 16):
                self.assertIsNone(backup.run_scheduled())


class SodiumTests(unittest.TestCase):
    def test_the_vulnerable_function_is_never_reached(self):
        """CVE-2025-69277 (PyNaCl 1.5 sur Android) : contrôle des points Ed25519. Seul app/sealed.py charge PyNaCl, il
        n'y prend qu'Argon2id, secretstream et la boîte scellée X25519, et aucun appel Ed25519 ne part vers libsodium."""
        used = {p.name: p.read_text(encoding="utf-8") for p in Path(sealed.__file__).parent.glob("*.py")}
        self.assertEqual([n for n, text in used.items() if re.search(r"^\s*(?:import|from) nacl", text, re.M)], ["sealed.py"])
        names = set(re.findall(r"\bsodium\.(\w+)", used["sealed.py"]))
        self.assertEqual({n for n in names if not n.startswith("crypto_secretstream_xchacha20poly1305_")}, set())
        from nacl import _sodium, bindings
        called = []

        class Spy:
            def __getattr__(self, name):
                called.append(name)
                return getattr(_sodium.lib, name)
        modules = [m for m in vars(bindings).values() if hasattr(m, "lib") and hasattr(m, "__file__")]
        self.assertGreater(len(modules), 5)
        with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
            for module in modules:
                stack.enter_context(mock.patch.object(module, "lib", Spy()))
            clear, crypted, back = (Path(folder) / n for n in "abc")
            clear.write_bytes(b"x" * 3000)
            sealed.seal(clear, crypted, PHRASE)
            sealed.unseal(crypted, back, PHRASE)
            self.assertEqual(back.read_bytes(), clear.read_bytes())
            sealed.seal_for(clear, crypted, sealed.make_lock(PHRASE))
            sealed.unseal(crypted, back, PHRASE)
            self.assertEqual(back.read_bytes(), clear.read_bytes())
        self.assertTrue(called)
        self.assertEqual([n for n in called if "ed25519" in n or "crypto_core" in n], [])


class RefusalTests(VaultBase):
    def rebuilt(self, change=None, extra=None, manifest=None):
        """Archive valide, puis modifiée comme le ferait un fichier piégé."""
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.archive())) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            sheet = json.loads(source.read("manifeste.json"))
            blobs = {n: source.read(n) for n in source.namelist() if n != "manifeste.json"}
            for name, work in (change or {}).items():
                blobs[name] = work(blobs[name])
                sheet["files"][name] = {"size": len(blobs[name]), "sha256": hashlib.sha256(blobs[name]).hexdigest()}
            for name, blob in (extra or {}).items():
                blobs[name] = blob
                sheet["files"][name] = {"size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            if manifest:
                manifest(sheet)
            target.writestr("manifeste.json", json.dumps(sheet))
            for name, blob in blobs.items():
                target.writestr(name, blob)
        return out.getvalue()

    @staticmethod
    def edited(*statements):
        def work(blob):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "x.db"
                path.write_bytes(blob)
                with contextlib.closing(sqlite3.connect(path)) as connection:
                    for statement in statements:
                        connection.execute(statement)
                    connection.commit()
                return path.read_bytes()
        return work

    def test_control_archive_is_accepted(self):
        self.assertEqual(self.deposit(self.rebuilt()).status_code, 201)

    def test_wrong_phrase_then_right_one(self):
        found = self.deposit(self.archive(phrase=PHRASE)).json()
        self.assertTrue(found["encrypted"])
        opened = self.client.post(f"/api/coffre/depot/{found['id']}/ouvrir", json={"phrase": "une autre phrase secrète"}, headers=H)
        self.assertEqual(opened.status_code, 422)
        self.assertIn("incorrecte", opened.json()["detail"])
        restored = self.client.post(f"/api/coffre/depot/{found['id']}/restaurer", json={"whole": True}, headers=H)
        self.assertEqual(restored.status_code, 422)  # jamais sans contrôle préalable
        self.assertEqual(self.client.post(f"/api/coffre/depot/{found['id']}/ouvrir", json={"phrase": PHRASE}, headers=H).status_code, 200)
        self.assertEqual(self.client.post("/api/coffre/archive", json={"whole": True, "phrase": "court"}, headers=H).status_code, 422)

    def test_one_rule_for_the_phrase(self):
        """Ce que le téléphone garde (Vault.kt appelle `phrase_problem`) doit passer au moment de chiffrer."""
        for phrase in ("abcdefghijk ", "e\u0301" * 6, " " * 20, "", None):
            self.assertIn("trop courte", phone.phrase_problem(phrase))
        for phrase in ("abcdefghijkl", "e\u0301" * 12, "\u00e9" * 12):
            self.assertIsNone(phone.phrase_problem(phrase))
        # Des sauvegardes existent avec cette dérivation : la changer les rendrait illisibles.
        with mock.patch.object(sealed.argon2id, "kdf", return_value=b"k" * 32) as kdf:
            sealed._key("  Cerisier e\u0301te\u0301 \ufb01n ", b"s" * 16, 4, 8192)
        self.assertEqual(kdf.call_args.args[1], "Cerisier \u00e9t\u00e9 fin".encode())

    def test_memory_refused_by_the_system(self):
        content = self.archive(phrase=PHRASE)
        found = self.deposit(content).json()
        for error in (sealed.SodiumRefusal("Unexpected library error"), MemoryError()):
            with mock.patch.object(sealed.argon2id, "kdf", side_effect=error):
                for path, values in ((f"/api/coffre/depot/{found['id']}/ouvrir", {"phrase": PHRASE}), ("/api/coffre/archive", {"whole": True, "phrase": PHRASE})):
                    response = self.client.post(path, json=values, headers=H)
                    self.assertEqual(response.status_code, 422)
                    self.assertIn("Mémoire insuffisante", response.json()["detail"])

    def test_numbers_and_compressions_never_written_by_mangatrack(self):
        for change in (lambda m: next(iter(m["files"].values())).update(size=float("inf")), lambda m: m["collections"][0].update(covers=float("inf"))):
            out = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.archive())) as source, zipfile.ZipFile(out, "w") as target:
                for name in source.namelist():
                    data = source.read(name)
                    if name == "manifeste.json":
                        manifest = json.loads(data)
                        change(manifest)
                        data = json.dumps(manifest)
                    target.writestr(name, data)
            self.refused(out.getvalue(), "manifeste incomplet")
        for method in (zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2):
            out = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.archive())) as source, zipfile.ZipFile(out, "w", method) as target:
                for name in source.namelist():
                    target.writestr(name, source.read(name))
            self.refused(out.getvalue(), "contenu anormal")

    def test_truncated_or_altered_files(self):
        with db.session():
            covers.receive("cd" * 16 + ".png", PNG + os.urandom(300_000))  # plusieurs blocs chiffrés
        clear = self.archive()
        self.refused(clear[:len(clear) // 2], "tronqué")
        self.refused(b"n'importe quoi", "tronqué")
        self.refused(b"", "vide")
        crypted = self.archive(phrase=PHRASE)
        self.assertGreater(len(crypted), 3 * sealed.CHUNK)
        block = sealed._HEAD.size + sealed._SEALED_CHUNK
        flipped = bytearray(crypted)
        flipped[-5] ^= 1
        for damaged in (crypted[:block], crypted[:-10], bytes(flipped), crypted + b"suite", crypted[:20]):
            token, target = vault.new_deposit("x")
            target.write_bytes(damaged)
            with self.assertRaises(vault.VaultError):
                vault.inspect(token, PHRASE)

    def test_hostile_archives(self):
        self.refused(self.rebuilt(extra={"../evil.db": b"x"}), "nom de fichier interdit")
        self.refused(self.rebuilt(extra={"collections/principale/covers/../../x.png": PNG}), "nom de fichier interdit")
        self.refused(self.rebuilt(extra={f"collections/principale/covers/{COVER}": b"<script>"}), "n'est pas une image")
        self.refused(self.rebuilt(extra={"collections/cccccccccccccccc/base.db": b"x"}), "incohérent")
        self.refused(self.rebuilt(manifest=lambda m: m["files"].pop("comptes.db")), "manifeste")
        self.refused(self.rebuilt(manifest=lambda m: m["files"]["comptes.db"].update(sha256="0" * 64)), "empreinte")
        self.refused(self.rebuilt(manifest=lambda m: m.update(files=[])), "manifeste incomplet")
        self.refused(self.rebuilt(change={"collections/principale/base.db": lambda _b: b"pas une base" * 50}), "abîmée")
        base = "collections/principale/base.db"
        self.refused(self.rebuilt(change={base: self.edited("CREATE TRIGGER piege AFTER INSERT ON meta BEGIN DELETE FROM volumes; END")}), "code inconnu")
        self.refused(self.rebuilt(change={base: self.edited("CREATE VIEW v AS SELECT 1")}), "code inconnu")

    def test_decompression_bomb(self):
        bomb = b"\0" * (30 * 1024 * 1024)
        packed = self.rebuilt(extra={f"collections/principale/covers/{COVER}": bomb})
        self.assertLess(len(packed), 2_000_000)
        with mock.patch.object(vault, "MAX_EXPANDED", 20 * 1024 * 1024):
            self.refused(packed, "tailles anormales")
        # Taille annoncée mensongère : le manifeste et l'en-tête du zip doivent dire la même chose.
        self.refused(self.rebuilt(extra={f"collections/principale/covers/{COVER}": bomb},
                                  manifest=lambda m: m["files"][f"collections/principale/covers/{COVER}"].update(size=10)), "tailles anormales")

    def test_newer_versions_and_smuggled_accounts(self):
        self.refused(self.rebuilt(manifest=lambda m: m.update(version=99)), "plus récente")
        self.refused(self.rebuilt(manifest=lambda m: m.update(schema=migrations.LATEST + 1)), "plus récente")
        base = "collections/principale/base.db"
        self.refused(self.rebuilt(change={base: self.edited(f"UPDATE meta SET value='{migrations.LATEST + 1}' WHERE key='schema_version'")}), "plus récente")
        packed = self.rebuilt(change={
            base: self.edited("INSERT INTO account VALUES(1,'pirate','a:b','2026')", "INSERT OR REPLACE INTO meta VALUES('session_secret','pirate')",
                              "INSERT INTO devices(id, name, token_hash, created_at) VALUES('p','p','p','p')"),
            "comptes.db": self.edited("UPDATE users SET hash='pirate'")})
        self.assertEqual(self.bring_back(packed).status_code, 200)
        with db.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM account WHERE username='pirate'").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM devices").fetchone()[0], 0)
            self.assertNotEqual(db.get_meta(connection, "session_secret"), "pirate")
        with registry.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM users WHERE hash='pirate'").fetchone()[0], 0)

    def test_database_of_an_older_version(self):
        """« Base complète (.db) » au schéma 1 : mise à niveau dans la zone temporaire, puis restaurée."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ancienne.db"
            with contextlib.closing(sqlite3.connect(path)) as connection:
                connection.executescript(db.SCHEMA)
                connection.execute("INSERT INTO meta VALUES('schema_version','0')")
                connection.execute("INSERT INTO local_possessions VALUES('ancien',1,NULL)")
                connection.commit()
            content = path.read_bytes()
        response = self.bring_back(content, whole=False)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(owned(), {"ancien"})
        self.assertEqual(owned("b" * 16), {"bureau-1"})
        with db.session() as connection:
            self.assertEqual(migrations.current_version(connection), migrations.LATEST)

    def test_full_storage(self):
        with mock.patch.object(vault.shutil, "disk_usage", return_value=mock.Mock(free=1000)):
            response = self.client.post("/api/coffre/archive", json={"whole": True}, headers=H)
            self.assertEqual(response.status_code, 422)
            self.assertIn("Espace insuffisant", response.json()["detail"])
        content = self.archive()
        with mock.patch.object(vault.shutil, "disk_usage", return_value=mock.Mock(free=1000)):
            self.refused(content, "Espace insuffisant")
        with mock.patch.object(vault, "_write", side_effect=OSError(errno.ENOSPC, "plein")):
            response = self.client.post("/api/coffre/archive", json={"whole": True}, headers=H)
            self.assertIn("insuffisant", response.json()["detail"])
        self.assertEqual(list((vault.home() / "envoi").iterdir()), [])


class SwitchTests(VaultBase):
    def prepared(self):
        content = self.archive()
        own("apres")
        return self.deposit(content).json()["id"]

    def test_failure_during_the_switch_restores_everything(self):
        token = self.prepared()
        real, seen = Path.replace, []

        def breaks(path, target):
            if vault.home() / "depots" in path.parents and path.name != "depot.json":
                seen.append(path)
                if len(seen) == 2:
                    raise OSError("disque retiré")
            return real(path, target)
        with mock.patch.object(Path, "replace", breaks):
            response = self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("vos données d'avant sont en place", response.json()["detail"])
        self.assertIn("apres", owned())
        self.assertEqual(owned("b" * 16), {"bureau-1"})
        self.assertFalse((vault.home() / "bascule.json").exists())
        # Le fichier déposé est toujours là : second essai.
        self.assertEqual(self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H).status_code, 200)
        self.assertNotIn("apres", owned())

    def test_a_switch_that_never_started_leaves_no_return_point(self):
        """Un point de retour vide, choisi ensuite, viderait la collection."""
        real = Path.write_text
        for name in ("bascule.part", "retour.json"):
            token = self.prepared()

            def full(path, *args, _name=name, **kwargs):
                if path.name == _name:
                    raise OSError(errno.ENOSPC, "plein")
                return real(path, *args, **kwargs)
            with self.subTest(name), mock.patch.object(Path, "write_text", full):
                response = self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H)
                self.assertEqual(response.status_code, 422)
                self.assertIn("insuffisant", response.json()["detail"])
            self.assertEqual((vault.returns(), list(vault.home().glob("retour-*"))), ([], []))
            self.assertIn("apres", owned())

    def test_incomplete_return_points_are_neither_shown_nor_used(self):
        self.assertEqual(self.restore(self.prepared()), 200)
        name = vault.returns()[0]["name"]
        (vault.home() / name / "comptes.db").unlink()
        self.assertEqual(vault.returns(), [])
        before = owned()
        with self.assertRaises(LookupError):
            vault.go_back(name)
        self.assertEqual(owned(), before)

    def test_stop_while_the_return_point_is_erased(self):
        class Cut(BaseException):
            pass
        token, real = self.prepared(), vault.shutil.rmtree

        def cut(path, *args, **kwargs):
            if Path(path).parent == vault.home() and not Path(path).name == "envoi":
                raise Cut
            return real(path, *args, **kwargs)
        with mock.patch.object(vault, "_check", side_effect=OSError("panne")), mock.patch.object(vault.shutil, "rmtree", cut), self.assertRaises(Cut):
            vault.restore(token)
        vault._close_all()
        own("saisi-ensuite")
        vault._close_all()
        self.assertFalse(vault.recover())  # déjà défaite : le journal resté là ne se rejoue pas
        self.assertLessEqual({"apres", "saisi-ensuite"}, owned())
        self.assertEqual((vault.returns(), [p.name for p in vault.home().iterdir() if p.name not in ("depots", "envoi")]), ([], []))

    def test_journal_that_cannot_be_erased(self):
        token, real = self.prepared(), Path.unlink

        def stuck(path, *args, **kwargs):
            if path.name == "bascule.json":
                raise OSError(errno.EIO, "panne")
            return real(path, *args, **kwargs)
        with mock.patch.object(Path, "unlink", stuck):
            self.assertEqual(self.restore(token), 422)  # défaite tout de suite, et dite
            self.assertIn("apres", owned())
        own("saisi-ensuite")
        covers.receive(COVER, PNG)  # dossier « absent » au moment de la bascule : rejouer le journal l'effacerait
        vault._close_all()
        self.assertFalse(vault.recover())
        self.assertLessEqual({"apres", "saisi-ensuite"}, owned())
        self.assertTrue((covers.directory() / COVER).exists())
        self.assertEqual(self.restore(token), 200)

    def test_power_cut_at_every_step_is_undone_at_the_next_start(self):
        class Cut(BaseException):
            pass
        real = Path.replace
        for stop in range(1, 12):
            with self.subTest(stop):
                own("apres")
                token = self.prepared()
                count = 0

                def cut(path, target):
                    nonlocal count
                    if (vault.home() / "bascule.json").exists():
                        count += 1
                        if count == stop:
                            raise Cut
                    return real(path, target)
                with mock.patch.object(Path, "replace", cut), mock.patch.object(vault, "recover"):
                    try:
                        vault.restore(token)
                    except Cut:
                        pass
                    else:
                        break  # plus d'étape à couper
                vault._close_all()
                self.assertTrue(vault.recover())
                self.assertIn("apres", owned())
                self.assertEqual(owned("b" * 16), {"bureau-1"})
        self.assertGreater(stop, 5)

    def restore(self, token):
        return self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H).status_code

    def test_refused_while_any_task_runs_in_any_collection(self):
        token = self.prepared()
        go, started = threading.Event(), threading.Event()

        def work():
            started.set()
            go.wait(20)
        with db.use("b" * 16):  # une autre collection que celle de la requête
            thread = db.spawn(work)
        started.wait(20)
        self.assertEqual(self.restore(token), 409)
        go.set()
        thread.join(20)
        job = jobs.Job("prix", "déjà en cours")  # relevé annoncé, fil pas encore parti
        with db.use("b" * 16), mock.patch.object(jobs, "_spawn", lambda run, name: None):
            job.start(lambda: None)
        self.assertEqual(self.restore(token), 409)
        with db.use("b" * 16):
            job.update(running=False)
            sync.state["running"] = True
        self.assertEqual(self.restore(token), 409)
        with db.use("b" * 16):
            sync.state["running"] = False
        seen = []
        with mock.patch.object(scheduler, "tick", lambda: (seen.append(self.restore(token)), scheduler._stop.set())), \
                mock.patch.object(scheduler._stop, "wait", lambda _s: bool(seen)):
            scheduler._loop()
        scheduler._stop.clear()
        self.assertEqual(seen, [409])
        self.assertIn("apres", owned())
        self.assertEqual(self.restore(token), 200)
        point = vault.returns()[0]["name"]
        with db.working(), self.assertRaises(vault.Busy):
            vault.go_back(point)

    def test_next_request_of_a_reused_connection_is_not_taken_for_an_old_one(self):
        """uvicorn : la requête suivante hérite du contexte de celle qui a précédé la restauration."""
        def later():
            db.begin()
            with db.LOCK:
                db._replacements += 1
                db._replaced.update(dict.fromkeys((db.DEFAULT, db.REGISTRY), db._replacements))
            with self.assertRaises(db.Replaced), db.session():
                pass
            request = main.Request({"type": "http", "method": "GET", "path": "/api/data", "query_string": b"",
                                    "headers": [(b"cookie", f"{auth.COOKIE}={auth_cookie}".encode())]})

            async def answer(_request):
                return main.JSONResponse({"ok": True})
            return asyncio.run(main.security(request, answer)).status_code
        with mock.patch.object(config, "PHONE", True):
            auth_cookie = auth.issue(auth.PHONE_USER)
            self.assertEqual(contextvars.copy_context().run(later), 200)

    def test_a_task_asked_during_the_switch_starts_after_it(self):
        token = self.prepared()
        seen, threads = [], []
        real = vault._switch

        def switch(*args, **kwargs):
            threads.append(db.spawn(lambda: seen.append(owned())))
            threads[0].join(.3)
            self.assertEqual(seen, [])  # elle attend
            real(*args, **kwargs)
        with mock.patch.object(vault, "_switch", switch):
            self.assertEqual(self.restore(token), 200)
        threads[0].join(20)
        self.assertEqual(len(seen), 1)
        self.assertNotIn("apres", seen[0])  # et lit les données restaurées

    def test_a_request_begun_before_the_switch_never_writes_after_it(self):
        """Lecture en ligne pendant une restauration : boutique (collection), créateur (registre), fil resté en route."""
        go, reading = threading.Event(), threading.Event()
        late, answers = [], []

        def shop(shop, url, *_args):  # seul le réseau est remplacé : la route écrit elle-même cache et état « Boutiques »
            reading.set()
            go.wait(20)
            return {"shop": shop["id"], "name": shop["name"], "condition": None, "url_recherche": url, "results": [], "checked_at": "2099",
                    "detail": None, "cached": False, "status": "ok"}

        def creator(*_args):
            reading.set()
            go.wait(20)
            registry.set_meta("ecrit_trop_tard", "1")

        def ask(method, path, **values):
            answers.append(TestClient(main.app, cookies=dict(self.client.cookies)).request(method, path, headers=H, **values))
        with db.session() as connection:
            connection.execute("INSERT INTO connectors(id, enabled) VALUES('shops',1) ON CONFLICT(id) DO UPDATE SET enabled=1")
        for name, target, call in (("boutique", mock.patch.object(pricing, "_search_one", shop), ("GET", "/api/shops/search?q=essai")),
                                   ("suivi", mock.patch.object(creators, "refresh", creator), ("POST", "/api/createurs/fiche/anilist:1/actualiser"))):
            with self.subTest(name):
                go.clear()
                reading.clear()
                token = self.prepared()
                with target:
                    thread = threading.Thread(target=ask, args=call)
                    thread.start()
                    self.assertTrue(reading.wait(20), answers and answers[-1].text)
                    self.assertEqual(self.restore(token), 200)  # la requête n'est pas attendue
                    go.set()
                    thread.join(20)
                self.assertEqual(answers[-1].status_code, 409, answers[-1].text)
                self.assertIn("rechargez", answers[-1].json()["detail"])
                with db.session() as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM shop_cache").fetchone()[0], 0)
                    self.assertIsNone(connection.execute("SELECT last_ok FROM connectors WHERE id='shops'").fetchone()[0])
                self.assertIsNone(registry.get_meta("ecrit_trop_tard"))
                own("apres")
        # Fil lancé par une tâche et qui lui survit (délai de boutique dépassé).
        token, holder = self.prepared(), []

        def survivor():
            go.wait(20)
            try:
                with db.session() as connection:
                    db.set_meta(connection, "ecrit_trop_tard", "1")
            except db.Replaced:
                late.append("refusé")
        go.clear()
        db.spawn(lambda: holder.append(threading.Thread(target=contextvars.copy_context().run, args=(survivor,))) or holder[0].start()).join(20)
        self.assertEqual(self.restore(token), 200)
        go.set()
        holder[0].join(20)
        self.assertEqual(late, ["refusé"])
        # Une seule collection restaurée : les requêtes des autres continuent.
        content = self.archive(whole=False)
        context = contextvars.copy_context()
        context.run(db.begin)
        self.assertEqual(self.bring_back(content, whole=False).status_code, 200)
        context.run(own, "bureau-2", "b" * 16)
        with self.assertRaises(db.Replaced):
            context.run(own, "apres")

    def test_a_failed_restore_lets_tasks_run_again(self):
        token = self.prepared()
        with mock.patch.object(vault, "_switch", side_effect=vault.VaultError("non")):
            self.assertEqual(self.restore(token), 422)
        done = threading.Event()
        db.spawn(done.set)
        self.assertTrue(done.wait(20))


class RightsTests(AccessBase):
    """Une restauration complète n'augmente jamais les droits d'un compte existant."""

    def archive(self):
        return self.admin.post("/api/coffre/archive", json={"whole": True}).content

    def restore(self, content):
        found = self.admin.post("/api/coffre/depot", content=content).json()
        done = self.admin.post(f"/api/coffre/depot/{found['id']}/restaurer", json={"whole": True})
        self.assertEqual(done.status_code, 200, done.text)
        return found["accounts"]

    def login(self, name, password=PASSWORD):
        client = self.connect()
        return client.post("/api/login", json={"username": name, "password": password}).status_code, client

    def share(self, user, role):
        self.assertEqual(self.admin.put(f"/api/collections/{db.DEFAULT}/membres/{user}", json={"role": role}).status_code, 200)

    def test_removed_rights_stay_removed(self):
        ids = {name: self.account(name, "admin" if name in ("eve", "max") else "membre")[1] for name in ("eve", "max", "tom", "lea", "zoe")}
        for name, role in (("tom", "lecteur"), ("lea", "contributeur")):
            self.share(ids[name], role)
        content = self.archive()
        self.admin.patch(f"/api/comptes/{ids['eve']}", json={"disabled": True})
        self.admin.patch(f"/api/comptes/{ids['max']}", json={"role": "membre"})
        self.admin.delete(f"/api/collections/{db.DEFAULT}/membres/{ids['tom']}")
        self.share(ids["lea"], "lecteur")
        self.share(ids["zoe"], "lecteur")  # accordé depuis : il reste
        self.assertEqual(self.restore(content), {"disabled": [], "removed": []})
        self.assertEqual(self.login("eve")[0], 401)
        status, former = self.login("max")
        self.assertEqual((status, former.get("/api/comptes").status_code), (200, 403))
        self.assertEqual({n: registry.role_of(ids[n], db.DEFAULT) for n in ("tom", "lea", "zoe")}, {"tom": None, "lea": "lecteur", "zoe": "lecteur"})
        self.assertEqual(self.admin.get("/api/comptes").status_code, 200)  # l'administrateur garde la main

    def test_unknown_accounts_come_back_disabled_and_the_return_is_not_a_way_around(self):
        content = self.archive()
        _, new = self.account("nina")
        self.share(new, "contributeur")
        self.assertEqual(self.restore(content), {"disabled": [], "removed": ["nina"]})
        self.assertIsNone(registry.user(new))
        self.assertEqual(self.admin.post(f"/api/coffre/retour/{vault.returns()[0]['name']}", json={}).status_code, 200)
        self.assertEqual(self.login("nina")[0], 401)
        self.assertEqual(self.admin.patch(f"/api/comptes/{new}", json={"disabled": False}).status_code, 200)
        self.assertEqual(self.login("nina")[0], 200)  # son mot de passe n'a jamais quitté cette instance
        self.assertEqual(registry.role_of(new, db.DEFAULT), "contributeur")

    def test_new_server_stays_usable(self):
        _, lea = self.account("lea")
        _, eve = self.account("eve", "admin")
        self.share(lea, "lecteur")
        self.fill(registry.visible(lea)[0]["id"], "Série de Léa")
        content = self.archive()
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(config, DATA_DIR=Path(folder), DB_PATH=Path(folder) / "t.db"):
            db.reset_for_tests()
            try:
                auth.create_account("damien", "un-autre-mot-de-passe")
                self.admin = self.connect(auth.issue("damien"))
                self.assertEqual(self.restore(content), {"disabled": ["eve", "lea"], "removed": []})
                self.assertEqual(self.admin.get("/api/comptes").status_code, 200)
                self.assertEqual(self.login("damien", "un-autre-mot-de-passe")[0], 200)
                self.assertEqual(self.login("lea")[0], 401)
                fresh = "nouveau-mot-de-passe"
                self.assertEqual(self.admin.patch(f"/api/comptes/{lea}", json={"disabled": False, "password": fresh}).status_code, 200)
                status, client = self.login("lea", fresh)
                self.assertEqual(status, 200)
                own_one = registry.visible(lea)[0]["id"]
                self.assertIn("Série de Léa", client.get("/api/data", headers={"X-MangaTrack-Collection": own_one}).text)
                self.assertEqual(registry.role_of(lea, db.DEFAULT), "lecteur")
                self.assertIsNotNone(registry.user(eve)["disabled_at"])
            finally:
                db.reset_for_tests()

    def test_forged_registry_gives_nothing(self):
        """Registre modifié : autre propriétaire, administrateur ajouté, compte principal désactivé."""
        _, lea = self.account("lea")
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.archive())) as source, zipfile.ZipFile(out, "w") as target:
            sheet = json.loads(source.read("manifeste.json"))
            blob = RefusalTests.edited(f"UPDATE collections SET owner_id='{lea}'", "UPDATE users SET disabled_at='2026', role='membre' WHERE id='proprietaire'",
                                       f"UPDATE users SET role='admin', kind='historique' WHERE id='{lea}'",
                                       "INSERT INTO users(id, username, hash, kind, role, created_at) VALUES('p','pirate','x:y','historique','admin','2026')")(source.read("comptes.db"))
            sheet["files"]["comptes.db"] = {"size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            target.writestr("manifeste.json", json.dumps(sheet))
            for name in sheet["files"]:
                target.writestr(name, blob if name == "comptes.db" else source.read(name))
        self.assertEqual(self.restore(out.getvalue()), {"disabled": ["pirate"], "removed": []})
        self.assertEqual(registry.collection(db.DEFAULT)["owner_id"], registry.OWNER)
        found = {u: registry.user(u) for u in (registry.OWNER, lea, "p")}
        self.assertEqual((found[registry.OWNER]["role"], found[registry.OWNER]["disabled_at"]), ("admin", None))
        self.assertEqual((found[lea]["role"], found[lea]["kind"]), ("membre", "compte"))
        self.assertEqual((found["p"]["role"], found["p"]["kind"], found["p"]["hash"], bool(found["p"]["disabled_at"])), ("membre", "compte", None, True))

    def damage(self, collection, content=b"abime" * 2000):
        db.close(collection)
        path = db.path(collection)
        for suffix in ("-wal", "-shm"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        path.write_bytes(content) if content else path.unlink()
        return path

    def with_a_damaged_one(self, content=b"abime" * 2000):
        """Principale et « Été » lisibles, « Deux » abîmée. → (Deux, Été, fichier abîmé)."""
        second, third = self.new_collection(self.admin, "Deux"), self.new_collection(self.admin, "Été")
        for collection, title in ((db.DEFAULT, "Dans la principale"), (second, "Dans Deux"), (third, "Dans Été")):
            self.fill(collection, title)
        return second, third, self.damage(second, content)

    def titles(self, collection):
        with db.use(collection), db.session() as connection:
            return {r[0] for r in connection.execute("SELECT title FROM series")}

    def test_partial_archive_names_what_is_missing_and_leaves_it_alone(self):
        second, third, path = self.with_a_damaged_one()
        self.assertEqual(self.admin.get("/api/coffre").json()["unreadable"], ["Deux"])
        made = self.admin.post("/api/coffre/archive", json={"whole": True})
        self.assertEqual(made.status_code, 200, made.text)
        self.assertEqual(json.loads(unquote(made.headers["X-Backup-Missing"])), ["Deux"])
        self.assertIn("mangatrack-partiel-", made.headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(made.content)) as archive:
            sheet = json.loads(archive.read("manifeste.json"))
        self.assertEqual((sheet["scope"], sheet["missing"], [c["name"] for c in sheet["collections"]]),
                         ("partiel", [{"id": second, "name": "Deux"}], ["Ma collection", "Été"]))
        self.fill(third, "Ajoutée depuis")
        found = self.admin.post("/api/coffre/depot", content=made.content).json()
        self.assertEqual((found["scope"], [c["name"] for c in found["missing"]]), ("partiel", ["Deux"]))
        self.assertEqual(self.admin.post(f"/api/coffre/depot/{found['id']}/restaurer", json={"whole": True}).status_code, 200)
        self.assertEqual(self.titles(third), {"Dans Été"})
        self.assertEqual(path.read_bytes(), b"abime" * 2000)  # intacte : ni effacée, ni recréée vide
        self.assertEqual(registry.collection(second)["name"], "Deux")
        # Retour arrière : elle reste là aussi, même remise en état entre-temps.
        path.unlink()
        with registry.session() as connection:
            row = tuple(connection.execute("SELECT * FROM collections WHERE id=?", (second,)).fetchone())
            connection.execute("DELETE FROM collections WHERE id=?", (second,))
        self.fill(second, "Réparée")
        with registry.session() as connection:
            connection.execute(f"INSERT INTO collections VALUES({','.join('?' * len(row))})", row)
        self.assertEqual(self.admin.post(f"/api/coffre/retour/{vault.returns()[0]['name']}", json={}).status_code, 200)
        self.assertEqual((self.titles(second), self.titles(third)), ({"Réparée"}, {"Dans Été", "Ajoutée depuis"}))

    def test_partial_archive_on_a_new_server_and_forged_ones(self):
        second, third, _ = self.with_a_damaged_one()
        content = self.archive()
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(config, DATA_DIR=Path(folder), DB_PATH=Path(folder) / "t.db"):
            db.reset_for_tests()
            try:
                auth.create_account("damien", PASSWORD)
                self.admin = self.connect(auth.issue("damien"))
                self.restore(content)
                self.assertIsNone(registry.collection(second))  # pas de collection sans fichier
                self.assertEqual((self.titles(db.DEFAULT), self.titles(third)), ({"Dans la principale"}, {"Dans Été"}))
                for change in ({"scope": "complet"}, {"missing": []}, {"missing": [{"id": third, "name": "Été"}]}):
                    out = io.BytesIO()
                    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(out, "w") as target:
                        for name in source.namelist():
                            target.writestr(name, json.dumps({**json.loads(source.read(name)), **change}) if name == "manifeste.json" else source.read(name))
                    refused = self.admin.post("/api/coffre/depot", content=out.getvalue())
                    self.assertEqual((refused.status_code, "incohérent" in refused.text), (422, True), change)
            finally:
                db.reset_for_tests()

    def test_partial_archive_leaves_nobody_without_a_collection(self):
        _, lea = self.account("lea")
        self.damage(registry.visible(lea)[0]["id"])
        content = self.archive()
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(config, DATA_DIR=Path(folder), DB_PATH=Path(folder) / "t.db"):
            db.reset_for_tests()
            try:
                auth.create_account("damien", PASSWORD)
                self.admin = self.connect(auth.issue("damien"))
                self.restore(content)
                self.admin.patch(f"/api/comptes/{lea}", json={"disabled": False, "password": PASSWORD})
                self.assertEqual(self.login("lea")[1].get("/api/data").status_code, 200)
            finally:
                db.reset_for_tests()

    def test_damage_seen_only_while_copying(self):
        """Première page saine, suite abîmée : `registry.readable` ne voit rien."""
        second, _, _ = self.with_a_damaged_one()
        self.damage(second, None)
        with registry.session() as connection:
            row = tuple(connection.execute("SELECT * FROM collections WHERE id=?", (second,)).fetchone())
            connection.execute("DELETE FROM collections WHERE id=?", (second,))
        for number in range(30):
            self.fill(second, f"Série {number}")
        db.close(second)
        blob = bytearray(db.path(second).read_bytes())
        for start in range(8 * 4096, len(blob), 4096):
            blob[start:start + 200] = b"\xff" * 200
        db.path(second).write_bytes(blob)
        with registry.session() as connection:
            connection.execute(f"INSERT INTO collections VALUES({','.join('?' * len(row))})", row)
        made = self.admin.post("/api/coffre/archive", json={"whole": True})
        self.assertEqual((made.status_code, json.loads(unquote(made.headers.get("X-Backup-Missing", "[]")))), (200, ["Deux"]), made.text[:200])

    def test_partial_nights_never_purge_the_last_complete_archive(self):
        def names(kind):
            return sorted(p.name for p in Path(folder).glob(f"mangatrack-{kind}-*.zip"))
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, BACKUP_DIR=folder), mock.patch.object(backup, "KEEP", 1), \
                mock.patch.object(config, "SYNC_HOUR", 0):
            self.assertIsNotNone(backup.run_scheduled())
            whole, last = names("complet"), self.admin.get("/api/coffre").json()["last_nightly"]
            self.assertEqual((len(whole), bool(last)), (1, True))
            second, _, _ = self.with_a_damaged_one()
            for day in ("20270101", "20270102"):
                with mock.patch.object(vault.timeutil, "now", return_value=vault.timeutil.now().replace(year=2027, month=1, day=int(day[-2:]))):
                    self.assertIsNotNone(backup.run_scheduled())
            self.assertEqual((names("complet"), len(names("partiel"))), (whole, 1))
            state = self.admin.get("/api/coffre").json()
            self.assertEqual((state["nightly_missing"], state["last_nightly"]), (["Deux"], last))
            # Collection principale abîmée : la nuit sauvegarde tout de même les autres.
            kept = sorted(p.name for p in Path(folder).glob("*.db"))
            self.damage(db.DEFAULT)
            registry.set_meta("scheduled_backup_day", "")
            for old in Path(folder).glob("mangatrack-partiel-*"):
                old.unlink()
            scheduler._nightly_backup()
            with zipfile.ZipFile(Path(folder) / names("partiel")[0]) as archive:
                sheet = json.loads(archive.read("manifeste.json"))
            self.assertEqual(({c["name"] for c in sheet["missing"]}, [c["name"] for c in sheet["collections"]]), ({"Ma collection", "Deux"}, ["Été"]))
            self.assertEqual((names("complet"), sorted(p.name for p in Path(folder).glob("*.db"))), (whole, kept))

    def test_nothing_readable_is_a_failure(self):
        self.fill(db.DEFAULT)
        self.damage(db.DEFAULT)
        with self.assertRaisesRegex(vault.VaultError, "Aucune collection"):
            vault.create()

    def test_a_damaged_collection_can_be_restored(self):
        second = self.new_collection(self.admin, "Deux")
        self.fill(second)
        content = self.archive()
        there = {"X-MangaTrack-Collection": second}
        for damage in (b"abime" * 2000, None):
            for whole in (False, True):
                with self.subTest(damage=bool(damage), whole=whole):
                    self.damage(second, damage)
                    refused = self.admin.post("/api/coffre/archive", json={"whole": False}, headers=there)
                    self.assertEqual(refused.status_code, 422, refused.text)
                    self.assertIn("« Deux » est illisible", refused.json()["detail"])
                    self.assertEqual(self.admin.get("/api/coffre", headers=there).status_code, 200)
                    if whole:
                        self.restore(content)
                    else:
                        token = self.admin.post("/api/coffre/depot", content=content, headers=there).json()["id"]
                        done = self.admin.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": False, "source": second}, headers=there)
                        self.assertEqual(done.status_code, 200, done.text)
                    self.assertIn("Série fictive", self.admin.get("/api/data", headers=there).text)

    def test_the_preview_of_accounts_is_for_the_administrator(self):
        lea, _ = self.account("lea")
        self.assertNotIn("accounts", lea.post("/api/coffre/depot", content=self.archive()).json())
