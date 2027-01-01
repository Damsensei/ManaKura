"""Relier un téléphone ou un serveur Docker à un serveur avec un compte : vraies routes, deux bases, sans réseau."""
import json
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import auth, config, db, link, main, moves, registry
from tests.test_link import H, LinkBase, World

PASSWORD = "un-long-mot-de-passe"
SERVER = "serveur.test"


class AccountBase(LinkBase):
    def setUp(self):
        super().setUp()
        link._pending.clear()
        auth._failures.clear()
        auth._accounts.clear()

    def sign_in(self, device, username="lecteur", password=PASSWORD, collection=db.DEFAULT, url=SERVER):
        with device:
            return link.sign_in(url, None, username, password, collection, registry.OWNER)

    def attach(self, device, here=None, receive=(), collection=db.DEFAULT):
        with device:
            return link.attach(collection, here, list(receive), "Appareil d'essai", registry.OWNER)

    def run_sync(self, device, collection=db.DEFAULT):
        with device, db.use(collection):
            self.assertTrue(link.run(), link.state["error"])

    def titles(self, world, collection=db.DEFAULT):
        with world, db.use(collection), db.session() as connection:
            return [r[0] for r in connection.execute("SELECT title FROM series ORDER BY title")]

    def member(self, name="invitee", role="membre"):
        with self.server:
            return registry.create_user(name, auth.hash_password(PASSWORD), role=role)


class PhoneAccountTests(AccountBase):
    def test_phone_collection_is_deposited_then_edited_from_both_sides(self):
        self.add(self.phone, "Du téléphone")
        found = self.sign_in(self.phone)
        self.assertEqual((found["account"], found["can_create"], found["local"]["empty"], found["local"]["linked"]), ("lecteur", True, False, False))
        self.assertEqual(self.attach(self.phone, here="creer"), db.DEFAULT)
        with self.server:
            made = next(c for c in registry.visible(registry.OWNER) if c["id"] != db.DEFAULT)
        self.run_sync(self.phone)
        self.assertEqual(self.titles(self.server, made["id"]), ["Du téléphone"])
        self.assertEqual(self.titles(self.server), [])  # sa collection principale n'est pas touchée
        with self.server, db.use(made["id"]):
            from app import library
            library.create_series(title="Du serveur", publisher="Éditeur fictif", released=2, owned="1")
        self.run_sync(self.phone)
        self.assertEqual(self.titles(self.phone), ["Du serveur", "Du téléphone"])

    def test_merge_keeps_both_and_receive_makes_a_new_collection(self):
        self.add(self.phone, "Ici")
        self.add(self.server, "Là-bas")
        with self.server:
            other = registry.create_collection(registry.OWNER, "Collectors")
        self.sign_in(self.phone)
        self.attach(self.phone, here=db.DEFAULT, receive=[other])
        self.run_sync(self.phone)
        self.assertEqual(self.titles(self.phone), ["Ici", "Là-bas"])
        self.assertEqual(self.titles(self.server), ["Ici", "Là-bas"])
        with self.phone:
            names = {c["name"] for c in registry.visible(registry.OWNER) if not c["archived_at"]}
        self.assertEqual(names, {"Ma collection", "Collectors"})
        # Déjà reliées : reconnues à la connexion suivante, jamais réunies deux fois.
        again = self.sign_in(self.phone)
        self.assertTrue(all(c["here"] for c in again["collections"]))
        with self.assertRaisesRegex(link.LinkError, "déjà synchronisée"):
            self.attach(self.phone, here="creer")

    def test_empty_phone_receives_and_puts_its_empty_collection_away(self):
        self.add(self.server, "Là-bas")
        self.assertTrue(self.sign_in(self.phone)["local"]["empty"])
        first = self.attach(self.phone, receive=[db.DEFAULT])
        self.assertNotEqual(first, db.DEFAULT)
        self.run_sync(self.phone, first)
        self.assertEqual(self.titles(self.phone, first), ["Là-bas"])
        with self.phone:
            self.assertTrue(registry.collection(db.DEFAULT)["archived_at"])

    def test_a_linked_phone_receives_the_others_then_a_moved_series_follows(self):
        """Téléphone relié à une seule collection : il reçoit l'autre, puis un déplacement fait chez lui arrive sur le serveur."""
        self.add(self.server, "Reste")
        moved = self.add(self.server, "Voyageuse")
        with self.server:
            other = registry.create_collection(registry.OWNER, "Collectors")
        self.pair()
        self.sync()
        with self.phone, db.session() as connection:  # association faite avant la 0.25.0 : sans l'identifiant
            old = json.loads(db.get_meta(connection, link.KEY))
            self.assertEqual(old.pop("id"), db.DEFAULT)
            db.set_meta(connection, link.KEY, json.dumps(old))
        found = self.sign_in(self.phone)
        self.assertTrue(found["local"]["linked"])
        self.assertEqual([c["name"] for c in found["collections"] if not c["here"]], ["Collectors"])
        received = self.attach(self.phone, receive=[other])
        self.run_sync(self.phone, received)
        with self.phone:
            series = next(r[0] for r in self.phone.sql("SELECT id FROM series WHERE title='Voyageuse'"))
            seen = moves.move(db.DEFAULT, received, [series])
            self.assertEqual((seen["volumes"], seen["blocked"]), (3, []), moved)
            moves.move(db.DEFAULT, received, [series], seen["check"])
        self.run_sync(self.phone)
        self.run_sync(self.phone, received)
        for world, second in ((self.phone, received), (self.server, other)):
            self.assertEqual((self.titles(world), self.titles(world, second)), (["Reste"], ["Voyageuse"]))

    def test_wrong_password_and_used_ticket_open_nothing(self):
        with self.assertRaisesRegex(link.LinkError, "Identifiants incorrects"):
            self.sign_in(self.phone, password="faux-mot-de-passe")
        with self.assertRaisesRegex(link.LinkError, "Connexion expirée"):
            self.attach(self.phone, here="creer")
        self.sign_in(self.phone)
        ticket = link._pending[registry.OWNER]["ticket"]
        self.attach(self.phone, here="creer")
        with self.server:
            web = TestClient(main.app)
            body = {"ticket": ticket, "name": "x", "collections": [db.DEFAULT]}
            self.assertEqual(web.post("/api/appareils/rattacher", headers=H, json=body).status_code, 403)
            self.assertEqual(web.get("/api/data", headers={"Authorization": f"Bearer {ticket}"}).status_code, 401)

    def test_tries_are_limited_like_the_login_page(self):
        with self.server:
            web = TestClient(main.app)
            codes = [web.post("/api/appareils/connexion", headers=H, json={"username": "lecteur", "password": "faux"}).status_code for _ in range(6)]
            self.assertEqual(codes, [401] * 5 + [429])
            self.assertEqual(web.post("/api/login", headers=H, json={"username": "lecteur", "password": PASSWORD}).status_code, 429)

    def test_password_is_never_stored(self):
        self.add(self.phone, "Ici")
        self.sign_in(self.phone)
        self.attach(self.phone, here="creer")
        self.run_sync(self.phone)
        for world in (self.server, self.phone):
            with world:
                for connection in db._connections.values():
                    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for path in Path(self.directory.name).rglob("*"):
            if path.is_file():
                self.assertNotIn(PASSWORD.encode(), path.read_bytes(), path.name)

    def test_old_server_says_to_update(self):
        with mock.patch.object(link, "_presented", return_value={"app": "ManaKura", "version": "0.22.0", "sync": True}), \
                self.assertRaisesRegex(link.LinkError, "0.22.0"):
            self.sign_in(self.phone)


class MemberTests(AccountBase):
    def test_member_deposits_only_when_the_administrator_allows_it(self):
        self.member()
        self.add(self.phone, "À moi")
        self.assertFalse(self.sign_in(self.phone, "invitee")["can_create"])
        with self.assertRaisesRegex(link.LinkError, "seul l'administrateur"):
            self.attach(self.phone, here="creer")
        with self.server:
            self.assertEqual(self.web.put("/api/serveur/options", headers=H, json={"members_create": True}).json(), {"members_create": True})
        self.assertTrue(self.sign_in(self.phone, "invitee")["can_create"])
        self.attach(self.phone, here="creer")
        self.run_sync(self.phone)
        with self.server:
            user = registry.user_named("invitee")["id"]
            mine = registry.visible(user)
            self.assertEqual([c["role"] for c in mine], ["proprietaire"])
            self.assertNotIn(mine[0]["id"], [c["id"] for c in registry.visible(registry.OWNER)])  # l'administrateur ne la voit pas
            registry.update_user(user, disabled_at="2027-01-01T00:00:00+01:00")
        with self.phone:
            self.assertFalse(link.run())

    def test_member_cannot_ask_for_a_collection_not_theirs_nor_change_options(self):
        user = self.member()
        with self.server:
            web = TestClient(main.app)
            ticket = web.post("/api/appareils/connexion", headers=H, json={"username": "invitee", "password": PASSWORD}).json()["ticket"]
            self.assertEqual(web.post("/api/appareils/rattacher", headers=H, json={"ticket": ticket, "name": "x", "collections": [db.DEFAULT]}).status_code, 404)
            web.cookies.set(auth.COOKIE, auth.issue("invitee", registry.user(user)))
            self.assertEqual(web.put("/api/serveur/options", headers=H, json={"members_create": True}).status_code, 403)
            self.assertEqual(web.post("/api/liaison/connexion", headers=H, json={
                "url": "192.168.1.1", "username": "a", "password": "b", "collection": db.DEFAULT}).status_code, 403)

    def test_viewer_phone_only_looks(self):
        with self.server:
            user = registry.create_user("spectateur", auth.hash_password(PASSWORD), role="viewer")
            registry.link(user, registry.OWNER, "viewer", [db.DEFAULT])
            registry.set_meta("members_create", "1")
        found = self.sign_in(self.phone, "spectateur")
        self.assertEqual((found["can_create"], [c["role"] for c in found["collections"]]), (False, ["lecteur"]))
        first = self.attach(self.phone, receive=[db.DEFAULT])
        with self.phone:
            self.assertEqual(registry.role_of(registry.OWNER, first), "lecteur")


class ServerToServerTests(AccountBase):
    """Serveur Docker relié à un autre serveur."""

    def setUp(self):
        super().setUp()
        self.docker = World(Path(self.directory.name) / "docker", False)
        with self.docker:
            auth.create_account("maison", "un-autre-mot-de-passe")

    def tearDown(self):
        with self.docker:
            db.reset_for_tests()
        super().tearDown()

    def test_both_ways_and_each_keeps_its_connectors(self):
        self.add(self.docker, "De la maison")
        for world, value in ((self.docker, 1), (self.server, 0)):
            with world, db.session() as connection:
                connection.execute("INSERT OR REPLACE INTO connectors(id, enabled) VALUES('anilist', ?)", (value,))
        self.sign_in(self.docker)
        self.attach(self.docker, here=db.DEFAULT)
        self.run_sync(self.docker)
        self.add(self.server, "D'ailleurs")
        self.run_sync(self.docker)
        self.assertEqual(self.titles(self.server), self.titles(self.docker))
        self.assertEqual(self.docker.sql("SELECT enabled FROM connectors WHERE id='anilist'"), [(1,)])
        self.assertEqual(self.server.sql("SELECT enabled FROM connectors WHERE id='anilist'"), [(0,)])
        with self.docker:
            self.assertTrue(link.linked())
            self.assertFalse(link.follows())  # il garde ses propres relevés et alertes

    def test_phone_docker_and_public_server_end_up_the_same(self):
        """Téléphone → Docker → serveur public, puis retour."""
        self.sign_in(self.docker)
        self.attach(self.docker, here=db.DEFAULT)
        with self.docker:
            web = TestClient(main.app)
            web.cookies.set(auth.COOKIE, auth.issue("maison"))
            code = web.post("/api/appareils/code", headers=H, json={}).json()["code"]
        public, self.server = self.server, self.docker
        with self.phone:
            link.pair(SERVER, code)
        self.add(self.phone, "Du téléphone")
        self.run_sync(self.phone)
        self.server = public
        self.run_sync(self.docker)
        self.assertEqual(self.titles(public), ["Du téléphone"])
        self.add(public, "Du site")
        self.run_sync(self.docker)
        self.server = self.docker
        self.run_sync(self.phone)
        self.server = public
        self.assertEqual(self.titles(self.phone), ["Du site", "Du téléphone"])

    def test_refuses_itself(self):
        with self.server:
            presented = TestClient(main.app).get("/api/mobile").json()
        with mock.patch.object(link, "_presented", return_value=presented):
            with self.assertRaisesRegex(link.LinkError, "celle de ce serveur"):
                self.sign_in(self.server)
            with self.docker:
                self.assertEqual(link.probe(SERVER)[0], "https://serveur.test")

    def test_account_reduced_to_viewer_stops_the_exchange(self):
        user = self.member()
        with self.server:
            registry.link(user, registry.OWNER, "membre", [db.DEFAULT])
        self.sign_in(self.docker, "invitee")
        self.attach(self.docker, here=db.DEFAULT)
        self.run_sync(self.docker)
        with self.server:
            registry.set_role(user, "viewer", registry.OWNER)
        with self.docker:
            self.assertFalse(link.run())
            self.assertIn("consulter", link.state["error"])
            self.assertEqual(registry.role_of(registry.OWNER, db.DEFAULT), "proprietaire")

    def test_screen_words_name_the_other_server(self):
        self.sign_in(self.docker)
        self.attach(self.docker, here=db.DEFAULT)
        with self.docker:
            self.assertEqual(link._names()["there"], "serveur.test")
            web = TestClient(main.app, base_url="https://maison.test")
            web.cookies.set(auth.COOKIE, auth.issue("maison"))
            found = web.get("/api/liaison").json()
        self.assertEqual((found["linked"], found["allowed"], found["hub"]["here"]), (True, True, False))
        self.assertNotIn("token", json.dumps(found))


class HubTests(AccountBase):
    def test_hub_recognises_itself_by_its_address(self):
        with self.server:
            web = TestClient(main.app, base_url=config.HUB)
            web.cookies.set(auth.COOKIE, auth.issue("lecteur"))
            self.assertTrue(web.get("/api/liaison").json()["hub"]["here"])

    def test_hub_not_open_or_private_certificate_sends_nothing(self):
        for error in (link.LinkError("injoignable"), link.Untrusted("certificat")):
            with mock.patch.object(link, "_open", side_effect=error) as opened, \
                    self.assertRaisesRegex(link.LinkError, "pas encore ouvert"):
                self.sign_in(self.phone, url=config.HUB)
            self.assertEqual([c.args[1] for c in opened.call_args_list], ["/api/mobile"])
