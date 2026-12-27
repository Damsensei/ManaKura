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


STANDARD_PORTS = {"http": 80, "https": 443}


def port_of(url):
    """Port d'une adresse http(s) ; None si elle est illisible ou d'un autre type."""
    try:
        parsed = urllib.parse.urlparse(url)
        return STANDARD_PORTS[parsed.scheme] if parsed.port is None else parsed.port
    except (KeyError, ValueError):
        return None


def odd_port(url):
    """(hôte, port) si l'adresse ne vise pas le port standard, sinon None."""
    parsed = urllib.parse.urlparse(url)
    port = port_of(url)
    return None if port == STANDARD_PORTS.get(parsed.scheme) else (parsed.hostname, port)


def redirect_problem(source, target):
    """Redirection décidée par un site : jamais de https vers http, ni vers un port inhabituel d'une autre adresse."""
    if port_of(target) is None:
        return "Redirection illisible."
    if source.lower().startswith("https:") and not target.lower().startswith("https:"):
        return "Redirection vers une adresse non chiffrée : non suivie."
    if odd_port(target) and odd_port(target) != odd_port(source):
        return "Redirection vers un port inhabituel : non suivie."
    return None


def public_url(url, resolver=None):
    """Contrôle à la saisie et avant une lecture (la connexion revérifie, `public_connect`) : http(s), sans identifiants, et toutes les adresses de l'hôte sont publiques.
    Un nom qui ne se résout pas passe (la requête échouera d'elle-même : « injoignable »)."""
    port = port_of(url)
    if port is None:
        return False
    parsed = urllib.parse.urlparse(url)
    if not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        return bool(public_addresses(parsed.hostname, port, resolver))
    except (OSError, UnicodeError):
        return True


# Adresses qui passent pour publiques mais relaient vers une autre : compatibles IPv4, SIIT, site local, 6to4, Teredo, NAT64 privé.
_RELAYS = tuple(map(ipaddress.ip_network, ("::/96", "::ffff:0:0:0/96", "fec0::/10", "2002::/16", "2001::/32", "64:ff9b:1::/48", "192.88.99.0/24")))
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _public(address):
    """Adresse d'Internet ? Une IPv4 portée par une IPv6 est jugée elle-même : `::ffff:…` et le NAT64 commun, que
    les réseaux mobiles sans IPv4 donnent pour tous les sites."""
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and (ip.ipv4_mapped or ip in _NAT64):
        return _public(ip.ipv4_mapped or ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return ip.is_global and not ip.is_multicast and not any(ip in network for network in _RELAYS if network.version == ip.version)


def public_addresses(host, port, resolver=None):
    """Adresses de l'hôte, ou [] si l'une d'elles est locale, privée ou réservée. OSError si le nom ne se résout pas."""
    found = [info[4][0].split("%", 1)[0] for info in (resolver or socket.getaddrinfo)(host, port, type=socket.SOCK_STREAM)]
    try:
        return list(dict.fromkeys(found)) if all(map(_public, found)) else []
    except ValueError:
        return []


class PrivateAddress(OSError):
    """Connexion refusée : l'hôte a une adresse locale, privée ou réservée."""


def public_connect(address, timeout=socket.getdefaulttimeout(), source_address=None):
    """`socket.create_connection` vers l'une des adresses vérifiées, jamais vers le nom : une seconde résolution
    pourrait répondre autre chose. L'appelant garde le nom pour le certificat et l'en-tête Host."""
    host, port = address
    found = public_addresses(host, port)
    if not found:
        raise PrivateAddress("Adresse non publique refusée.")
    for ip in found[:-1]:
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError:  # réseau injoignable compris : serveur sans IPv6 devant un nom qui en a une
            continue
    return socket.create_connection((found[-1], port), timeout, source_address)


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


class _Checked:
    """Connexions limitées aux adresses publiques : toutes (`always`), ou celles des requêtes marquées `public_only`.
    Derrière un proxy choisi par l'administrateur, c'est lui qui résout les noms : sa propre adresse n'est pas filtrée."""
    always = True

    def do_open(self, http_class, req, **options):
        if not (self.always or getattr(req, "public_only", False)) or req.has_proxy() or getattr(req, "_tunnel_host", None):
            return super().do_open(http_class, req, **options)

        def connect(host, **values):
            connection = http_class(host, **values)
            connection._create_connection = public_connect
            return connection
        return super().do_open(connect, req, **options)


class PublicHTTP(_Checked, urllib.request.HTTPHandler):
    pass


class PublicHTTPS(_Checked, urllib.request.HTTPSHandler):
    pass


class _MarkedHTTP(PublicHTTP):
    always = False


class _MarkedHTTPS(PublicHTTPS):
    always = False


def public_opener(redirects):
    """Lecture d'une adresse choisie par un utilisateur ou par un site : chaque connexion est vérifiée."""
    return urllib.request.build_opener(redirects, PublicHTTP, PublicHTTPS).open


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Pages : aucune redirection suivie automatiquement (polite_get revérifie hôte et robots.txt)."""
    def redirect_request(self, *args, **kwargs):
        return None


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    """robots.txt : redirections suivies (RFC 9309, 5 au plus) vers des adresses publiques seulement."""
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if redirect_problem(req.full_url, newurl) or not public_url(newurl):
            raise urllib.error.HTTPError(newurl, 403, "Redirection refusée", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ApiRedirect(urllib.request.HTTPRedirectHandler):
    """API : une redirection vers un autre hôte doit être en https et publique, et n'est jamais suivie
    si la requête porte un jeton (urllib le renverrait au nouvel hôte)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        source, target = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        elsewhere = (source.scheme, source.netloc.lower()) != (target.scheme, target.netloc.lower())
        if elsewhere and (
                req.has_header("Authorization") or target.scheme != "https" or not public_url(newurl)):
            raise urllib.error.HTTPError(newurl, 403, "Redirection refusée", headers, fp)
        following = super().redirect_request(req, fp, code, msg, headers, newurl)
        following.public_only = elsewhere or getattr(req, "public_only", False)  # hôte donné par la réponse, pas par nous
        return following


# Tout `urllib.request.urlopen` de l'application passe par cette règle.
urllib.request.install_opener(urllib.request.build_opener(ApiRedirect, _MarkedHTTP, _MarkedHTTPS))


def read_json(request, opener=None, timeout=15, limit=5_000_000):
    """Réponse JSON d'une API ; lève NetError (jamais l'adresse ni les en-têtes dans le message)."""
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            return json.loads(response.read(limit))
    except urllib.error.HTTPError as error:
        raise NetError(error.code) from None
    except (OSError, ValueError, http.client.HTTPException):   # URLError et TimeoutError sont des OSError
        raise NetError() from None
