"""Serveur d'envoi réglé dans l'interface, liste cadeaux en PDF/CSV, panier en ligne. Aucun réseau : SMTP factice."""
import csv
import io
import json
import re
import smtplib
import socket
from unittest import mock

from app import config, connectors, db, diagnostics, exports, gifts, pdf, runtime, shops
from tests.test_features import Base, H

PASSWORD = "mot de passe fictif 42"
SERVER = {"host": "smtp.example.org", "port": 587, "security": "starttls", "user": "moi@example.org", "password": PASSWORD,
          "sender": "moi@example.org", "default_to": "proche@example.org"}


class FakeSmtp:
    """Remplace smtplib.SMTP / SMTP_SSL et note ce qui est demandé."""
    log = []

    def __init__(self, host, port, timeout=None, context=None):
        self.log.append(("connect", host, port, context is not None))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.log.append(("starttls", context is not None))

    def login(self, user, password):
        self.log.append(("login", user, password))

    def send_message(self, message):
        self.log.append(("send", message))


class SmtpTests(Base):
    def setUp(self):
        super().setUp()
        FakeSmtp.log = []

    def save(self, **values):
        return self.client.put("/api/account/smtp", headers=H, json={**SERVER, **values})

    def test_saved_settings_never_return_the_password(self):
        self.assertFalse(self.client.get("/api/account/smtp").json()["configured"])
        saved = self.save()
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual((saved.json()["password_set"], saved.json()["configured"], saved.json()["locked"]), (True, True, False))
        status = self.client.get("/api/status")
        self.assertTrue(status.json()["mail"])
        self.assertEqual(status.json()["mail_default_to"], "proche@example.org")
        for text in (saved.text, self.client.get("/api/account/smtp").text, status.text, self.client.get("/api/connectors").text):
            self.assertNotIn(PASSWORD, text)
        self.assertNotIn(PASSWORD.encode(), self.client.get("/api/backup/full.sqlite").content)
        self.assertTrue(connectors.is_enabled("smtp"))
        # Diagnostic : ni serveur, ni adresse, ni mot de passe.
        clean = diagnostics.Redactor()(f"échec {PASSWORD} smtp.example.org moi@example.org")
        for value in (PASSWORD, "example.org"):
            self.assertNotIn(value, clean)

    def test_password_is_asked_again_when_server_changes_or_encryption_is_dropped(self):
        self.save()
        self.assertEqual(self.save(password=None, default_to="").status_code, 200)
        self.assertEqual(runtime.smtp()["password"], PASSWORD)
        self.assertEqual(self.save(password=None, host="autre.example.net").status_code, 422)
        self.assertEqual(self.save(password=None, security="none").status_code, 422)
        self.assertEqual(runtime.smtp()["host"], "smtp.example.org")
        self.assertEqual(self.save(password="nouveau", host="autre.example.net").status_code, 200)
        # Sans identifiant : le mot de passe devenu inutile est effacé.
        self.assertFalse(self.save(user="", password=None).json()["password_set"])
        self.assertEqual(self.save(password=None).status_code, 422)  # identifiant sans mot de passe

    def test_invalid_values_are_refused(self):
        for wrong in ({"host": "smtp.example.org/x"}, {"host": ""}, {"port": 0}, {"sender": "moi"}, {"sender": "a@b.fr\nBcc: c@d.fr"},
                      {"default_to": "x y"}, {"security": "autre"}):
            self.assertEqual(self.save(**wrong).status_code, 422, wrong)

    def test_deployment_server_wins_as_a_whole(self):
        self.save()
        with mock.patch.multiple(config, SMTP_HOST="mail.lan", SMTP_PORT=25, SMTP_USER="", SMTP_PASSWORD="", SMTP_FROM="nas@example.org", SMTP_STARTTLS=False), \
                mock.patch.object(smtplib, "SMTP", FakeSmtp):
            server = runtime.smtp()
            self.assertEqual((server["host"], server["password"], server["locked"], server["security"]), ("mail.lan", "", True, "none"))
            self.assertEqual(self.save().status_code, 409)
            self.assertEqual(self.client.delete("/api/account/smtp", headers=H).status_code, 409)
            self.assertEqual(self.client.post("/api/account/smtp/test", headers=H, json={"to": "a@example.org"}).status_code, 200)
        self.assertEqual([e[0] for e in FakeSmtp.log], ["connect", "send"])  # ni STARTTLS ni identifiant
        with mock.patch.object(config, "SMTP_PASSWORD", "secret-deploiement"):
            self.assertEqual(runtime.smtp()["password"], PASSWORD)  # jamais envoyé vers un serveur saisi

    def test_test_message_uses_the_chosen_security(self):
        self.assertEqual(self.client.post("/api/account/smtp/test", headers=H, json={"to": "a@example.org"}).status_code, 400)
        self.save()
        with mock.patch.object(smtplib, "SMTP", FakeSmtp):
            self.assertEqual(self.client.post("/api/account/smtp/test", headers=H, json={"to": "a@example.org"}).status_code, 200)
        self.assertEqual(FakeSmtp.log[:3], [("connect", "smtp.example.org", 587, False), ("starttls", True), ("login", "moi@example.org", PASSWORD)])
        FakeSmtp.log = []
        self.save(security="ssl", port=465)
        with mock.patch.object(smtplib, "SMTP_SSL", FakeSmtp):
            self.client.post("/api/account/smtp/test", headers=H, json={"to": "a@example.org"})
        self.assertEqual([e[0] for e in FakeSmtp.log], ["connect", "login", "send"])
        self.assertEqual(FakeSmtp.log[0], ("connect", "smtp.example.org", 465, True))
        smtp = next(c for c in self.client.get("/api/connectors").json() if c["id"] == "smtp")
        self.assertTrue(smtp["last_ok"])

    def test_failures_are_explained(self):
        self.save()
        for error, expected in ((smtplib.SMTPAuthenticationError(535, b"no"), "mot de passe"), (socket.gaierror(), "introuvable"),
                                (TimeoutError(), "ne répond pas"), (smtplib.SMTPNotSupportedError("x"), "Sécurité")):
            with mock.patch.object(smtplib, "SMTP", side_effect=error):
                r = self.client.post("/api/account/smtp/test", headers=H, json={"to": "a@example.org"})
            self.assertEqual(r.status_code, 502)
            self.assertIn(expected, r.json()["detail"])

    def test_remove(self):
        self.save()
        self.assertFalse(self.client.delete("/api/account/smtp", headers=H).json()["configured"])
        with db.session() as connection:
            self.assertIsNone(db.get_meta(connection, "smtp_password"))


class GiftFileTests(Base):
    def add(self, label="Naruto t.3", **values):
        self.client.post("/api/todos", headers=H, json={"label": label, **values})

    def test_empty_list_is_refused(self):
        self.assertEqual(self.client.get("/api/gift/export.pdf").status_code, 404)
        self.assertEqual(self.client.get("/api/gift/export.exe").status_code, 422)

    def test_csv_is_excel_ready_and_formula_safe(self):
        volume = next(v for v in self.client.get("/api/data").json()["volumes"] if v["isbn"])
        self.add("Tome du catalogue", kind="volume", ref_id=volume["id"], price=6.99, priority=1)
        self.add("=cmd|calc", note="Édition reliée ; si possible")
        r = self.client.get("/api/gift/export.csv")
        self.assertTrue(r.content.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(rows[0][:6], ["Titre", "Prix indicatif (€)", "Très attendu", "ISBN", "Sortie", "Note"])
        first = next(r for r in rows if r[0] == "Tome du catalogue")
        self.assertEqual(first[1:4], ["6,99", "oui", volume["isbn"]])
        self.assertTrue(first[6].startswith("https://"))
        self.assertIn("'=cmd|calc", [r[0] for r in rows])

    def test_pdf_is_valid_and_hidden_items_stay_out(self):
        self.client.post("/api/gift", headers=H, json={"action": "title", "title": "Noël d'Éloïse (2026)"})
        for number in range(1, 40):
            self.add(f"Série n° {number} — l'été", price=7.5, note="Une note")
        todo = self.client.get("/api/todos").json()[0]
        self.client.patch(f"/api/todos/{todo['id']}", headers=H, json={"gift": False})
        r = self.client.get("/api/gift/export.pdf")
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertIn("noel-d-eloise-2026", r.headers["content-disposition"])
        data = r.content
        self.assertTrue(data.startswith(b"%PDF-1.4") and data.endswith(b"%%EOF\n"))
        self.assertGreater(data.count(b"/Type /Page "), 1)
        self.assertIn("Total indicatif : 285,00 €".encode("cp1252"), data)
        self.assertNotIn(f"({todo['label']})".encode("cp1252"), data)
        # Table des positions exacte : chaque objet est là où elle l'annonce.
        start = int(re.search(rb"startxref\n(\d+)", data)[1])
        offsets = [int(line[:10]) for line in data[start:].split(b"\n")[3:] if line.endswith(b" n ")]
        for number, offset in enumerate(offsets, start=1):
            self.assertTrue(data[offset:].startswith(b"%d 0 obj" % number))

    def test_pdf_text_stays_inside_the_page(self):
        width = pdf.WIDTH - 2 * pdf.MARGIN
        lines = pdf.wrap("Très long titre " * 30 + "x" * 400, 12, width, True)
        self.assertTrue(all(pdf.text_width(line, 12, True) <= width for line in lines))
        self.assertEqual(pdf._clean("Tōkyō\nGhoul"), "Tokyo Ghoul")
        self.assertEqual(pdf._literal("a(b)\\"), b"(a\\(b\\)\\\\)")

    def test_mail_sends_the_chosen_file(self):
        self.add(price=6.9)
        self.assertEqual(self.client.post("/api/gift/mail", headers=H, json={"to": ["a@example.org"]}).status_code, 400)
        with mock.patch.object(exports, "mail_enabled", return_value=True), mock.patch.object(exports, "send_mail") as send:
            for kind in ("pdf", "csv"):
                r = self.client.post("/api/gift/mail", headers=H, json={"to": ["a@example.org"], "format": kind, "message": "Coucou"})
                self.assertEqual(r.status_code, 200, r.text)
                args, kwargs = send.call_args
                self.assertEqual((args[1], args[2], kwargs["mimetype"]), (gifts.DEFAULT_TITLE, "Coucou", gifts.MIME[kind]))
                self.assertTrue(args[3].endswith("." + kind))
            self.assertEqual(self.client.post("/api/gift/mail", headers=H, json={"to": ["pas une adresse"]}).status_code, 422)


class BasketTests(Base):
    AMAZON = {"id": "amazon", "name": "Amazon", "condition": "neuf", "url": "https://www.amazon.fr/s?k={isbn}", "buy_url": "https://www.amazon.fr/dp/{asin}"}
    FNAC = {"id": "fnac", "name": "FNAC", "condition": "neuf", "url": "https://www.fnac.com/SearchResult/ResultList.aspx?Search={isbn}"}

    def volume(self, number, isbn="9782723488525", asin=None):
        return {"id": f"v{number}", "isbn": isbn, "asin": asin, "series": "Série", "number": number, "query": f"Série {number}"}

    def test_amazon_groups_and_others_open_one_by_one(self):
        volumes = [self.volume(1), self.volume(2, isbn="9791032700000"), self.volume(3, isbn="9791032700001", asin="B0FICTIF01")]
        amazon, fnac = shops.basket(volumes, [self.FNAC, self.AMAZON])
        self.assertEqual(amazon["id"], "amazon")
        self.assertEqual(amazon["grouped"], ["v1", "v3"])  # ISBN 979 sans ASIN : page du tome seulement
        self.assertEqual(amazon["cart_urls"], ["https://www.amazon.fr/gp/aws/cart/add.html?ASIN.1=2723488527&Quantity.1=1&ASIN.2=B0FICTIF01&Quantity.2=1"])
        self.assertEqual(len(amazon["pages"]), 3)
        self.assertEqual((fnac["cart_urls"], fnac["grouped"], len(fnac["pages"])), ([], [], 3))

    def test_long_lists_are_split_and_lookalike_hosts_ignored(self):
        self.assertEqual(len(shops.cart_urls(self.AMAZON, ["B0FICTIF01"] * 65)), 3)
        self.assertEqual(shops.cart_urls({"url": "https://www.amazon.fr.example.org/s?k={isbn}"}, ["B0FICTIF01"]), [])

    def test_route(self):
        ids = [v["id"] for v in self.client.get("/api/data").json()["volumes"]][:2]
        found = self.client.post("/api/shops/basket", headers=H, json={"volume_ids": [*ids, "inconnu", ids[0]]}).json()["shops"]
        self.assertTrue(found and all(len(s["pages"]) <= 2 for s in found))
        self.assertNotIn("vinted", json.dumps(found))  # occasion : jamais dans un panier groupé
        self.assertEqual(self.client.post("/api/shops/basket", headers=H, json={"volume_ids": []}).status_code, 422)
