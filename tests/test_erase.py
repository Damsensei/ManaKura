"""Supprimer une collection archivée (app/erase.py) : droits, dégâts limités à elle, coupure, restauration, téléphones."""
import json
import os
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

from app import auth, config, covers, db, erase, jobs, library, link, main, registry, vault
from fastapi.testclient import TestClient
from tests.test_access import PASSWORD, AccessBase, H, on
from tests.test_link import LinkBase
from tests.test_vault import COVER, PNG


class EraseBase(AccessBase):
    def setUp(self):
        super().setUp()
        self.old = self.new_collection(self.admin, "Vieille  étagère")
        self.fill(self.old, "Oubliée")
        with db.use(self.old):
            covers.receive(COVER, PNG)

    def archive(self, collection=None):
        self.assertEqual(self.admin.post(f"/api/collections/{collection or self.old}/archiver").status_code, 200)

    def erase(self, client=None, collection=None, name="Vieille étagère"):
        return (client or self.admin).request("DELETE", f"/api/collections/{collection or self.old}", json={"name": name})

    def folders(self):
        return sorted(p.name for p in (Path(config.DATA_DIR) / "collections").iterdir())

    def ids(self, client=None):
        return [c["id"] for c in (client or self.admin).get("/api/collections").json()]

    def restart(self):
        db.reset_for_tests()
        db._erased.clear()
        vault.recover()
        erase.recover()


class RulesTests(EraseBase):
    def test_archived_owner_and_exact_name_are_required(self):
        lea, lea_id = self.account("lea")
        self.assertEqual(self.erase().status_code, 409)  # pas archivée
        self.assertEqual(self.admin.get(f"/api/collections/{self.old}/suppression").status_code, 409)
        self.archive()
        self.assertEqual(self.erase(lea).status_code, 404)  # étrangère : son existence n'est pas révélée
        for role in ("lecteur", "contributeur"):
            self.admin.put(f"/api/collections/{self.old}/membres/{lea_id}", json={"role": role})
            self.assertEqual(self.erase(lea).status_code, 403)
            self.assertEqual(lea.get(f"/api/collections/{self.old}/suppression").status_code, 403)
        for name in ("vieille étagère", "Vieille", "Ma collection"):
            self.assertEqual(self.erase(name=name).status_code, 409, name)
        self.assertEqual(self.erase(name="").status_code, 422)
        self.assertIn(self.old, self.ids())
        self.assertEqual(self.erase().status_code, 200)
        self.assertNotIn(self.old, self.ids())
        self.assertEqual(self.erase().status_code, 404)

    def test_first_collection_and_strange_identifiers_are_never_touched(self):
        self.archive(db.DEFAULT)
        refused = self.erase(collection=db.DEFAULT, name="Ma collection")
        self.assertEqual(refused.status_code, 409)
        self.assertIn("principale", refused.json()["detail"])
        self.assertTrue(config.DB_PATH.exists())
        for value in ("", "..", "../..", "A" * 16, "0" * 15, "0" * 17, "0" * 16 + "/", "0" * 15 + "\n"):
            with self.assertRaises(ValueError, msg=repr(value)):
                erase._folder(value) if value else erase._folder(db.DEFAULT)

    def test_a_folder_that_is_a_link_is_refused(self):
        self.archive()
        folder, elsewhere = db.path(self.old).parent, Path(config.DATA_DIR) / "ailleurs"
        db.close(self.old)
        folder.rename(elsewhere)
        if os.name == "nt":  # jonction : aucun droit particulier demandé
            subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(elsewhere)], check=True, capture_output=True)
        else:
            folder.symlink_to(elsewhere, target_is_directory=True)
        self.assertEqual(self.erase().status_code, 409)
        self.assertTrue((elsewhere / "manakura.db").exists())
        self.assertIn(self.old, self.ids())

    def test_preview_says_what_is_lost_and_who_loses_access(self):
        _, lea = self.account("lea")
        self.admin.put(f"/api/collections/{self.old}/membres/{lea}", json={"role": "lecteur"})
        with db.use(self.old), db.session() as connection:
            connection.execute("INSERT INTO devices(id, name, token_hash, created_at) VALUES('d','Pixel fictif','x','2026')")
        self.archive()
        loss = self.admin.get(f"/api/collections/{self.old}/suppression").json()
        self.assertEqual((loss["counts"]["volumes"], loss["members"], loss["devices"]), (3, [{"username": "lea", "role": "lecteur"}], ["Pixel fictif"]))
        self.assertNotIn("token_hash", json.dumps(loss))
        self.assertEqual(self.admin.post("/api/coffre/archive", headers=on(self.old), json={}).status_code, 200)  # sauvegarde d'abord


class IsolationTests(EraseBase):
    def test_only_this_collection_and_its_accesses_go(self):
        lea, lea_id = self.account("lea")
        self.fill(db.DEFAULT, "Gardée")
        kept = self.new_collection(self.admin, "Bureau")
        for collection in (self.old, kept):
            self.admin.put(f"/api/collections/{collection}/membres/{lea_id}", json={"role": "contributeur"})
        lea.post(f"/api/collections/{self.old}/activer")
        self.admin.post(f"/api/collections/{self.old}/activer")
        token = self.admin.post("/api/account/api-token", headers=on(self.old)).json()["token"]
        code = self.admin.post("/api/appareils/code", headers=on(self.old), json={}).json()["code"]
        self.assertEqual(self.connect().get("/api/stats", headers={"Authorization": f"Bearer {token}"}).status_code, 200)
        with registry.session() as connection:
            before = [tuple(r) for r in connection.execute("SELECT id, username, role, session_version FROM users ORDER BY id")]
        self.archive()
        self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(self.folders(), sorted({kept, *self.ids(lea)} - {db.DEFAULT, self.old}))
        with registry.session() as connection:
            self.assertEqual([tuple(r) for r in connection.execute("SELECT id, username, role, session_version FROM users ORDER BY id")], before)
            self.assertEqual([r[0] for r in connection.execute("SELECT collection_id FROM members")], [kept])
        self.assertEqual(len(self.admin.get("/api/data").json()["volumes"]), 3)  # retour à une collection ouverte
        self.assertEqual(lea.get("/api/data").status_code, 200)
        for client in (lea, self.admin):
            self.assertEqual(client.get("/api/data", headers=on(self.old)).status_code, 404)
        self.assertEqual(self.connect().get("/api/stats", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        self.assertEqual(self.connect().post("/api/appareils/associer", json={"code": code, "name": "x"}).status_code, 403)
        self.assertNotIn(self.old, self.folders())

    def test_running_task_or_backup_is_waited_for(self):
        self.archive()
        with db.working():
            self.assertEqual(self.erase().status_code, 409)
        with vault._exclusive():
            self.assertEqual(self.erase().status_code, 409)
        self.assertIn(self.old, self.folders())
        self.assertEqual(self.erase().status_code, 200)

    def test_request_started_before_stops_and_recreates_nothing(self):
        self.archive()
        answers = []

        def late():
            db.begin()
            with db.use(self.old):
                ready.set()
                done.wait(20)
                for action in (lambda: covers.receive(COVER, PNG), lambda: library.create_series(title="x", publisher="y", released=1, owned="1")):
                    try:
                        action()
                    except db.Replaced as error:
                        answers.append(str(error))
        ready, done = threading.Event(), threading.Event()
        thread = threading.Thread(target=late)
        thread.start()
        ready.wait(20)
        self.assertEqual(self.erase().status_code, 200)
        done.set()
        thread.join(20)
        self.assertEqual(answers, [db.ERASED] * 2)
        self.assertNotIn(self.old, self.folders())
        self.assertEqual(registry.damaged, set())

    def test_damaged_collection_can_go(self):
        self.archive()
        db.close(self.old)
        for name in ("-wal", "-shm", ""):
            Path(f"{db.path(self.old)}{name}").unlink(missing_ok=True)
        db.path(self.old).write_bytes(b"abime" * 500)
        loss = self.admin.get(f"/api/collections/{self.old}/suppression").json()
        self.assertIsNone(loss["counts"])
        self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(registry.damaged, set())


class InterruptionTests(EraseBase):
    def setUp(self):
        super().setUp()
        self.archive()

    def stop(self, target, name):
        """Arrêt brutal à cet endroit : rien de ce qui suit ne s'exécute, pas même la remise en place."""
        class Stop(BaseException):
            pass
        real = Path.rename

        def rename(path, to):
            if stopped:
                raise Stop
            return real(path, to)
        stopped = []

        def crash(*_args, **_kwargs):
            stopped.append(1)
            raise Stop
        with mock.patch.object(target, name, crash), mock.patch.object(Path, "rename", rename), self.assertRaises(Stop):
            erase.erase(registry.collection(self.old), "Vieille étagère")
        self.assertEqual(stopped, [1])

    def test_stop_before_the_registry_puts_everything_back(self):
        self.stop(erase.timeutil, "now_iso")
        self.assertNotIn(self.old, self.folders())
        self.restart()
        self.assertIn(self.old, self.ids())
        self.assertEqual(self.folders(), [self.old])
        self.assertEqual(self.admin.get("/api/collections").json()[1]["volumes"], 3)
        with db.use(self.old):
            self.assertTrue(covers.path_of(COVER))
        self.assertEqual(self.erase().status_code, 200)

    def test_data_set_aside_without_a_recorded_erasure_are_never_swept(self):
        folder = db.path(self.old).parent
        aside = folder.with_name(f"efface-{self.old}-{1:016x}")
        db.close(self.old)
        folder.rename(aside)
        folder.mkdir()  # recréé vide entre-temps
        erase.recover()
        self.assertTrue((aside / "manakura.db").exists())

    def test_stop_after_the_registry_finishes_at_the_next_start(self):
        self.stop(db, "erased")
        self.assertNotIn(self.old, self.ids())
        self.assertEqual(len(self.folders()), 1)
        self.restart()
        self.assertEqual(self.folders(), [])
        self.assertNotIn(self.old, self.ids())

    def test_open_file_refuses_and_changes_nothing(self):
        with mock.patch.object(Path, "rename", side_effect=PermissionError(13, "utilisé")), mock.patch.object(erase.time, "sleep"):
            refused = self.erase()
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Rien n'a été supprimé", refused.json()["detail"])
        self.assertEqual(self.admin.get("/api/collections").json()[1]["volumes"], 3)

    @unittest.skipUnless(os.name == "nt", "verrou de fichier propre à Windows")
    def test_really_open_file_on_windows(self):
        with db.use(self.old):
            picture = covers.path_of(COVER)
        with open(picture, "rb"):
            self.assertEqual(self.erase().status_code, 409)
        self.assertEqual(self.folders(), [self.old])
        self.assertEqual(self.erase().status_code, 200)

    def test_files_still_held_are_swept_later(self):
        with mock.patch.object(erase.shutil, "rmtree"):
            self.assertEqual(self.erase().status_code, 200)
        self.assertEqual((self.ids(), len(self.folders())), ([db.DEFAULT], 1))
        self.restart()
        self.assertEqual(self.folders(), [])

    def test_registry_refusal_puts_the_folder_back(self):
        with registry.session() as connection:
            connection.execute("UPDATE collections SET archived_at='2026' WHERE id=?", (db.DEFAULT,))
        self.assertEqual(self.erase().status_code, 409)  # plus aucune autre ouverte
        self.assertEqual(self.folders(), [self.old])


class RestoreTests(EraseBase):
    def bring_back(self, content):
        found = self.admin.post("/api/coffre/depot", content=content)
        self.assertEqual(found.status_code, 201, found.text)
        return self.admin.post(f"/api/coffre/depot/{found.json()['id']}/restaurer", json={"whole": True})

    def test_old_backup_brings_it_back_without_the_shares(self):
        lea, lea_id = self.account("lea")
        self.admin.put(f"/api/collections/{self.old}/membres/{lea_id}", json={"role": "contributeur"})
        backup = self.admin.post("/api/coffre/archive", json={"whole": True}).content
        self.archive()
        self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(self.bring_back(backup).status_code, 200)
        self.assertEqual(next(c["volumes"] for c in self.connect(auth.issue("damien")).get("/api/collections").json() if c["id"] == self.old), 3)
        self.assertEqual(registry.role_of(lea_id, self.old), None)
        self.admin = self.connect(auth.issue("damien"))
        self.restart()
        self.assertEqual(registry.role_of(lea_id, self.old), None)
        self.assertIn(self.old, self.folders())  # la trace de la suppression n'efface pas la collection revenue
        with mock.patch.object(registry.timeutil, "now_iso", return_value="2999-01-01T00:00:00+00:00"):
            self.admin.put(f"/api/collections/{self.old}/membres/{lea_id}", json={"role": "lecteur"})
        self.restart()
        self.assertEqual(registry.role_of(lea_id, self.old), "lecteur")  # partage refait depuis : gardé
        self.archive()
        self.assertEqual(self.erase().status_code, 200)

    def test_return_point_of_this_collection_goes_with_it(self):
        backup = self.admin.post("/api/coffre/archive", headers=on(self.old), json={}).content
        found = self.admin.post("/api/coffre/depot", headers=on(self.old), content=backup).json()
        self.assertEqual(self.admin.post(f"/api/coffre/depot/{found['id']}/restaurer", headers=on(self.old), json={}).status_code, 200)
        self.assertEqual([p["target"] for p in vault.returns()], [self.old])
        self.archive()
        self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(vault.returns(), [])


class AccountTests(EraseBase):
    def setUp(self):
        super().setUp()
        self.lea, self.lea_id = self.account("lea")
        self.first = self.ids(self.lea)[0]
        self.second = self.new_collection(self.lea, "Secrète")
        self.fill(self.first, "À Léa")
        self.tom, self.tom_id = self.account("tom")
        self.lea.put(f"/api/collections/{self.second}/membres/{self.tom_id}", json={"role": "lecteur"})
        self.admin.put(f"/api/collections/{self.old}/membres/{self.lea_id}", json={"role": "lecteur"})
        with registry.session() as connection:
            connection.execute("INSERT INTO creator_follows(user_id, creator_key, name, sources, created_at) VALUES(?,'a:1','X','{}','2026')", (self.lea_id,))
            connection.execute("INSERT INTO creator_alerts(user_id, work_key, title, creators, created_at) VALUES(?,'w','T','[]','2026')", (self.lea_id,))

    def drop(self, client=None, user=None, name="lea"):
        return (client or self.admin).request("DELETE", f"/api/comptes/{user or self.lea_id}", json={"name": name})

    def disable(self):
        self.assertEqual(self.admin.patch(f"/api/comptes/{self.lea_id}", json={"disabled": True}).status_code, 200)

    def test_only_an_admin_a_disabled_account_and_the_exact_name(self):
        path = f"/api/comptes/{self.lea_id}/suppression"
        self.assertEqual((self.drop().status_code, self.admin.get(path).status_code), (409, 409))  # pas désactivé
        self.disable()
        self.assertEqual((self.drop(self.tom).status_code, self.tom.get(path).status_code), (403, 403))
        self.assertEqual(self.drop(self.connect()).status_code, 401)
        for name in ("Lea", "le", "damien"):
            self.assertEqual(self.drop(name=name).status_code, 409, name)
        self.assertEqual(self.drop(user="0" * 16).status_code, 404)
        self.assertEqual(self.drop(user=registry.OWNER, name="damien").status_code, 409)
        boss, boss_id = self.account("chef", "admin")
        self.assertEqual(self.drop(boss, boss_id, "chef").status_code, 409)  # soi-même
        self.assertTrue(registry.user(self.lea_id))
        self.assertEqual(self.folders(), sorted([self.old, self.first, self.second, self.ids(self.tom)[0], self.ids(boss)[0]]))

    def test_preview_gives_quantities_never_names(self):
        self.disable()
        answer = self.admin.get(f"/api/comptes/{self.lea_id}/suppression")
        loss = answer.json()
        self.assertEqual((loss["name"], loss["collections"], loss["counts"]["volumes"], loss["members"], loss["unreadable"]), ("lea", 2, 3, 1, 0))
        self.assertNotIn("Secrète", answer.text)

    def test_everything_of_the_account_goes_and_nothing_else(self):
        kept = self.ids(self.tom)[0]
        self.disable()
        self.assertEqual(self.drop().status_code, 200)
        self.assertIsNone(registry.user(self.lea_id))
        self.assertEqual(self.folders(), sorted([self.old, kept]))
        self.assertEqual(self.ids(self.tom), [kept])
        self.assertEqual(self.lea.get("/api/collections").status_code, 401)
        self.assertEqual(self.connect().post("/api/login", json={"username": "lea", "password": PASSWORD}).status_code, 401)
        self.assertEqual(self.admin.get(f"/api/collections/{self.old}/membres").json(), [])
        with registry.session() as connection:
            for table in ("creator_follows", "creator_alerts"):
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        self.restart()
        self.assertEqual(self.folders(), sorted([self.old, kept]))

    def test_a_refusal_puts_every_folder_back(self):
        self.disable()
        before, real = self.folders(), erase._set_aside

        def second_is_busy(folder):
            if folder.name == self.second:
                raise erase.Refused("occupé")
            return real(folder)
        with mock.patch.object(erase, "_set_aside", side_effect=second_is_busy):
            self.assertEqual(self.drop().status_code, 409)
        self.assertEqual(self.folders(), before)
        self.assertTrue(registry.user(self.lea_id))
        self.admin.patch(f"/api/comptes/{self.lea_id}", json={"disabled": False})
        with db.use(self.first), db.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM volumes").fetchone()[0], 3)

    def test_stop_before_the_registry_restores_everything(self):
        self.disable()
        before = self.folders()
        db.close(self.first)
        erase._set_aside(erase._folder(self.first))
        self.restart()
        self.assertEqual(self.folders(), before)


class ProfileTests(EraseBase):
    phone = True

    def test_profile_collection_goes_the_same_way(self):
        self.archive()
        self.assertEqual(self.erase(name="x").status_code, 409)
        self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(self.folders(), [])
        self.assertEqual(self.admin.get("/api/data").status_code, 200)

    def test_a_closed_profile_goes_with_its_collections(self):
        tom = self.admin.post("/api/comptes", json={"username": "Tom"}).json()["id"]
        self.admin.post(f"/api/profils/{tom}/ouvrir")
        self.assertEqual(self.admin.request("DELETE", f"/api/comptes/{tom}", json={"name": "Tom"}).status_code, 409)  # ouvert
        self.assertEqual(self.admin.request("DELETE", f"/api/comptes/{registry.OWNER}", json={"name": "Moi"}).status_code, 409)
        self.admin.post(f"/api/profils/{registry.OWNER}/ouvrir")
        self.assertEqual(self.admin.request("DELETE", f"/api/comptes/{tom}", json={"name": "Tim"}).status_code, 409)
        self.assertEqual(self.admin.request("DELETE", f"/api/comptes/{tom}", json={"name": " Tom "}).status_code, 200)
        self.assertEqual([a["id"] for a in self.admin.get("/api/comptes").json()], [registry.OWNER])
        self.assertEqual(self.folders(), [self.old])
        self.assertEqual(self.admin.post("/api/comptes", json={"username": "Tom"}).status_code, 201)  # nom de nouveau libre

    def test_linked_phone_tells_the_server_after_the_fact(self):
        with db.use(self.old), db.session() as connection:
            db.set_meta(connection, link.KEY, json.dumps({"origin": "https://serveur.test", "ca": None, "token": "md_x"}))
        self.archive()
        self.assertEqual(self.admin.get(f"/api/collections/{self.old}/suppression").json()["server"], "https://serveur.test")
        with mock.patch.object(link, "_call", side_effect=link.LinkError("Serveur injoignable.")) as called, \
                mock.patch.object(db, "spawn", lambda target, name, collections, **values: target(**values)):
            self.assertEqual(self.erase().status_code, 200)
        self.assertEqual(called.call_args.args[1:], ("DELETE", "/api/appareils/echange/moi"))


class LinkedPhoneTests(LinkBase):
    def test_phone_of_an_erased_collection_is_told_and_keeps_its_data(self):
        self.stack.enter_context(mock.patch.object(jobs, "_spawn", lambda run, name: None))
        with self.server:
            client = TestClient(main.app, headers=H)
            client.cookies.set(auth.COOKIE, auth.issue("lecteur"))
            shared = client.post("/api/collections", json={"name": "Maison"}).json()["id"]
            with db.use(shared):
                library.create_series(title="Série fictive", publisher="Éditeur fictif", released=3, owned="1-3")
            code = client.post("/api/appareils/code", headers=on(shared), json={}).json()["code"]
        with self.phone:
            link.pair("serveur.test", code)
        self.sync()
        with self.server:
            client.post(f"/api/collections/{shared}/archiver")
        self.sync(ok=False)
        with self.server:
            self.assertEqual(client.request("DELETE", f"/api/collections/{shared}", json={"name": "Maison"}).status_code, 200)
        self.sync(ok=False)
        self.assertIn("supprimée du serveur", link.state["error"])
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM local_possessions WHERE owned=1"), [(3,)])
        with self.phone:
            link.leave()
            self.assertIsNone(link.current())
        self.assertEqual(self.phone.sql("SELECT COUNT(*) FROM volumes"), [(3,)])
        with self.server:  # jeton inventé : aucune indication
            answer = TestClient(main.app, headers=H).post("/api/appareils/echange/comparer", headers={"Authorization": "Bearer md_faux"}, json={})
            self.assertEqual(answer.status_code, 401)


if __name__ == "__main__":
    unittest.main()
