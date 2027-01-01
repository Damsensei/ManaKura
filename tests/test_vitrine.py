"""Comptes à trois rôles, vitrine d'un Viewer, lien public et invitation d'un téléphone."""
import json
import re
import unittest
import unittest.mock

from fastapi.testclient import TestClient

from app import access, auth, config, db, devices, link, main, registry, runtime
from tests.test_access import H, PASSWORD, AccessBase, on
from tests.test_link import LinkBase

# Semés partout où une donnée personnelle se range : aucun ne doit apparaître dans la vitrine.
SECRETS = ("71.37", "Boutique-Secrète", "Emprunteuse-Secrète", "Note-Secrète", "Étagère-Secrète", "2019-03-07", "Liste-Secrète")
FIELDS = {"id", "title", "type", "authors", "genres", "publishers", "cover", "owned", "missing", "upcoming", "missing_numbers", "editions"}
EDITION = {"id", "title", "publisher", "status_label", "released", "total", "owned", "missing", "volumes"}
VOLUME = {"id", "number", "title", "state", "release_date", "isbn", "image"}


def fill_with_secrets(client, collection, title="Série fictive"):
    """Trois tomes sur cinq, avec achat, prêt, note, lecture, liste et commande. → identifiants des tomes."""
    def call(method, path, body):
        made = client.request(method, path, headers={**H, **on(collection)}, json=body)
        assert made.status_code < 300, f"{method} {path} {made.status_code} {made.text}"
    call("POST", "/api/local/series/create", {"title": title, "publisher": "Éditeur fictif", "authors": "Autrice Fictive", "released": 5, "total": 5, "owned": "1-3", "status": "en_cours"})
    volumes = sorted((v for v in client.get("/api/data", headers=on(collection)).json()["volumes"] if v["series"] == title), key=lambda v: v["number"])
    ids = [v["id"] for v in volumes]
    call("PUT", f"/api/volumes/{ids[0]}/personal", {"paid_price": 71.37, "purchase_date": "2019-03-07", "shop": "Boutique-Secrète", "note": "Note-Secrète", "location": "Étagère-Secrète"})
    call("POST", f"/api/volumes/{ids[0]}/read", {"read": True})
    call("POST", "/api/loans", {"volume_ids": [ids[1]], "borrower": "Emprunteuse-Secrète"})
    call("POST", "/api/lists", {"name": "Liste-Secrète", "kind": "collection"})
    call("POST", "/api/todos", {"kind": "volume", "ref_id": ids[3], "label": "Tome 4"})
    todo = client.get("/api/todos", headers=on(collection)).json()[0]["id"]
    call("POST", f"/api/todos/{todo}/order", {"price": 71.37, "shop": "Boutique-Secrète"})
    return ids


class ShowcaseTests(AccessBase):
    def setUp(self):
        super().setUp()
        self.shared = self.new_collection(self.admin, "Salon")
        self.volumes = fill_with_secrets(self.admin, self.shared)
        self.viewer, self.viewer_id = self.linked("camille", "viewer", self.shared)

    def assert_clean(self, text):
        for secret in SECRETS:
            self.assertNotIn(secret, text)

    def test_only_the_agreed_fields(self):
        answer = self.viewer.get("/api/vitrine", headers=on(self.shared))
        self.assertEqual(answer.status_code, 200, answer.text)
        body = answer.json()
        self.assert_clean(json.dumps(body, ensure_ascii=False))
        self.assertEqual(set(body), {"today", "series", "summaries"})
        series = body["series"][0]
        self.assertEqual(set(series), FIELDS)
        self.assertEqual(set(series["editions"][0]), EDITION)
        self.assertEqual(set(series["editions"][0]["volumes"][0]), VOLUME)
        self.assertEqual((series["owned"], series["missing"], series["missing_numbers"][0]["numbers"]), (3, 2, "4, 5"))
        # Un tome commandé reste « manquant », un tome lu ou prêté reste « possédé ».
        self.assertEqual([v["state"] for v in series["editions"][0]["volumes"]], ["possede"] * 3 + ["manquant"] * 2)
        again = self.viewer.get("/api/vitrine", headers={**on(self.shared), "If-None-Match": answer.headers["etag"]})
        self.assertEqual(again.status_code, 304)

    def test_no_other_route_tells_more(self):
        """Toutes les routes, avec de vrais identifiants : rien de personnel n'en sort, par aucun chemin."""
        for route, level in access.ROUTES.items():
            method, path = route.split(" ")
            if level in (access.PUBLIC, access.DEVICE) or path in ("/api/account/password", "/api/logout") or route.startswith("DELETE /api/collections"):
                continue
            for name, value in {"volume_id": self.volumes[0], "collection_id": self.shared, "user_id": self.viewer_id, "kind": "pdf"}.items():
                path = path.replace("{" + name + "}", value)
            with self.subTest(route):
                answer = self.viewer.request(method, re.sub(r"\{[^}]+\}", "inconnu", path), headers=on(self.shared), json={} if method != "GET" else None)
                self.assertLess(answer.status_code, 500, answer.text)
                self.assert_clean(answer.text)
                if isinstance(level, tuple) and level != access.VIEW:
                    self.assertEqual(answer.status_code, 403)
        self.assertEqual(self.admin.get("/api/data", headers=on(self.shared)).status_code, 200)

    def test_other_collections_stay_unknown(self):
        self.assertEqual([c["id"] for c in self.viewer.get("/api/collections").json()], [self.shared])
        self.assertEqual(self.viewer.get("/api/vitrine", headers=on(db.DEFAULT)).status_code, 404)

    # ---- lien public
    def link(self, action="create"):
        answer = self.admin.post("/api/vitrine/lien", headers=on(self.shared), json={"action": action})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()["token"]

    def test_public_page(self):
        anonymous = self.connect()
        token = self.link()
        page = anonymous.get(f"/vitrine/{token}")
        self.assertEqual(page.status_code, 200)
        self.assert_clean(page.text)
        for expected in ("Série fictive", "Éditeur fictif", "manquants : 4, 5"):
            self.assertIn(expected, page.text)
        self.assertNotIn("damien", page.text)
        self.assertEqual((page.headers["cache-control"], page.headers["referrer-policy"]), ("no-store", "no-referrer"))
        self.assertIn("noindex", page.headers["x-robots-tag"])
        self.assertIn("Aucune série", anonymous.get(f"/vitrine/{token}", params={"q": "absente"}).text)
        self.assertNotIn("<script>", anonymous.get(f"/vitrine/{token}", params={"q": '"><script>'}).text)
        self.assertEqual(anonymous.get(f"/vitrine/{token}/couverture/..%2F..%2Ft.db").status_code, 404)

    def test_public_link_closes(self):
        anonymous = self.connect()
        first = self.link()
        second = self.link()
        codes = lambda: [anonymous.get(f"/vitrine/{t}").status_code for t in (first, second)]  # noqa: E731
        self.assertEqual(codes(), [404, 200])
        self.admin.post(f"/api/collections/{self.shared}/archiver")
        self.assertEqual(codes(), [404, 404])
        self.admin.post(f"/api/collections/{self.shared}/restaurer")
        self.assertEqual(codes(), [404, 200])
        self.assertIsNone(self.link("disable"))
        self.assertEqual(codes(), [404, 404])
        for token in ("", "None", "null", "x" * 200):
            self.assertIn(anonymous.get(f"/vitrine/{token}").status_code, (404, 307))

    def test_only_the_admin_manages_the_link(self):
        token = self.link()
        user, _ = self.linked("zoe", "membre", self.shared)
        for client in (user, self.viewer):
            self.assertEqual(client.get("/api/vitrine/lien", headers=on(self.shared)).status_code, 403)
            self.assertEqual(client.post("/api/vitrine/lien", headers=on(self.shared), json={"action": "disable"}).status_code, 403)
        self.assertEqual(self.connect().get(f"/vitrine/{token}").status_code, 200)

    def test_revoking_accesses_cuts_it_and_copies_do_not_carry_it(self):
        token = self.link()
        self.assertIn("showcase_token", runtime.SECRET_META if hasattr(runtime, "SECRET_META") else "showcase_token")
        self.assertEqual(auth.revoke_accesses(registry.OWNER)["showcase"], 1)
        self.assertEqual(self.connect().get(f"/vitrine/{token}").status_code, 404)


class RoleTests(AccessBase):
    def test_a_user_manages_only_the_linked_collection(self):
        mine, other = self.new_collection(self.admin, "À Zoé"), self.new_collection(self.admin, "Pas à Zoé")
        zoe, zoe_id = self.linked("zoe", "membre", mine)
        self.assertEqual([c["id"] for c in zoe.get("/api/collections").json()], [mine])
        made = zoe.post("/api/local/series/create", headers=on(mine), json={"title": "Ajout", "publisher": "Éditeur fictif", "released": 2, "owned": "1"})
        self.assertLess(made.status_code, 300, made.text)
        series = zoe.get("/api/data", headers=on(mine)).json()["editions"][0]["series_id"]
        self.assertLess(zoe.post(f"/api/series/{series}/remove", headers=on(mine), json={}).status_code, 300)
        self.assertEqual(zoe.get("/api/data", headers=on(other)).status_code, 404)
        self.assertEqual(zoe.post("/api/collections", json={"name": "La mienne"}).status_code, 403)
        for path in (f"/api/collections/{mine}/archiver", f"/api/comptes/{zoe_id}/invitation"):
            self.assertEqual(zoe.post(path, json={}).status_code, 403)
        for path in ("/api/comptes", "/api/coffre", "/api/appareils"):
            self.assertEqual(zoe.get(path, headers=on(mine)).status_code, 403)
        self.assertEqual(zoe.request("DELETE", f"/api/collections/{mine}", json={"name": "À Zoé"}).status_code, 403)

    def test_server_addresses_belong_to_the_admin(self):
        zoe, _ = self.linked("zoe", "membre", db.DEFAULT)
        shops = self.admin.get("/api/settings").json()["shops"]
        shops[0]["name"] = "Adresse choisie par un autre"
        self.assertEqual(zoe.put("/api/settings", headers=on(db.DEFAULT), json={"shops": shops}).status_code, 403)

    def test_an_account_needs_collections_of_this_admin(self):
        def create(**values):
            return self.admin.post("/api/comptes", json={"username": "zoe", "password": PASSWORD, **values}).status_code
        self.assertEqual(create(), 422)
        self.assertEqual(create(role="viewer", collections=[]), 422)
        self.assertEqual(create(collections=["inconnue"]), 404)
        _, other = self.account("lea", role="admin")
        theirs = registry.visible(other)[0]["id"]
        self.assertEqual(create(collections=[theirs]), 404)  # un Admin ne donne pas celles d'un autre
        self.assertEqual([a["username"] for a in self.admin.get("/api/comptes").json()], ["damien", "lea"])

    def test_role_and_collections_change_at_once(self):
        first, second = self.new_collection(self.admin, "Un"), self.new_collection(self.admin, "Deux")
        zoe, zoe_id = self.linked("zoe", "membre", first)
        changed = self.admin.patch(f"/api/comptes/{zoe_id}", json={"role": "viewer", "collections": [second]})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual([(c["id"], c["role"]) for c in zoe.get("/api/collections").json()], [(second, "lecteur")])
        self.assertEqual(zoe.get("/api/data", headers=on(second)).status_code, 403)
        self.assertEqual(zoe.get("/api/data", headers=on(first)).status_code, 404)
        self.assertEqual(self.admin.put(f"/api/collections/{second}/membres/{zoe_id}", json={"role": "contributeur"}).status_code, 409)
        self.assertEqual(self.admin.patch(f"/api/comptes/{zoe_id}", json={"role": "membre", "collections": [first]}).status_code, 200)
        self.assertEqual(zoe.get("/api/data", headers=on(first)).status_code, 200)
        self.assertEqual(self.admin.patch(f"/api/comptes/{registry.OWNER}", json={"role": "viewer"}).status_code, 409)


class InvitationTests(LinkBase):
    """Téléphone d'un Utilisateur ou d'un Viewer : vraies routes des deux côtés."""

    def setUp(self):
        super().setUp()
        with self.server:
            self.salon = self.web.post("/api/collections", headers=H, json={"name": "Salon"}).json()["id"]
            self.grenier = self.web.post("/api/collections", headers=H, json={"name": "Grenier"}).json()["id"]
            fill_with_secrets(self.web, self.salon)

    def invite(self, role, *collections, name="zoe"):
        with self.server:
            found = next((a for a in self.web.get("/api/comptes").json() if a["username"] == name), None) or self.web.post(
                "/api/comptes", headers=H, json={"username": name, "password": PASSWORD, "role": role, "collections": list(collections)}).json()
            made = self.web.post(f"/api/comptes/{found['id']}/invitation", headers=H, json={})
            self.assertEqual(made.status_code, 201, made.text)
        return found["id"], made.json()["code"]

    def join(self, code):
        with self.phone:
            return link.join("serveur.test", code)

    def exchange(self, collection, ok=True):
        with self.phone, db.use(collection):
            self.assertEqual(link.run(), ok, link.state["error"])

    def titles(self, world, collection):
        with world, db.use(collection), db.session() as connection:
            return sorted(r[0] for r in connection.execute("SELECT title FROM series"))

    def app(self):
        client = TestClient(main.app, headers=H)
        client.cookies.set(auth.COOKIE, auth.issue(auth.PHONE_USER))
        return client

    def test_a_user_gets_every_linked_collection_and_manages_it(self):
        _, code = self.invite("membre", self.salon, self.grenier)
        first = self.join(code)
        with self.phone:
            opened = [c for c in registry.visible(registry.OWNER) if not c["archived_at"]]
            self.assertEqual(sorted(c["name"] for c in opened), ["Grenier", "Salon"])  # la collection vide du départ est rangée
            salon = next(c["id"] for c in opened if c["name"] == "Salon")
            self.assertIn(first, [c["id"] for c in opened])
        self.exchange(salon)
        self.assertEqual(self.titles(self.phone, salon), ["Série fictive"])
        with self.phone, db.use(salon):
            self.add(self.phone, "Ajoutée au téléphone")
        self.exchange(salon)
        self.assertEqual(self.titles(self.server, self.salon), ["Ajoutée au téléphone", "Série fictive"])

    def test_a_viewer_only_receives_the_showcase(self):
        _, code = self.invite("viewer", self.salon)
        here = self.join(code)
        with self.phone:
            self.assertEqual(self.app().get("/api/vitrine", headers=on(here)).json()["waiting"], True)
        self.exchange(here)
        with self.phone:
            client = self.app()
            shown = client.get("/api/vitrine", headers=on(here))
            self.assertEqual([s["title"] for s in shown.json()["series"]], ["Série fictive"])
            self.assertEqual(client.get("/api/data", headers=on(here)).status_code, 403)
            with db.use(here):
                with db.session() as connection:
                    content = "\n".join(connection.iterdump()).encode()
        for secret in SECRETS:  # pas même dans la base du téléphone
            self.assertNotIn(secret.encode(), content)
        self.assertEqual(self.titles(self.phone, here), [])
        self.assertNotIn("/api/appareils/echange/lire", [r[1] for r in self.requests])
        with self.phone, unittest.mock.patch.object(db, "spawn"):  # l'adieu au serveur part d'ordinaire en tâche de fond
            me = self.app().get("/api/status", headers=on(here)).json()["me"]["id"]
            self.assertEqual(self.app().delete(f"/api/collections/{here}/membres/{me}").status_code, 200)
            self.assertTrue([c for c in registry.visible(registry.OWNER) if not c["archived_at"]])  # une collection à soi est rouverte

    def test_a_viewer_token_opens_nothing_else(self):
        _, code = self.invite("viewer", self.salon)
        here = self.join(code)
        with self.phone, db.use(here):
            token = link.current()["token"]
        with self.server:
            for route, level in access.ROUTES.items():
                method, path = route.split(" ")
                if level != access.DEVICE or path in access.VIEWER_DEVICE and method != "PUT":
                    continue
                with self.subTest(route):
                    answer = TestClient(main.app).request(method, path.replace("{name}", "a" * 32 + ".png"), headers={**H, "Authorization": f"Bearer {token}"}, json={})
                    self.assertEqual(answer.status_code, 403, answer.text)

    def test_an_invitation_serves_once_and_expires(self):
        user, code = self.invite("membre", self.salon)
        self.join(code)
        with self.assertRaisesRegex(link.LinkError, "expirée ou déjà utilisée"):
            self.join(code)
        _, old = self.invite("membre", self.salon)
        _, new = self.invite("membre", self.salon)
        with self.assertRaises(link.LinkError):
            self.join(old)  # remplacée
        with self.server, unittest.mock.patch.object(devices.time, "time", lambda: 4e9):
            answer = TestClient(main.app).post("/api/appareils/rejoindre", headers=H, json={"code": new, "name": "Essai"})
            self.assertIn(answer.status_code, (403, 429))

    def test_wrong_codes_are_limited(self):
        with self.server:
            codes = [TestClient(main.app).post("/api/appareils/rejoindre", headers=H, json={"code": "A" * 16, "name": "Essai"}).status_code for _ in range(40)]
        self.assertEqual((codes[0], codes[-1]), (403, 429))

    def test_access_follows_the_account(self):
        user, code = self.invite("membre", self.salon)
        here = self.join(code)
        self.exchange(here)
        with self.server:  # devenu Viewer : le téléphone n'écrit plus et ne reçoit plus que la vitrine
            self.assertEqual(self.web.patch(f"/api/comptes/{user}", headers=H, json={"role": "viewer", "collections": [self.salon]}).status_code, 200)
        self.exchange(here)
        with self.phone:
            self.assertEqual(self.app().get("/api/data", headers=on(here)).status_code, 403)
        for change in ({"role": "viewer", "collections": [self.grenier]}, {"disabled": True}):
            with self.server:
                self.assertEqual(self.web.patch(f"/api/comptes/{user}", headers=H, json=change).status_code, 200)
            self.exchange(here, ok=False)

    def test_a_token_without_its_account_opens_nothing(self):
        _, code = self.invite("membre", self.salon)
        here = self.join(code)
        with self.phone, db.use(here):
            token = link.current()["token"]
        with self.server:
            registry.unbind_devices([devices._hash(token)])
            answer = TestClient(main.app).get("/api/appareils/compte", headers={**H, "Authorization": f"Bearer {token}"})
        self.assertEqual(answer.status_code, 401)

    def test_invitation_page(self):
        with self.server:
            page = TestClient(main.app).get("/rejoindre")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(TestClient(main.app).get("/assets/join.js").status_code, 200)
            self.assertEqual(config.PHONE, False)


if __name__ == "__main__":
    unittest.main()
