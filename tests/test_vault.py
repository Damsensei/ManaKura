"""Sauvegarde complète et restauration (app/vault.py, app/sealed.py) : contenu, secrets, refus, retour arrière, coupure."""
import contextlib
import errno
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, backup, config, covers, db, dbcopy, main, migrations, registry, runtime, sealed, vault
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
        with registry.session() as connection:
            connection.execute("INSERT INTO users(id, username, hash, kind, created_at) VALUES('u2','lea','sel:hachage','compte','2026')")
            connection.execute("INSERT INTO collections(id, name, owner_id, created_at) VALUES(?,?,?,?)", ("b" * 16, "Bureau", "u2", "2026"))
        own("maison-1")
        own("bureau-1", "b" * 16)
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
        self.assertFalse((vault.home() / "envoi").exists())  # rien ne reste après l'envoi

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
        self.assertFalse((vault.home() / "envoi").exists())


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

    def test_refused_while_a_synchronisation_runs(self):
        token = self.prepared()
        with mock.patch.object(vault, "_working", return_value=True):
            response = self.client.post(f"/api/coffre/depot/{token}/restaurer", json={"whole": True}, headers=H)
        self.assertEqual(response.status_code, 409)
        self.assertIn("apres", owned())
