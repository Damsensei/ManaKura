"""Lot 7 de l'audit 2026-12 : module réseau commun, tâches de fond, lecture déduite de `reads`,
identité des relevés sur téléphone, ancienne interface retirée."""
import http.server
import json
import socket
import ssl
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from app import catalog, config, db, jobs, net, pricing, reading, shops
from tests.test_features import Base


class _Server:
    """Serveur local : /ici redirige vers lui-même, /ailleurs vers un autre hôte (nom différent)."""

    def __enter__(self):
        self.seen = seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                port = self.server.server_address[1]
                target = {"/ici": "/fin", "/ailleurs": f"http://localhost:{port}/fin", "/standard": "http://autre.example/fin"}.get(self.path)
                self.send_response(302 if target else 200)
                if target:
                    self.send_header("Location", target)
                self.end_headers()
                if not target:
                    self.wfile.write(b'{"ok": true}' if self.path == "/fin" else b"pas du json")

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.root = f"http://127.0.0.1:{self.server.server_address[1]}"
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()


class ShopRedirects(Base):
    """Ce qu'un site peut faire lire ensuite : jamais en clair après https, jamais un port inattendu."""

    def read(self, url, *answers):
        """polite_get avec des réponses simulées ; renvoie le résultat et les adresses demandées."""
        asked, left = [], list(answers)

        def fetch(current, *_, **__):
            asked.append(current)
            return left.pop(0)
        with mock.patch.object(shops, "_fetch", fetch), mock.patch.object(pricing, "robots_allows", return_value=True), _names(["93.184.216.34"]):
            return pricing.polite_get(url, polite=pricing.Polite(delay=0, sleep=lambda _: None)), asked

    def test_clear_text_or_odd_port_after_a_redirect_is_not_read(self):
        page = ("ok", "page", "https://b.example/x")
        for target in ("http://a.example/x", "//a.example:8443/x", "https://a.example:6379/", "https://a.example:80/", "ftp://a.example/", "https://a.example:abc/", "https://[x/"):
            with self.subTest(target):
                got, asked = self.read("https://a.example/", ("redirect", target, ""), page)
                self.assertEqual((got["status"], got["page"], asked), ("refuse", "", ["https://a.example/"]))
        for source, target in (("https://a.example/", "https://b.example:443/x"), ("http://a.example/", "https://b.example/x"), ("http://a.example/", "/y")):
            with self.subTest(target):
                self.assertEqual(self.read(source, ("redirect", target, ""), page)[0]["status"], "ok")

    def test_odd_port_only_from_the_administrator_settings(self):
        page = ("ok", "page", "")
        self.assertEqual(self.read("https://a.example:8443/x", page)[1], [])
        with db.session() as connection:
            db.set_setting(connection, "shops", [{"id": "a", "name": "A", "url": "https://a.example:8443/?q={isbn}"}])
        self.assertEqual(self.read("https://a.example:8443/x", page)[0]["status"], "ok")
        self.assertEqual(self.read("https://a.example:8443/x", ("redirect", "/y", ""), page)[0]["status"], "ok")
        self.assertEqual(self.read("https://a.example:9000/x", page)[1], [])
        with mock.patch.object(pricing.registry, "owned_by_admin", return_value=False):
            self.assertEqual(self.read("https://a.example:8443/x", page)[1], [])

    def test_robots_redirect_follows_the_same_rule(self):
        handler, source = net.PublicRedirect(), urllib.request.Request("https://a.example/robots.txt")
        with _names(["93.184.216.34"]):
            self.assertIsNotNone(handler.redirect_request(source, None, 302, "", {}, "https://b.example/robots.txt"))
            for target in ("http://a.example/robots.txt", "https://a.example:8443/robots.txt"):
                with self.subTest(target), self.assertRaises(urllib.error.HTTPError):
                    handler.redirect_request(source, None, 302, "", {}, target)


class ReadJson(unittest.TestCase):
    def test_same_host_redirect_is_followed_other_host_is_refused(self):
        with _Server() as web:
            request = urllib.request.Request(web.root + "/ici", headers={"Authorization": "Bearer fictif"})
            self.assertEqual(net.read_json(request), {"ok": True})
            web.seen.clear()
            request = urllib.request.Request(web.root + "/ailleurs", headers={"Authorization": "Bearer fictif"})
            with self.assertRaises(net.NetError):
                net.read_json(request)
            self.assertEqual([path for path, _ in web.seen], ["/ailleurs"])  # jeton jamais transmis à l'autre hôte

    def test_token_is_never_forwarded_even_to_a_public_https_host(self):
        handler = net.ApiRedirect()
        with mock.patch.object(net, "public_url", return_value=True):
            plain = urllib.request.Request("https://api.example/x")
            self.assertIsNotNone(handler.redirect_request(plain, None, 302, "", {}, "https://autre.example/y"))
            with self.assertRaises(urllib.error.HTTPError):
                handler.redirect_request(plain, None, 302, "", {}, "http://autre.example/y")
            token = urllib.request.Request("https://api.example/x", headers={"Authorization": "Bearer fictif"})
            with self.assertRaises(urllib.error.HTTPError):
                handler.redirect_request(token, None, 302, "", {}, "https://autre.example/y")

    def test_unreadable_answer(self):
        with _Server() as web, self.assertRaises(net.NetError) as caught:
            net.read_json(urllib.request.Request(web.root + "/texte"))
        self.assertIsNone(caught.exception.code)


def _names(*answers):
    """getaddrinfo simulé : une réponse (liste d'adresses) par appel, la dernière est répétée."""
    left = list(answers)

    def resolve(host, port, *_, **__):
        found = left.pop(0) if len(left) > 1 else left[0]
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in found]
    return mock.patch.object(socket, "getaddrinfo", resolve)


class CheckedConnection(unittest.TestCase):
    """L'adresse jointe est celle qui a été vérifiée, quoi que réponde ensuite le nom."""
    PUBLIC, LOCAL = ["93.184.216.34"], ["127.0.0.1"]

    def joined(self, server):
        """Connexions notées ; une adresse publique mène au serveur d'essai, comme sur Internet."""
        reached = []

        def connect(address, *_):
            reached.append(address[0])
            link = socket.socket()
            link.settimeout(5)
            link.connect(("127.0.0.1", server.server.server_address[1]))
            return link
        return reached, mock.patch.object(socket, "create_connection", connect)

    def test_name_that_turns_local_after_the_check_is_never_reached(self):
        with _Server() as web:
            # Contrôle, puis connexion pour robots.txt, puis pour la page : le nom change avant l'une ou l'autre.
            for answers in ((self.PUBLIC, self.LOCAL), (self.PUBLIC, self.PUBLIC, self.LOCAL)):
                reached, connect = self.joined(web)
                with self.subTest(len(answers)), _names(*answers), connect:
                    got = pricing.polite_get("http://boutique.example/fin", polite=pricing.Polite(delay=0, sleep=lambda _: None))
                self.assertEqual(reached, self.PUBLIC * (len(answers) - 2))
                self.assertNotEqual(got["status"], "ok")
                self.assertEqual(got["page"], "")

    def test_redirect_to_a_name_that_turns_local(self):
        opener = net.public_opener(net.PublicRedirect)
        with _Server() as web:
            reached, connect = self.joined(web)
            # 1re connexion, contrôle de la redirection, puis connexion suivante.
            with _names(self.PUBLIC, self.PUBLIC, self.LOCAL), connect, self.assertRaises(urllib.error.URLError) as caught:
                opener("http://boutique.example/standard", timeout=5)
            self.assertIsInstance(caught.exception.reason, net.PrivateAddress)
            self.assertEqual((reached, [path for path, _ in web.seen]), (self.PUBLIC, ["/standard"]))

    def test_name_is_kept_for_host_and_certificate(self):
        with _Server() as web:
            port = web.server.server_address[1]
            _, connect = self.joined(web)
            with _names(self.PUBLIC), connect, net.public_opener(net.NoRedirect)(f"http://boutique.example:{port}/fin", timeout=5) as answer:
                self.assertEqual(json.loads(answer.read()), {"ok": True})
        asked = []

        def wrap(_context, _socket, server_hostname=None, **_):
            asked.append(server_hostname)
            raise ssl.SSLError("arrêt de l'essai")
        with _names(self.PUBLIC), mock.patch.object(socket, "create_connection") as connect, mock.patch.object(ssl.SSLContext, "wrap_socket", wrap), \
                self.assertRaises(urllib.error.URLError):
            net.public_opener(net.NoRedirect)("https://boutique.example/x", timeout=5)
        self.assertEqual((asked, connect.call_args.args[0]), (["boutique.example"], ("93.184.216.34", 443)))

    def test_api_redirect_to_another_host_is_checked_but_the_api_itself_is_not(self):
        handler, plain = net.ApiRedirect(), urllib.request.Request("https://api.example/x")
        with _names(self.PUBLIC):
            following = handler.redirect_request(plain, None, 302, "", {}, "https://autre.example/y")
            again = handler.redirect_request(following, None, 302, "", {}, "https://autre.example/z")
            same = handler.redirect_request(plain, None, 302, "", {}, "https://api.example/y")
        self.assertEqual((following.public_only, again.public_only, same.public_only), (True, True, False))
        with _names(self.LOCAL), mock.patch.object(socket, "create_connection") as connect, self.assertRaises(urllib.error.URLError) as caught:
            urllib.request.urlopen(following, timeout=5)
        self.assertIsInstance(caught.exception.reason, net.PrivateAddress)
        connect.assert_not_called()

    def test_administrator_proxy_is_not_filtered(self):
        with _Server() as web, mock.patch.dict("os.environ", http_proxy=web.root, no_proxy=""), mock.patch.object(socket, "getaddrinfo", socket.getaddrinfo):
            with net.public_opener(net.NoRedirect)("http://boutique.example/x", timeout=5):
                pass
            self.assertEqual([path for path, _ in web.seen], ["http://boutique.example/x"])

    def test_next_address_is_tried_when_the_first_is_unreachable(self):
        tried = []

        def connect(address, *_):
            tried.append(address[0])
            if ":" in address[0]:
                raise OSError(101, "Network is unreachable")
            return "connexion"
        with _names(["2606:2800:220:1::1", "93.184.216.34"]), mock.patch.object(socket, "create_connection", connect):
            self.assertEqual(net.public_connect(("smtp.example", 587), 5), "connexion")
        self.assertEqual(tried, ["2606:2800:220:1::1", "93.184.216.34"])

    def test_addresses_that_lead_elsewhere(self):
        refused = ["64:ff9b::7f00:1", "64:ff9b::10.0.0.1", "64:ff9b::a9fe:a9fe", "64:ff9b:1::808:808", "::127.0.0.1", "::8.8.8.8", "::1", "::",
                   "2002:7f00:1::", "2002:808:808::", "2001:0:808:808::1", "fec0::1", "fe80::1", "fd00::1", "192.88.99.1", "::ffff:127.0.0.1",
                   "::ffff:10.0.0.1", "::ffff:192.88.99.1", "::ffff:0:7f00:1", "::ffff:0:10.0.0.1", "::ffff:0:808:808", "100.64.0.1", "0.0.0.0", "224.0.0.1", "ff02::1", "169.254.169.254"]
        for address in refused:
            with self.subTest(address), _names([address]):
                self.assertEqual(net.public_addresses("x.example", 443), [])
                self.assertFalse(net.public_url("https://x.example/"))
        # Réseau mobile sans IPv4 : chaque site répond par une adresse NAT64 qui porte son IPv4 publique.
        for address in ("93.184.216.34", "2606:2800:220:1::1", "64:ff9b::5db8:d822", "::ffff:93.184.216.34"):
            with self.subTest(address), _names([address]):
                self.assertEqual(net.public_addresses("x.example", 443), [address])
        with _names(["93.184.216.34", "64:ff9b::7f00:1"]):
            self.assertEqual(net.public_addresses("x.example", 443), [])


class Jobs(unittest.TestCase):
    def test_single_run_error_kept_and_counters_reset(self):
        job, gate = jobs.Job("essai", "Déjà en cours.", done=0), threading.Event()

        def work():
            job.update(done=3)
            gate.wait(5)
            raise ValueError("panne fictive")
        self.assertEqual(job.start(work, total=4)["total"], 4)
        with self.assertRaisesRegex(RuntimeError, "Déjà en cours"):
            job.start(work)
        with self.assertLogs("manakura.jobs", "ERROR"):
            gate.set()
            for _ in range(100):
                if not job.status()["running"]:
                    break
                time.sleep(0.02)
        state = job.status()
        self.assertEqual((state["running"], state["done"], state["error"]), (False, 3, "panne fictive"))
        with mock.patch.object(jobs, "_spawn", lambda run, name: run()):
            state = job.start(lambda: None)
        self.assertEqual((state["done"], state["error"]), (0, None))


class Identity(unittest.TestCase):
    def test_phone_keeps_its_own_user_agent_followed_by_manakura(self):
        phone = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36"
        token = shops.VISITOR.set(shops.visitor_headers(phone))
        try:
            sent = shops.request_headers()["User-Agent"]
        finally:
            shops.VISITOR.reset(token)
        self.assertEqual(sent, f"{phone} ManaKura/{config.APP_VERSION}")
        self.assertTrue(config.USER_AGENT.startswith(f"ManaKura/{config.APP_VERSION} "))


class ReadUpto(Base):
    def upto(self, edition_id):
        with db.session() as connection:
            return catalog.Catalog(connection).reading.get(edition_id)

    def test_derived_from_reads_even_when_the_stored_value_drifted(self):
        with db.session() as connection:
            volume = connection.execute("SELECT id, edition_id, number FROM volumes WHERE number=2").fetchone()
        reading.set_read_until(volume["id"])
        with db.session() as connection:
            connection.execute("UPDATE reading SET read_upto=99 WHERE edition_id=?", (volume["edition_id"],))
        self.assertEqual(self.upto(volume["edition_id"]), 2)
        with db.session() as connection:
            first = connection.execute("SELECT id FROM volumes WHERE edition_id=? AND number=1", (volume["edition_id"],)).fetchone()["id"]
        reading.set_read_until(first, read=False)
        self.assertIsNone(self.upto(volume["edition_id"]))


class OldInterface(unittest.TestCase):
    def test_only_shared_scripts_remain_outside_v4(self):
        static = Path(__file__).parents[1] / "app" / "static"
        self.assertEqual({p.name for p in static.glob("*.js")}, {"join.js", "login.js", "setup.js", "sw.js", "theme.js"})
        json.loads((static / "manifest.webmanifest").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
