"""Réseau commun (audit 2026-12, T7/T8) : lecture JSON des API, délai entre requêtes, redirections
sûres et garde SSRF. Les pages des boutiques passent en plus par app/pricing.py (robots.txt)."""
import http.client
import ipaddress
import json
import random
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class NetError(Exception):
    """Service injoignable ou réponse illisible (`code` None), ou réponse HTTP en erreur (`code`)."""

    def __init__(self, code=None):
        super().__init__(f"HTTP {code}" if code else "service injoignable")
        self.code = code


class Throttle:
    """Délai entre deux requêtes vers un même hôte, sûr entre fils. `delay` : secondes, ou
    (minimum, maximum) pour un délai tiré au hasard à chaque requête."""

    def __init__(self, delay, clock=time.monotonic, sleep=time.sleep):
        self.delay, self.clock, self.sleep = delay, clock, sleep
        self._next = {}
        self._lock = threading.Lock()

    def _pause(self):
        return random.uniform(*self.delay) if isinstance(self.delay, tuple) else self.delay

    def wait(self, host=""):
        with self._lock:
            now = self.clock()
            slot = max(now, self._next.get(host, 0.0))
            self._next[host] = slot + self._pause()
        if slot > now:
            self.sleep(slot - now)


def public_url(url, resolver=socket.getaddrinfo):
    """Garde SSRF : http(s), sans identifiants, et toutes les adresses de l'hôte sont publiques.
    Un nom qui ne se résout pas passe (la requête échouera d'elle-même : « injoignable »)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        return bool(public_addresses(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), resolver))
    except (OSError, UnicodeError):
        return True


def public_addresses(host, port, resolver=socket.getaddrinfo):
    """Adresses de l'hôte, ou [] si l'une d'elles est locale, privée ou réservée. OSError si le nom ne se résout pas."""
    found = [info[4][0].split("%", 1)[0] for info in resolver(host, port, type=socket.SOCK_STREAM)]
    try:
        public = all(ip.is_global and not ip.is_multicast for ip in map(ipaddress.ip_address, found))
    except ValueError:
        return []
    return list(dict.fromkeys(found)) if public else []


PRIVATE_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def shop_url_problem(url):
    """Adresse de boutique saisie : message d'erreur, ou None si elle vise un hôte public."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https" or not host:
        return "Adresse https:// attendue."
    if parsed.username or parsed.password:
        return "Identifiants interdits dans l'adresse."
    if host == "localhost" or host.endswith(PRIVATE_SUFFIXES) or "." not in host:
        return "Hôte local ou interne refusé."
    try:
        if not ipaddress.ip_address(host).is_global:
            return "Adresse IP non publique refusée."
    except ValueError:
        pass                  # nom de domaine : résolu et revérifié à chaque lecture
    return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Pages : aucune redirection suivie automatiquement (polite_get revérifie hôte et robots.txt)."""
    def redirect_request(self, *args, **kwargs):
        return None


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    """robots.txt : redirections suivies (RFC 9309, 5 au plus) vers des adresses publiques seulement."""
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_url(newurl):
            raise urllib.error.HTTPError(newurl, 403, "Redirection vers une adresse non publique", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ApiRedirect(urllib.request.HTTPRedirectHandler):
    """API : une redirection vers un autre hôte doit être en https et publique, et n'est jamais suivie
    si la requête porte un jeton (urllib le renverrait au nouvel hôte)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        source, target = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        if (source.scheme, source.netloc.lower()) != (target.scheme, target.netloc.lower()) and (
                req.has_header("Authorization") or target.scheme != "https" or not public_url(newurl)):
            raise urllib.error.HTTPError(newurl, 403, "Redirection refusée", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Tout `urllib.request.urlopen` de l'application passe par cette règle.
urllib.request.install_opener(urllib.request.build_opener(ApiRedirect))


def read_json(request, opener=None, timeout=15, limit=5_000_000):
    """Réponse JSON d'une API ; lève NetError (jamais l'adresse ni les en-têtes dans le message)."""
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            return json.loads(response.read(limit))
    except urllib.error.HTTPError as error:
        raise NetError(error.code) from None
    except (OSError, ValueError, http.client.HTTPException):   # URLError et TimeoutError sont des OSError
        raise NetError() from None
