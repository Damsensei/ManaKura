"""Droits : toutes les routes sont classées, chacun ne voit que ses collections, un lecteur n'écrit rien."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SCHEDULER_ENABLED", "false")

from fastapi.testclient import TestClient  # noqa: E402

from app import access, auth, config, db, library, main, registry  # noqa: E402

H = {"X-Requested-With": "fetch"}
PASSWORD = "un-long-mot-de-passe"
ISBN = "9782505000013"


def routes(items):
    """Toutes les routes, y compris celles que FastAPI garde dans un routeur inclus."""
    for item in items:
        nested = getattr(item, "effective_route_contexts", None)
        if nested:
            for context in nested():
                yield context.path, context.methods
        elif getattr(item, "methods", None):
            yield item.path, item.methods
        else:
            raise AssertionError(f"Route d'un type inconnu : {item!r}")


class AccessBase(unittest.TestCase):
    phone = False

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.config = mock.patch.multiple(config, DATA_DIR=root, DB_PATH=root / "t.db", PHONE=self.phone, SESSION_SECRET="k" * 40,
                                          COOKIE_SECURE=False, ADMIN_HASH="", MANGACOLLEC_USER="", DISCORD_WEBHOOK_URL="")
        self.config.start()
        db.reset_for_tests()
        auth._failures.clear()
        if not self.phone:
            auth.create_account("damien", PASSWORD)
        self.admin = self.connect(auth.issue(auth.PHONE_USER if self.phone else "damien"))

    def tearDown(self):
        db.reset_for_tests()
        self.config.stop()
        self.directory.cleanup()

    def connect(self, cookie=None):
        client = TestClient(main.app, headers=H)
        if cookie:
            client.cookies.set(auth.COOKIE, cookie)
        return client

    def account(self, name, role="membre"):
        """Nouveau compte, connecté par la vraie page de connexion. → (client, identifiant)."""
        made = self.admin.post("/api/comptes", json={"username": name, "password": PASSWORD, "role": role})
        self.assertEqual(made.status_code, 201, made.text)
        client = self.connect()
        self.assertEqual(client.post("/api/login", json={"username": name, "password": PASSWORD}).status_code, 200)
        return client, made.json()["id"]

    def new_collection(self, client, name):
        made = client.post("/api/collections", json={"name": name})
        self.assertEqual(made.status_code, 201, made.text)
        return made.json()["id"]

    def fill(self, collection, title="Série fictive", isbn=ISBN):
        """Une série de trois tomes possédés ; le premier porte `isbn`. → identifiants des tomes."""
        with db.use(collection):
            library.create_series(title=title, publisher="Éditeur fictif", released=3, owned="1-3")
            with db.session() as connection:
                ids = [r[0] for r in connection.execute("SELECT id FROM volumes ORDER BY number")]
                connection.execute("UPDATE volumes SET isbn=? WHERE id=?", (isbn, ids[0]))
        return ids


def on(collection):
    return {"X-MangaTrack-Collection": collection}


class ClassificationTests(AccessBase):
    def test_every_route_is_classified_and_every_entry_exists(self):
        found = {f"{method} {path}" for path, methods in routes(main.app.routes) for method in methods if method != "HEAD"}
        self.assertGreater(len(found), 150)
        self.assertEqual(sorted(found - set(access.ROUTES)), [], "à classer dans app/access.py")
        self.assertEqual(sorted(set(access.ROUTES) - found), [], "retirées : à enlever d'app/access.py")

    def test_unclassified_route_is_refused(self):
        with mock.patch.dict(access.ROUTES, {}, clear=False):
            del access.ROUTES["GET /api/todos"]
            self.assertEqual(self.admin.get("/api/todos").status_code, 403)

    def test_without_session_only_public_routes_answer(self):
        anonymous = self.connect()
        for route, level in access.ROUTES.items():
            method, path = route.split(" ")
            if level != access.PUBLIC:
                with self.subTest(route):
                    self.assertEqual(anonymous.request(method, path.replace("{kind}", "pdf"), json={}).status_code, 401)

    def test_a_reader_cannot_use_any_writing_route(self):
        reader, reader_id = self.account("lea")
        shared = self.new_collection(self.admin, "Partagée")
        self.fill(shared)
        self.admin.put(f"/api/collections/{shared}/membres/{reader_id}", json={"role": "lecteur"})
        with db.use(shared), db.session() as connection:
            before = connection.total_changes
        for route, level in access.ROUTES.items():
            method, path = route.split(" ")
            if isinstance(level, tuple):
                with self.subTest(route):
                    code = reader.request(method, path.replace("{kind}", "pdf"), headers=on(shared), json={}).status_code
                    if level != access.READ:
                        self.assertEqual(code, 403)
                    else:
                        self.assertLess(code, 500)
        with db.use(shared), db.session() as connection:
            self.assertEqual(connection.total_changes, before)


class IsolationTests(AccessBase):
    """Deux comptes, trois collections, le même ISBN partout."""

    def setUp(self):
        super().setUp()
        self.other, self.other_id = self.account("lea")
        self.second = self.new_collection(self.admin, "Collectors")
        self.theirs = self.other.get("/api/collections").json()[0]["id"]
        self.ids = {c: self.fill(c, f"Série {c}") for c in (db.DEFAULT, self.second, self.theirs)}

    def test_each_collection_answers_with_its_own_volume(self):
        for client, collection in ((self.admin, db.DEFAULT), (self.admin, self.second), (self.other, self.theirs)):
            with self.subTest(collection):
                found = client.get(f"/api/isbn/{ISBN}", headers=on(collection)).json()
                self.assertEqual(found["volume"]["id"], self.ids[collection][0])
                data = client.get("/api/data", headers=on(collection)).json()
                self.assertEqual({v["id"] for v in data["volumes"]}, set(self.ids[collection]))
                csv = client.get(f"/api/export/collection.csv?collection={collection}").text
                self.assertIn(f"Série {collection}", csv)
                self.assertEqual(csv.count(ISBN), 1)
                local = client.get("/api/catalog/search?q=Série", headers=on(collection)).json()["local"]
                self.assertEqual({s["title"] for s in local}, {f"Série {collection}"})

    def test_writing_in_one_changes_nothing_in_the_others(self):
        def counts():
            result = {}
            for collection in self.ids:
                with db.use(collection), db.session() as connection:
                    result[collection] = connection.execute("SELECT COUNT(*) FROM copies").fetchone()[0]
            return result
        self.assertEqual(self.admin.post("/api/copies", headers=on(self.second), json={"volume_id": self.ids[self.second][0]}).status_code, 201)
        self.assertEqual(counts(), {db.DEFAULT: 0, self.second: 1, self.theirs: 0})
        self.assertEqual(self.admin.get("/api/stats", headers=on(db.DEFAULT)).status_code, 200)

    def test_forged_header_unknown_and_forbidden_look_the_same(self):
        answers = [self.other.get("/api/data", headers=on(c)) for c in (db.DEFAULT, self.second, "f" * 16, "../../x")]
        self.assertEqual({(a.status_code, a.text) for a in answers}, {(404, '{"detail":"Collection introuvable."}')})
        # L'administrateur du serveur n'entre pas non plus dans la collection d'un autre.
        self.assertEqual(self.admin.get("/api/data", headers=on(self.theirs)).status_code, 404)
        self.assertEqual(self.other.put(f"/api/volumes/{self.ids[db.DEFAULT][0]}/owned", headers=on(db.DEFAULT), json={"owned": False}).status_code, 404)
        for method, path in (("PATCH", ""), ("POST", "/activer"), ("POST", "/archiver"), ("GET", "/membres")):
            self.assertEqual(self.other.request(method, f"/api/collections/{self.second}{path}", json={"name": "x"}).status_code, 404)

    def test_direct_link_to_another_collection_volume(self):
        foreign = self.ids[self.theirs][0]
        self.assertEqual(self.admin.get(f"/api/volumes/{foreign}/shops").status_code, 404)

    def test_header_wins_over_the_active_collection(self):
        """Une autre fenêtre change de collection pendant une opération : l'écriture garde sa destination."""
        self.admin.post(f"/api/collections/{self.second}/activer")
        self.admin.put(f"/api/volumes/{self.ids[db.DEFAULT][0]}/owned", headers=on(db.DEFAULT), json={"owned": False})
        counts = {c["id"]: c["volumes"] for c in self.admin.get("/api/collections").json()}
        self.assertEqual(counts, {db.DEFAULT: 2, self.second: 3})

    def test_public_links_and_tokens_follow_their_collection(self):
        token = self.admin.post("/api/calendar", headers=on(self.second), json={}).json()["token"]
        gift = self.other.post("/api/gift", json={"action": "create"}).json()["token"]
        api = self.other.post("/api/account/api-token", json={}).json()["token"]
        anonymous = self.connect()
        self.assertEqual(anonymous.get(f"/calendar/{token}.ics").status_code, 200)
        self.assertEqual(anonymous.get(f"/gift/{gift}").status_code, 200)
        self.assertEqual(anonymous.get("/gift/inconnu").status_code, 404)
        bearer = {"Authorization": f"Bearer {api}"}
        # L'en-tête de collection ne détourne pas un jeton vers une autre collection.
        data = anonymous.get("/api/data", headers={**bearer, **on(db.DEFAULT)}).json()
        self.assertEqual({v["id"] for v in data["volumes"]}, set(self.ids[self.theirs]))
        self.assertEqual(anonymous.get("/api/collections", headers=bearer).status_code, 403)
        self.admin.patch(f"/api/comptes/{self.other_id}", json={"disabled": True})
        self.assertEqual(anonymous.get("/api/data", headers=bearer).status_code, 401)
        self.assertEqual(anonymous.get(f"/gift/{gift}").status_code, 404)
        self.assertEqual(self.other.get("/api/data").status_code, 401)

    def test_sharing_roles(self):
        path = f"/api/collections/{self.second}/membres"
        self.assertEqual(self.admin.put(f"{path}/inconnu", json={"role": "lecteur"}).status_code, 404)
        self.assertEqual(self.admin.put(f"{path}/LEA", json={"role": "contributeur"}).json()[0]["role"], "contributeur")
        volume = self.ids[self.second][0]
        self.assertEqual(self.other.post("/api/copies", headers=on(self.second), json={"volume_id": volume}).status_code, 201)
        for method, url in (("PUT", "/api/settings"), ("GET", "/api/calendar"), ("GET", "/api/backup/personal.json"), ("POST", "/api/appareils/code")):
            self.assertEqual(self.other.request(method, url, headers=on(self.second), json={}).status_code, 403)
        self.assertEqual(self.other.put(f"{path}/{self.other_id}", json={"role": "contributeur"}).status_code, 403)
        # Préférences : chacun les siennes, sans toucher à celles du propriétaire.
        self.other.put("/api/preferences", headers=on(self.second), json={"vue": "liste"})
        self.assertEqual(self.other.get("/api/preferences", headers=on(self.second)).json(), {"vue": "liste"})
        self.assertEqual(self.admin.get("/api/preferences", headers=on(self.second)).json(), {})
        status = self.other.get("/api/status", headers=on(self.second)).json()
        self.assertEqual((status["me"]["username"], status["collection"]["role"], status["secrets"]), ("lea", "contributeur", {}))
        self.assertEqual(self.other.delete(f"{path}/{self.other_id}").status_code, 200)
        self.assertEqual(self.other.get("/api/data", headers=on(self.second)).status_code, 404)

    def test_archived_is_read_only_until_restored(self):
        path = f"/api/collections/{self.second}"
        self.assertEqual(self.admin.post(f"{path}/archiver").status_code, 200)
        self.assertNotIn(self.second, registry.active_collections())
        self.assertEqual(self.admin.get("/api/data", headers=on(self.second)).status_code, 200)
        refused = self.admin.post("/api/todos", headers=on(self.second), json={"label": "x"})
        self.assertEqual(refused.status_code, 423)
        self.assertEqual(self.admin.post(f"/api/collections/{db.DEFAULT}/archiver").status_code, 409)
        self.admin.post(f"{path}/restaurer")
        self.assertEqual(self.admin.post("/api/todos", headers=on(self.second), json={"label": "x"}).status_code, 201)

    def test_database_refuses_a_write_even_if_a_route_is_misfiled(self):
        self.admin.put(f"/api/collections/{self.second}/membres/lea", json={"role": "lecteur"})
        with mock.patch.dict(access.ROUTES, {"POST /api/todos": access.READ}):
            self.assertEqual(self.other.post("/api/todos", headers=on(self.second), json={"label": "x"}).status_code, 403)
            self.assertEqual(self.admin.post("/api/todos", headers=on(self.second), json={"label": "x"}).status_code, 201)

    def test_deployment_secrets_stay_in_the_default_collection(self):
        with mock.patch.object(config, "DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/x"), mock.patch.object(config, "MANGACOLLEC_USER", "deploiement"):
            first = self.admin.get("/api/status", headers=on(db.DEFAULT)).json()
            other = self.admin.get("/api/status", headers=on(self.second)).json()
        self.assertEqual((first["user"], first["discord"], first["account"]["discord_locked"]), ("deploiement", True, True))
        self.assertEqual((other["user"], other["discord"], other["account"]["discord_locked"]), ("", False, False))


class AccountTests(AccessBase):
    def test_historic_cookie_and_name_are_unchanged(self):
        status = self.admin.get("/api/status").json()
        self.assertEqual(status["account"]["username"], "damien")
        self.assertEqual(status["me"], {"id": registry.OWNER, "username": "damien", "role": "admin", "kind": "historique"})
        self.assertEqual(status["collection"]["id"], db.DEFAULT)

    def test_new_account_starts_with_its_own_empty_collection(self):
        client, _ = self.account("lea")
        self.assertEqual([(c["name"], c["role"], c["volumes"]) for c in client.get("/api/collections").json()], [("Ma collection", "proprietaire", 0)])
        self.assertEqual(client.get("/api/data").json()["volumes"], [])
        self.assertEqual(client.post("/api/local/series/create", json={"title": "Première", "released": 2, "owned": "1"}).status_code, 201)
        self.assertEqual(self.admin.get("/api/data").json()["volumes"], [])

    def test_accounts_are_administered_by_admins_only(self):
        client, user_id = self.account("lea")
        self.assertEqual(client.get("/api/comptes").status_code, 403)
        self.assertEqual(client.post("/api/comptes", json={"username": "x", "password": PASSWORD}).status_code, 403)
        for name in ("LEA", "damien", "Damien", registry.OWNER, auth.PHONE_USER):
            self.assertEqual(self.admin.post("/api/comptes", json={"username": name, "password": PASSWORD}).status_code, 409, name)
        self.assertEqual(self.admin.post("/api/comptes", json={"username": "sans"}).status_code, 422)
        for body in ({"disabled": True}, {"password": PASSWORD}, {"username": "autre"}, {"role": "membre"}):
            self.assertEqual(self.admin.patch(f"/api/comptes/{registry.OWNER}", json=body).status_code, 409)
        self.assertNotIn("hash", self.admin.get("/api/comptes").text)

    def test_logout_closes_only_that_account(self):
        client, _ = self.account("lea")
        stolen = client.cookies.get(auth.COOKIE)
        client.post("/api/logout")
        self.assertEqual(self.connect(stolen).get("/api/data").status_code, 401)
        self.assertEqual(self.admin.get("/api/data").status_code, 200)

    def test_password_change_and_reset(self):
        client, user_id = self.account("lea")
        elsewhere = self.connect(client.cookies.get(auth.COOKIE))
        self.assertEqual(client.post("/api/account/password", json={"current": "faux", "new": "x" * 12}).status_code, 403)
        self.assertEqual(client.post("/api/account/password", json={"current": PASSWORD, "new": "x" * 12}).status_code, 200)
        self.assertEqual(client.get("/api/data").status_code, 200)
        self.assertEqual(elsewhere.get("/api/data").status_code, 401)
        self.admin.patch(f"/api/comptes/{user_id}", json={"password": "y" * 12})
        self.assertEqual(client.get("/api/data").status_code, 401)
        self.assertEqual(client.post("/api/login", json={"username": "lea", "password": "y" * 12}).status_code, 200)

    def test_existing_base_keeps_everything(self):
        """Base d'avant les comptes : mêmes identifiants, même cookie, même jeton, mêmes adresses."""
        token = auth.create_token()
        with db.session() as connection:
            db.set_meta(connection, "calendar_token", "ancienne-adresse")
        db.reset_for_tests()
        for name in ("comptes.db", "comptes.db-wal", "comptes.db-shm"):
            (config.DATA_DIR / name).unlink(missing_ok=True)
        self.assertEqual(self.admin.get("/api/data").status_code, 200)
        anonymous = self.connect()
        self.assertEqual(anonymous.get("/api/data", headers={"Authorization": f"Bearer {token}"}).status_code, 200)
        self.assertEqual(anonymous.get("/calendar/ancienne-adresse.ics").status_code, 200)
        self.assertEqual(anonymous.post("/api/login", json={"username": "damien", "password": PASSWORD}).status_code, 200)


class PhoneProfileTests(AccessBase):
    phone = True

    def test_profiles_have_their_own_collections_without_password(self):
        made = self.admin.post("/api/comptes", json={"username": "Léa et Tom", "color": "#aa3355"})
        self.assertEqual((made.status_code, made.json()["kind"], made.json()["me"]), (201, "local", False))
        self.assertEqual(self.admin.post(f"/api/profils/{made.json()['id']}/ouvrir").json()["username"], "Léa et Tom")
        status = self.admin.get("/api/status").json()
        self.assertEqual(status["me"]["username"], "Léa et Tom")
        self.assertNotEqual(status["collection"]["id"], db.DEFAULT)
        self.assertEqual(self.admin.post(f"/api/profils/{registry.OWNER}/ouvrir").json()["username"], "Moi")
        self.assertEqual(self.admin.get("/api/status").json()["collection"]["id"], db.DEFAULT)
        self.assertEqual(self.admin.patch(f"/api/comptes/{registry.OWNER}", json={"username": "Papa"}).json()["username"], "Papa")

    def test_other_applications_still_get_nothing(self):
        self.assertEqual(self.connect().get("/api/collections").status_code, 403)
        self.assertEqual(self.connect().post(f"/api/profils/{registry.OWNER}/ouvrir").status_code, 403)


if __name__ == "__main__":
    unittest.main()
