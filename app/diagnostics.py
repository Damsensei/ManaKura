"""Diagnostic technique téléchargeable (Paramètres › Aide et diagnostic, audit 2026-12 A2).

Un ZIP à analyser ensemble, **sans donnée personnelle ni secret**. Le contenu est construit sur
**liste blanche** (on n'y met que des champs choisis), puis tout texte libre restant est
**expurgé** (`redact`) :
- secrets connus (runtime.SECRETS, mots de passe SMTP/administrateur), paramètres d'URL
  `key`, `token`, `password`, `secret`, `signature`… ;
- adresses e-mail, adresses IP, pseudo MangaCollec, titres des séries du catalogue.

Fichiers : `serveur.json` (version, schéma, nombre de lignes par table, santé des connecteurs
— code d'erreur seulement —, dernières tâches sans champ libre, secrets configurés ou non),
`navigateur.json` (envoyé par l'onglet : appareil, écran, erreurs JavaScript récentes),
`journal.txt` (derniers messages de l'application, gardés en mémoire, expurgés), `LISEZMOI.txt`.
L'aperçu (`preview`) montre exactement ce qui sera dans le ZIP."""
import io
import json
import logging
import platform
import re
import sys
import zipfile
from collections import deque

from . import config, connectors, db, mangacollec, migrations, runtime, timeutil

LOG_LINES = 300
_BUFFER = deque(maxlen=LOG_LINES)  # serveur et collection par défaut
_OTHERS = {}  # autres collections : chacune ne voit que ses propres messages


def _buffer():
    collection = db.COLLECTION.get()
    return _BUFFER if collection == db.DEFAULT else _OTHERS.setdefault(collection, deque(maxlen=LOG_LINES))


class _MemoryHandler(logging.Handler):
    """Derniers messages de l'application, en mémoire seulement (aucun fichier de journal)."""

    def emit(self, record):
        try:
            text = record.getMessage()
            if record.exc_info:
                text += " | " + logging.Formatter().formatException(record.exc_info).splitlines()[-1]
            _buffer().append(f"{self.formatter.formatTime(record) if self.formatter else record.created} "
                           f"{record.levelname} {record.name} {text}"[:1000])
        except Exception:  # noqa: BLE001 - un journal ne doit jamais casser l'application
            pass


def install():
    """Branche le tampon mémoire sur le journal racine (idempotent)."""
    root = logging.getLogger()
    if not any(isinstance(h, _MemoryHandler) for h in root.handlers):
        handler = _MemoryHandler(level=logging.INFO)
        handler.setFormatter(logging.Formatter())
        root.addHandler(handler)


# ---- expurgation ---------------------------------------------------------------------------
_URL_SECRET = re.compile(r"(?i)([?&;](?:key|api_?key|token|access_token|password|passwd|secret|signature|sig|auth)=)[^&#\s\"']+")
_BEARER = re.compile(r"(?i)\b(bearer|token)\s+[A-Za-z0-9._~+/=-]{8,}")
_GITHUB_TOKEN = re.compile(r"\b(?:github_pat|ghp|gho|ghs)_[A-Za-z0-9_]{10,}")
_WEBHOOK = re.compile(r"https://(?:discord|discordapp)\.com/api/webhooks/\S+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
# Forme complète (8 groupes) ou abrégée (« :: ») : une heure « 13:08:01 » n'est pas une adresse.
_IPV6 = re.compile(r"(?i)(?<![\w:])(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}"
                   r"|(?:[0-9a-f]{1,4}:){0,6}[0-9a-f]{0,4}::(?:[0-9a-f]{1,4}:){0,6}[0-9a-f]{0,4})(?![\w:])")


class Redactor:
    """Expurge un texte libre ; les valeurs connues (secrets, pseudo, titres) sont lues une fois."""

    def __init__(self, connection=None):
        values = [runtime.secret(key) for key in runtime.SECRET_KEYS]
        mail = runtime.smtp()
        values += [config.SMTP_PASSWORD, *(mail[k] for k in ("password", "host", "user", "sender", "default_to")), getattr(config, "ADMIN_PASSWORD", ""), config.SESSION_SECRET,
                   *(getattr(config, s["env"], "") for s in runtime.SECRETS.values() if s["env"])]
        self.secrets = sorted({v for v in values if v and len(v) >= 6}, key=len, reverse=True)
        self.pseudo = runtime.mangacollec_user()
        self.titles = []
        if connection is not None:
            found = {r[0] for r in connection.execute("SELECT title FROM series WHERE title IS NOT NULL")}
            # Titres de 4 caractères et plus (les plus longs d'abord : « Naruto Shippuden » avant « Naruto »).
            self.titles = sorted((t for t in found if len(t.strip()) >= 4), key=len, reverse=True)
        self._title_re = (re.compile("|".join(re.escape(t) for t in self.titles), re.I) if self.titles else None)

    def __call__(self, text, ips=True):
        if text is None:
            return None
        text = str(text)
        for value in self.secrets:
            text = text.replace(value, "[secret]")
        text = _WEBHOOK.sub("[webhook]", text)
        text = _GITHUB_TOKEN.sub("[jeton]", text)
        text = _URL_SECRET.sub(r"\1[secret]", text)
        text = _BEARER.sub(r"\1 [secret]", text)
        text = _EMAIL.sub("[e-mail]", text)
        if self.pseudo and len(self.pseudo) >= 2:
            text = re.sub(rf"(?i)(?<![\w]){re.escape(self.pseudo)}(?![\w])", "[pseudo]", text)
        if self._title_re:
            text = self._title_re.sub("[titre]", text)
        if ips:  # pas dans l'identité du navigateur : « Chrome/120.0.0.0 » n'est pas une adresse
            text = _IPV4.sub("[ip]", text)
            text = _IPV6.sub("[ip]", text)
        return text


def error_code(message):
    """Code court d'une erreur de connecteur (« HTTP 429 », « délai dépassé »…), jamais le message brut."""
    if not message:
        return None
    text = str(message)
    found = re.search(r"\b(?:HTTP\s*)?([1-5]\d\d)\b", text)
    if found:
        return f"HTTP {found.group(1)}"
    lowered = text.lower()
    for word, code in (("robots", "robots.txt"), ("délai", "délai dépassé"), ("timeout", "délai dépassé"),
                       ("injoignable", "injoignable"), ("refus", "refus"), ("quota", "quota"), ("désactiv", "désactivé")):
        if word in lowered:
            return code
    return "erreur"


# ---- contenu ------------------------------------------------------------------------------
def _duration(start, end):
    try:
        from datetime import datetime
        return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


def _client(raw, redact):
    """Contexte du navigateur : clés connues seulement, valeurs courtes et expurgées."""
    if not isinstance(raw, dict):
        return {}
    keys = ("user_agent", "viewport", "mode", "page", "language", "standalone", "android_app", "online")
    out = {k: redact(str(raw[k])[:300], ips=k != "user_agent") for k in keys if raw.get(k) is not None}
    if isinstance(raw.get("errors"), list):
        out["errors"] = [redact(str(e)[:400]) for e in raw["errors"][:10]]
    return out


def build(client=None):
    """Contenu du diagnostic : {nom de fichier: texte}. Rien d'autre n'entre dans le ZIP."""
    with db.session() as connection:
        redact = Redactor(connection)
        inventory = migrations.inventory(connection)
        jobs = [dict(r) for r in connection.execute(
            "SELECT mode, status, started_at, finished_at, detail FROM sync_log ORDER BY id DESC LIMIT 10")]
        schema = migrations.current_version(connection)
    health = [{"id": c["id"], "actif": c["enabled"], "configure": c["configured"], "base": c["always_on"],
               "dernier_succes": c["last_ok"], "derniere_erreur_le": c["last_error_at"],
               "derniere_erreur": error_code(c["last_error"])} for c in connectors.listing()]
    server = {
        "genere_le": timeutil.now_iso(),
        "version": config.APP_VERSION,
        "schema": schema, "schema_attendu": migrations.LATEST,
        "python": sys.version.split()[0], "systeme": platform.system(), "architecture": platform.machine(),
        "tables": inventory,
        "connecteurs": health,
        "source_illisible": mangacollec.changed(),
        "taches": [{"mode": j["mode"], "statut": j["status"], "debut": j["started_at"],
                    "duree_s": _duration(j["started_at"], j["finished_at"]),
                    "erreur": error_code(j["detail"]) if j["status"] != "ok" else None} for j in jobs],
        "secrets_configures": {k: {"configure": v["set"], "impose_par_deploiement": v["locked"]}
                               for k, v in runtime.secrets_status().items()},
        "planificateur": bool(config.SCHEDULER_ENABLED),
    }
    lines = [redact(line) for line in list(_buffer())]
    readme = ("Diagnostic technique MangaTrack\n\n"
              "Contenu sur liste blanche : version, schéma, nombre de lignes par table, santé des connecteurs\n"
              "(code d'erreur seulement), dernières tâches (sans détail), navigateur et erreurs JavaScript\n"
              "récentes, derniers messages de l'application expurgés (secrets, e-mails, adresses IP, pseudo,\n"
              "titres). Aucune donnée de collection, aucun mot de passe, aucune clé.\n")
    return {
        "LISEZMOI.txt": readme,
        "serveur.json": json.dumps(server, ensure_ascii=False, indent=2),
        "navigateur.json": json.dumps(_client(client, redact), ensure_ascii=False, indent=2),
        "journal.txt": "\n".join(lines) + ("\n" if lines else "(aucun message depuis le démarrage)\n"),
    }


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def filename():
    return f"mangatrack-diagnostic-{timeutil.now().strftime('%Y%m%d-%H%M%S')}.zip"
