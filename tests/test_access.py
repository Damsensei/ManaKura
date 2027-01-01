"""Droits : toutes les routes sont classées, chacun ne voit que ses collections, un lecteur n'écrit rien."""
import json
import os
import re
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SCHEDULER_ENABLED", "false")

from fastapi.testclient import TestClient  # noqa: E402

from app import access, auth, config, connectors, db, library, main, migrations, registry, scheduler  # noqa: E402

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
        """Compte avec sa propre collection (comptes d'avant la 0.20.0, ou administrateur), connecté par la vraie page de
        connexion. → (client, identifiant)."""
        user_id = registry.create_user(name, auth.hash_password(PASSWORD), role=role)
        if role != "admin":
            registry.create_collection(user_id, "Ma collection")
        return self.sign_in(name), user_id

    def linked(self, name, role, *collections):
        """Utilisateur ou Viewer associé à ces collections de l'administrateur. → (client, identifiant)."""
        made = self.admin.post("/api/comptes", json={"username": name, "password": PASSWORD, "role": role, "collections": list(collections)})
        self.assertEqual(made.status_code, 201, made.text)
        return self.sign_in(name), made.json()["id"]

    def sign_in(self, name):
        client = self.connect()
        self.assertEqual(client.post("/api/login", json={"username": name, "password": PASSWORD}).status_code, 200)
        return client

    def new_collection(self, client, name):
        status = client.get("/api/status").json()["me"]
        if status["role"] != "admin":  # compte d'avant la 0.20.0 qui en avait créé plusieurs
            return registry.create_collection(status["id"], name)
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
    return {"X-ManaKura-Collection": collection}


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

    def test_unknown_identifiers_never_crash(self):
        """Un identifiant inconnu (ou d'une autre collection) se refuse proprement : jamais d'erreur 500."""
        self.admin = TestClient(main.app, headers=H, raise_server_exceptions=False)
        self.admin.cookies.set(auth.COOKIE, auth.issue("damien"))
        with mock.patch("socket.getaddrinfo", side_effect=OSError("aucun réseau dans les tests")):
            for route in access.ROUTES:
                method, path = route.split(" ")
                if path in ("/api/logout", "/api/account/password"):
                    continue
                for value in ("inconnu", "999999"):
                    with self.subTest(route, value=value):
                        answer = self.admin.request(method, re.sub(r"\{[^}]+\}", value, path), json={} if method != "GET" else None)
                        self.assertLess(answer.status_code, 500, answer.text)
            end = time.monotonic() + 30  # tâches lancées au passage : finies avant de rendre la base aux tests suivants
            while db.PerCollection.any_running() and time.monotonic() < end:
                time.sleep(.02)
            self.assertFalse(db.PerCollection.any_running())
        series = "/api/series/inconnue/anilist"
        self.assertEqual(self.admin.put(series, json={"anilist_id": 1}).status_code, 404)
        with db.session() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM series_info").fetchone()[0], 0)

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
                    if level != access.VIEW:
                        self.assertEqual(code, 403)
                    else:
                        self.assertLess(code, 500)
        with db.use(shared), db.session() as connection:
            self.assertEqual(connection.total_changes, before)


# Recherche faite chez AniList à la demande : rien n'est en cache, un lecteur reçoit une explication.
ONLINE = {"GET /api/catalog/anilist", "GET /api/discover/{anilist_id}"}


class ReadingTests(AccessBase):
    """Collection remplie, vue en lecture seule : aucune route de lecture n'écrit, ni n'interroge une source au nom du propriétaire.
    Un Viewer, lui, n'atteint que la vitrine (tests/test_vitrine.py)."""

    def setUp(self):
        super().setUp()
        self.reader, reader_id = self.account("lea")
        self.shared = self.new_collection(self.admin, "Partagée")
        with db.use(self.shared):
            library.create_series(title="Série fictive", publisher="Éditeur fictif", authors="Autrice Fictive", released=3, owned="1-3")
            library.create_series(title="Autre série fictive", released=2, owned="1")
            with db.session() as connection:
                self.volumes = [r[0] for r in connection.execute("SELECT id FROM volumes WHERE edition_id=(SELECT MIN(edition_id) FROM volumes) ORDER BY number")]
                self.series, self.untouched = [r[0] for r in connection.execute("SELECT id FROM series ORDER BY title DESC")]
                connection.execute("UPDATE volumes SET isbn=? WHERE id=?", (ISBN, self.volumes[0]))
                # Cache ancien : le propriétaire le rafraîchirait, un lecteur le lit tel quel.
                connection.execute("INSERT INTO series_info(series_id, anilist_id, anilist_json, anilist_at, wiki_json, wiki_at) VALUES(?,?,?,?,?,?)", (
                    self.series, 30011, json.dumps({"anilist_id": 30011, "description_en": "Fictional."}), "2020-01-01T00:00:00+00:00",
                    json.dumps({"extract": "Résumé fictif.", "url": "https://fr.wikipedia.org/wiki/Fictif"}), "2020-01-01T00:00:00+00:00"))
                self.author = connection.execute("SELECT id FROM authors").fetchone()[0]
            for name, connector in connectors.CONNECTORS.items():
                if not connector.get("always_on"):
                    connectors.set_enabled(name, True)
        for url, values in (("/api/lists", {"name": "Liste fictive", "kind": "collection"}), ("/api/todos", {"kind": "volume", "ref_id": self.volumes[1], "label": "Tome fictif"}),
                            ("/api/loans", {"volume_ids": [self.volumes[0]], "borrower": "Camille"}), ("/api/copies", {"volume_id": self.volumes[0]})):
            made = self.admin.post(url, headers=on(self.shared), json=values)
            self.assertLess(made.status_code, 300, made.text)
        self.list_id = self.admin.get("/api/lists", headers=on(self.shared)).json()[0]["id"]
        self.admin.put(f"/api/collections/{self.shared}/membres/{reader_id}", json={"role": "lecteur"})
        self.calls = []
        network = mock.patch.object(socket, "getaddrinfo", side_effect=lambda host, *_a, **_k: self.calls.append(host) or self.fail(f"requête vers {host}"))
        network.start()
        self.addCleanup(network.stop)

    def sweep(self, client, series):
        """Appelle chaque route de lecture avec de vrais identifiants. → {route: code}."""
        values = {"list_id": self.list_id, "volume_id": self.volumes[0], "isbn": ISBN, "anilist_id": "30011", "series_id": series,
                  "key": f"local:{self.author}", "kind": "pdf", "name": "absente.jpg"}
        query = {"q": "fictive", "ids": ",".join(self.volumes), "refresh": 1, "volume_id": self.volumes[0]}
        body = {"POST /api/shops/basket": {"volume_ids": self.volumes}, "POST /api/plan": {"budget": 50},
                "POST /api/export": {"title": "Export", "columns": [{"key": "a", "label": "A"}], "rows": [[1]]}}
        codes = {}
        for route, level in access.ROUTES.items():
            if level in (access.READ, access.VIEW):
                method, path = route.split(" ")
                answer = client.request(method, path.format(**values), params=query, headers=on(self.shared), json=body.get(route, {}) if method != "GET" else None)
                codes[route] = (answer.status_code, answer.text[:200] if answer.status_code >= 400 else "")
        return codes

    def check(self, client, expected=()):
        expected = {"GET /api/covers/{name}": 404, **dict(expected)}  # aucune couverture personnelle ici
        for series in (self.series, self.untouched):  # avec et sans informations en cache
            for route, (code, text) in self.sweep(client, series).items():
                with self.subTest(route):
                    if route in ONLINE:
                        self.assertIn("lecture seule", text)
                    else:
                        self.assertIn(code, (expected.get(route, 200),), text)
        self.assertEqual(self.calls, [])
        info = client.get(f"/api/series/{self.series}/info", params={"refresh": True}, headers=on(self.shared))
        self.assertEqual(info.status_code, 200, info.text)
        self.assertEqual((info.json()["synopsis"]["text"], info.json()["errors"]), ("Résumé fictif.", []))

    def test_the_owner_of_an_archived_collection_reads_everything(self):
        self.assertEqual(self.admin.post(f"/api/collections/{self.shared}/archiver").status_code, 200)
        # Ses préférences sont rangées dans la collection, donc figées avec elle ; ses créateurs ne sont plus cherchés ici.
        creator = "/api/createurs/fiche/{key}"
        self.check(self.admin, {"PUT /api/preferences": 423, f"GET {creator}": 404, f"PUT {creator}/suivi": 404, f"DELETE {creator}/suivi": 404})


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
        for method, url in (("POST", "/api/vitrine/lien"), ("GET", "/api/calendar"), ("GET", "/api/backup/personal.json"), ("POST", "/api/appareils/code")):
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

    def test_page_opened_for_another_account_is_refused(self):
        """Onglet ou file hors ligne d'un compte, cookie d'un autre : rien n'est lu ni écrit sous le mauvais nom."""
        client, user_id = self.account("lea")
        for method, path in (("GET", "/api/data"), ("POST", "/api/todos"), ("POST", "/api/collections"), ("GET", "/api/comptes")):
            answer = client.request(method, path, headers={"X-ManaKura-Account": registry.OWNER}, json={"name": "x", "label": "x"})
            self.assertEqual((answer.status_code, answer.json()["detail"]), (412, access.OTHER_ACCOUNT), path)
        self.assertEqual(client.get("/api/data", headers={"X-ManaKura-Account": user_id}).status_code, 200)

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

    def opened(self, client):
        """Un accès de chaque sorte dans la collection de ce compte. → fonction qui rend leurs codes HTTP."""
        api = client.post("/api/account/api-token", json={}).json()["token"]
        calendar, gift = (client.post(path, json={}).json()["token"] for path in ("/api/calendar", "/api/gift"))
        showcase = client.post("/api/vitrine/lien", json={"action": "create"}).json()["token"]
        code = client.post("/api/appareils/code", json={}).json()["code"]
        phone = self.connect().post("/api/appareils/associer", json={"code": code, "name": "Tél"}).json()["token"]
        anonymous = self.connect()
        body = {"schema_version": migrations.LATEST, "version": "x", "digests": {}}
        return lambda: [anonymous.get("/api/data", headers={"Authorization": f"Bearer {api}"}).status_code,
                        anonymous.get(f"/calendar/{calendar}.ics").status_code, anonymous.get(f"/gift/{gift}").status_code, anonymous.get(f"/vitrine/{showcase}").status_code,
                        anonymous.post("/api/appareils/echange/comparer", headers={"Authorization": f"Bearer {phone}"}, json=body).status_code]

    def test_password_change_can_also_revoke_other_accesses(self):
        client, user_id = self.account("lea")
        other, codes = self.opened(self.admin), self.opened(client)
        self.assertEqual(codes(), [200] * 5)
        changed = client.post("/api/account/password", json={"current": PASSWORD, "new": "x" * 12})
        self.assertNotIn("revoked", changed.json())
        self.assertEqual(codes(), [200] * 5)  # case non cochée : ils restent ouverts, l'écran le dit
        pending = client.post("/api/appareils/code", json={}).json()["code"]
        everything = {"api_token": 1, "calendar": 1, "gift": 1, "showcase": 1, "devices": 1, "unreadable": 0}
        changed = client.post("/api/account/password", json={"current": "x" * 12, "new": "y" * 12, "revoke_accesses": True})
        self.assertEqual(changed.json()["revoked"], everything)
        self.assertEqual(codes(), [401, 404, 404, 404, 401])
        self.assertEqual(self.connect().post("/api/appareils/associer", json={"code": pending, "name": "T"}).status_code, 403)
        codes = self.opened(client)
        reset = self.admin.patch(f"/api/comptes/{user_id}", json={"password": "z" * 12, "revoke_accesses": True})
        self.assertEqual(reset.json()["revoked"], everything)
        self.assertEqual(codes(), [401, 404, 404, 404, 401])
        self.assertEqual(other(), [200] * 5)  # ceux des autres comptes ne bougent pas
        # Compte historique, avec une collection illisible : elle est signalée, pas passée sous silence.
        second = self.new_collection(self.admin, "Deux")
        self.damage(second)
        changed = self.admin.post("/api/account/password", json={"current": PASSWORD, "new": "x" * 12, "revoke_accesses": True})
        self.assertEqual(changed.json()["revoked"], {**everything, "unreadable": 1})
        self.assertEqual(other(), [401, 404, 404, 404, 503])  # téléphone : 503 et non 401 tant qu'une base est illisible

    def damage(self, collection, content=b"abime" * 2000):
        db.close(collection)
        path = db.path(collection)
        for suffix in ("-wal", "-shm"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        path.unlink() if content is None else path.write_bytes(content)
        return path

    def test_a_damaged_collection_does_not_cut_the_others(self):
        second = self.new_collection(self.admin, "Deux")
        client, _ = self.account("lea")
        codes = self.opened(client)
        for content in (b"abime" * 2000, b"", None):  # abîmée, vidée, disparue
            with self.subTest(content=content and content[:5]):
                registry.damaged.clear()
                with self.assertLogs("manakura.registry", "ERROR") as logs:
                    path = self.damage(second, content)
                    self.assertEqual(codes(), [200] * 5)
                    self.assertEqual(self.connect().get("/calendar/inconnu.ics").status_code, 404)
                self.assertEqual(len(logs.output), 1)  # une ligne par panne
                listed = {c["id"]: (c["unavailable"], c["volumes"]) for c in self.admin.get("/api/collections").json()}
                self.assertEqual(listed, {db.DEFAULT: (False, 0), second: (True, None)})
                self.assertEqual(self.admin.get("/api/data", headers=on(db.DEFAULT)).status_code, 200)
                answer = self.admin.get("/api/data", headers=on(second))
                self.assertEqual((answer.status_code, answer.json()["detail"]), (503, access.UNAVAILABLE))
                self.assertNotIn(second, registry.active_collections())
                self.assertEqual(path.read_bytes() if path.exists() else None, content)  # ni réparée, ni recréée vide

    def test_only_database_errors_are_skipped(self):
        def broken(_connection):
            raise KeyError("erreur de programme")
        with self.assertRaises(KeyError):
            registry.find(broken)

    def test_background_tasks_skip_disabled_owners_until_reactivated(self):
        client, user_id = self.account("lea")
        mine = client.get("/api/collections").json()[0]["id"]

        def visited():
            seen = []
            with mock.patch.object(scheduler, "_tick", lambda: seen.append(db.COLLECTION.get())), \
                 mock.patch.object(scheduler.creators, "tick"), mock.patch.object(scheduler, "_nightly_backup"):
                scheduler.tick()
            return seen
        self.assertEqual(visited(), [db.DEFAULT, mine])
        self.admin.patch(f"/api/comptes/{user_id}", json={"disabled": True})
        self.assertEqual(visited(), [db.DEFAULT])
        self.admin.patch(f"/api/comptes/{user_id}", json={"disabled": False})
        self.assertEqual(visited(), [db.DEFAULT, mine])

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


class SharedProcessTests(AccessBase):
    """Un seul processus pour toutes les collections : codes, tâches et états en mémoire restent séparés."""

    def setUp(self):
        super().setUp()
        self.second = self.new_collection(self.admin, "Collectors")
        self.ids = {c: self.fill(c, f"Série {c}") for c in (db.DEFAULT, self.second)}

    def test_statistics_search_and_export(self):
        self.admin.put(f"/api/volumes/{self.ids[self.second][0]}/owned", headers=on(self.second), json={"owned": False})
        for collection, owned in ((db.DEFAULT, 3), (self.second, 2)):
            with self.subTest(collection):
                other = self.second if collection == db.DEFAULT else db.DEFAULT
                self.assertEqual(len([v for v in self.admin.get("/api/data", headers=on(collection)).json()["volumes"] if v["state"] == "possede"]), owned)
                self.assertEqual(self.admin.get("/api/data", headers=on(collection)).json()["stats"]["totals"]["volumes"], owned)
                for path in ("/api/stats", "/api/export/collection.csv", "/api/backup/personal.json"):
                    answer = self.admin.get(path, headers=on(collection))
                    self.assertEqual(answer.status_code, 200, path)
                    self.assertNotIn(f"Série {other}", answer.text, path)
                self.assertIn(f"Série {collection}", self.admin.get("/api/export/collection.csv", headers=on(collection)).text)

    def test_pairing_code_opens_the_collection_that_asked(self):
        from app import devices
        devices._codes.clear()
        codes = {c: self.admin.post("/api/appareils/code", headers=on(c), json={}).json()["code"] for c in (db.DEFAULT, self.second)}
        paired = self.connect().post("/api/appareils/associer", json={"code": codes[self.second], "name": "Téléphone"})
        self.assertEqual((paired.status_code, paired.json()["collection"]), (201, "Collectors"))
        self.assertEqual(len(self.admin.get("/api/appareils", headers=on(self.second)).json()), 1)
        self.assertEqual(self.admin.get("/api/appareils", headers=on(db.DEFAULT)).json(), [])
        phone = self.connect()
        phone.headers["Authorization"] = f"Bearer {paired.json()['token']}"
        found = phone.post("/api/appareils/echange/lire", headers=on(db.DEFAULT), json={"keys": {"series": []}})
        self.assertEqual(found.status_code, 200)
        volumes = phone.post("/api/appareils/echange/lire", headers=on(db.DEFAULT), json={"keys": {"volumes": self.ids[db.DEFAULT] + self.ids[self.second]}}).json()
        self.assertEqual(set(volumes["volumes"]), set(self.ids[self.second]))  # l'en-tête n'ouvre rien d'autre

    def test_scheduler_visits_every_open_collection(self):
        from app import scheduler
        archived = self.new_collection(self.admin, "Ancienne")
        self.admin.post(f"/api/collections/{archived}/archiver")
        seen = []

        def tick():
            seen.append(db.COLLECTION.get())
            if len(seen) == 1:
                raise RuntimeError("panne")  # une collection en erreur n'arrête pas les suivantes
        with mock.patch.object(scheduler, "_tick", tick), mock.patch.object(scheduler, "_nightly_backup"), self.assertLogs("manakura.scheduler", "ERROR"):
            scheduler.tick()
        self.assertEqual(set(seen), {db.DEFAULT, self.second})

    def test_progress_of_one_collection_is_not_shown_in_another(self):
        from app import sync
        with db.use(self.second):
            sync.state["running"] = True
        try:
            self.assertTrue(self.admin.get("/api/status", headers=on(self.second)).json()["sync"]["running"])
            self.assertFalse(self.admin.get("/api/status", headers=on(db.DEFAULT)).json()["sync"]["running"])
        finally:
            with db.use(self.second):
                sync.state["running"] = False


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
