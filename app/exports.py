"""Exports Excel (.xlsx), CSV et envoi par e-mail."""
import csv
import io
import re
import smtplib
import socket
import ssl
from email.message import EmailMessage

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import config, connectors, db, net, registry, runtime
from .schemas import BaseModel, Field, field_validator

HEADER_FILL = PatternFill("solid", fgColor="2B2D42")
HEADER_FONT = Font(bold=True, color="FFFFFF")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_FORMULA_START = ("=", "+", "-", "@")


def _safe(value):
    """Neutralise l'injection de formules (texte venant de sites tiers)."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def add_sheet(workbook, title, columns, rows):
    sheet = workbook.create_sheet(re.sub(r"[\[\]\*\?/\\:]", " ", title)[:31] or "Feuille")
    sheet.append([c["label"] for c in columns])
    for cell in sheet[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        values = [row.get(c["key"]) for c in columns] if isinstance(row, dict) else list(row)[:len(columns)]
        sheet.append([_safe(v) for v in values])
    for index, column in enumerate(columns, start=1):
        letter = get_column_letter(index)
        if column.get("type") == "money":
            for cell in sheet[letter][1:]:
                cell.number_format = '#,##0.00 "€"'
        width = max([len(str(column["label"]))] + [len(str(c.value or "")) for c in sheet[letter][1:200]])
        sheet.column_dimensions[letter].width = min(max(10, width + 2), 60)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    return sheet


def workbook_bytes(sheets):
    """sheets = [(titre, colonnes, lignes)] ; colonnes = [{key, label, type?}]."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, columns, rows in sheets:
        add_sheet(workbook, title, columns, rows)
    if not workbook.sheetnames:
        workbook.create_sheet("Vide")
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def csv_bytes(columns, rows):
    """CSV pour tableur français : « ; », UTF-8 avec BOM, texte neutralisé contre les formules."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(columns)
    writer.writerows([[_safe(value) for value in row] for row in rows])
    return buffer.getvalue().encode("utf-8-sig")


class MailTo(BaseModel):
    """Destinataires d'un envoi (base commune des requêtes d'envoi)."""
    to: list[str] = Field(min_length=1, max_length=10)

    @field_validator("to")
    @classmethod
    def emails(cls, values):
        for value in values:
            if not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", value):
                raise ValueError(f"Adresse invalide : {value}")
        return values


def mail_enabled():
    server = runtime.smtp()
    return bool(server["host"] and server["sender"])


def mail_error(error):
    """Cause d'un échec d'envoi, en clair (sans la réponse brute du serveur quand elle n'aide pas)."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "identifiant ou mot de passe refusé par le serveur (Gmail, Outlook… demandent un mot de passe d'application)."
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return "le serveur ne propose pas ce type de sécurité ou de connexion : vérifiez « Sécurité » et le port."
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "destinataire refusé par le serveur."
    if isinstance(error, smtplib.SMTPSenderRefused):
        return "adresse d'expéditeur refusée par le serveur."
    if isinstance(error, ssl.SSLCertVerificationError):
        return "le certificat du serveur n'est pas reconnu."
    if isinstance(error, ssl.SSLError):
        return "la connexion chiffrée a échoué : vérifiez « Sécurité » et le port (587 : STARTTLS, 465 : SSL)."
    if isinstance(error, socket.gaierror):
        return "serveur introuvable : vérifiez son nom."
    if isinstance(error, (TimeoutError, ConnectionError, smtplib.SMTPServerDisconnected)):
        return "le serveur ne répond pas : vérifiez le port et la sécurité."
    return str(error)


PRIVATE_SERVER = "serveur local ou privé refusé : seul un administrateur peut utiliser un relais du réseau interne."


def public_server_only():
    """Vrai si la collection courante appartient à un compte non administrateur : son serveur d'envoi doit être sur
    Internet, sinon il ferait ouvrir au serveur des connexions vers son réseau interne."""
    if config.PHONE or runtime.smtp()["locked"]:
        return False
    found = registry.collection(db.COLLECTION.get())
    owner = registry.user(found["owner_id"]) if found else None
    return not owner or owner["role"] != "admin"


def private_server(host, port):
    """Contrôle à la saisie ; un nom introuvable passe, la connexion le revérifie."""
    try:
        return host.lower().endswith(("localhost", *net.PRIVATE_SUFFIXES)) or not net.public_addresses(host, port, socket.getaddrinfo)
    except (OSError, UnicodeError):
        return False


class _PublicOnly:
    """Se connecte à l'adresse vérifiée, pas au nom : une seconde résolution pourrait répondre autre chose.
    smtplib garde le nom demandé pour contrôler le certificat."""
    def _get_socket(self, host, port, timeout):
        addresses = net.public_addresses(host, port, socket.getaddrinfo)
        if not addresses:
            raise RuntimeError(PRIVATE_SERVER)
        for address in addresses[:-1]:
            try:
                return super()._get_socket(address, port, timeout)
            except (TimeoutError, ConnectionError):
                continue
        return super()._get_socket(addresses[-1], port, timeout)


class _PublicSMTP(_PublicOnly, smtplib.SMTP):
    pass


class _PublicSMTPSSL(_PublicOnly, smtplib.SMTP_SSL):
    pass


def send_mail(recipients, subject, body, filename=None, content=None, sender=None, mimetype=XLSX):
    """Envoie un message, avec une pièce jointe si `filename` est donné."""
    server = runtime.smtp()
    if not (server["host"] and server["sender"]):
        raise RuntimeError("serveur d'envoi non configuré (Paramètres › Services connectés › E-mail).")
    if not connectors.is_enabled("smtp"):
        raise RuntimeError("connecteur e-mail désactivé (Paramètres › Services connectés).")
    message = EmailMessage()
    message["From"] = server["sender"]
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    if filename:
        maintype, subtype = mimetype.split("/")
        message.add_attachment(content, maintype=maintype, subtype=subtype, filename=filename)
    # Certificat vérifié pour un serveur saisi ; un déploiement existant (serveur local) garde son comportement.
    context = None if server["locked"] else ssl.create_default_context()
    plain, secure = (_PublicSMTP, _PublicSMTPSSL) if public_server_only() else (smtplib.SMTP, smtplib.SMTP_SSL)
    try:
        if server["security"] == "ssl":
            connection = (sender or secure)(server["host"], server["port"], timeout=30, context=context)
        else:
            connection = (sender or plain)(server["host"], server["port"], timeout=30)
        with connection as smtp:
            if server["security"] == "starttls":
                smtp.starttls(context=context)
            if server["user"]:
                smtp.login(server["user"], server["password"])
            smtp.send_message(message)
    except Exception as error:
        connectors.report("smtp", False, mail_error(error))
        raise
    connectors.report("smtp", True)
