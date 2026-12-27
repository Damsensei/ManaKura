"""Relevés de prix « polis » : valeur estimée de la collection et mode magasin.

Sources lues (jamais MangaCollec, jamais la page de résultats Google) :
- boutiques configurées (Réglages → boutiques), page de recherche par ISBN (sinon titre + tome),
  données produit schema.org lues par app/shops.py ;
- API publique officielle Google Books (`volumes?q=isbn:`) : résumé et prix catalogue en euros.

Règles réseau (docs/DECISIONS.md) :
- User-Agent : navigateur de l'utilisateur + « MangaTrack/version » pour un relevé qu'il lance,
  sinon celui de l'application (app/shops.py) ;
- robots.txt lu (cache 24 h, RFC 9309 : jokers `*`/`$`, règle la plus longue) et respecté avant
  toute page ; illisible = pas de requête ; chaque redirection est revérifiée (hôte, robots.txt) ;
- adresses non publiques refusées (boutiques et redirections), puis connexion à l'adresse vérifiée ;
- 3 à 5 s, au hasard, entre deux requêtes vers un même domaine ; délai d'attente court ;
- refus (401/403/429/503, défi anti-robot, robots.txt) = statut `refuse` + lien direct,
  jamais de contournement ;
- connecteurs `shops` et `googlebooks` vérifiés avant tout appel (aucun réseau sinon).

Statuts d'un relevé : ok | introuvable | refuse | erreur (+ desactive si le connecteur est coupé).
Les relevés sont mis en cache en base : `prices` (boutiques, `source='releve'` depuis la v12) et
`book_info` (Google Books, v10).
"""
import html as html_lib
import itertools
import json
import logging
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout, as_completed, wait
from datetime import datetime, timedelta

from . import catalog as catalog_module, config, connectors, db, ebay, jobs, net, notify, registry, runtime, shops, timeutil
from .net import public_url, shop_url_problem  # noqa: F401 - shop_url_problem : saisie des boutiques

log = logging.getLogger("mangatrack.pricing")

TIMEOUT = 8               # secondes par requête (relevés en tâche de fond)
SEARCH_TIMEOUT = 4        # secondes par requête en mode magasin
SEARCH_BUDGET = 15        # secondes au total pour une recherche magasin (robots.txt, délai, page)
DOMAIN_DELAY = (3.0, 5.0) # secondes entre deux requêtes vers un même domaine, tirées au hasard (D10)
COMPARE_BUDGET = 30       # secondes au total pour comparer les prix d'un tome
NET_SLOTS = threading.BoundedSemaphore(4)  # requêtes simultanées, toutes boutiques et BnF confondues
ROBOTS_TTL = 24 * 3600
ROBOTS_ERROR_TTL = 600
MAX_REDIRECTS = 3         # redirections suivies pour une page (chacune revérifiée)
ALERT_MAX_DAYS = 7        # alerte occasion : au-delà, l'annonce n'est plus un motif d'alerte
ERROR_TTL_DAYS = 1        # erreur réseau : nouvel essai le lendemain
BOOK_TTL_DAYS = 30
SEARCH_RESULTS = 5
MAX_REFRESH = 50
GOOGLEBOOKS_URL = "https://www.googleapis.com/books/v1/volumes"
EXCLUDED_HOSTS = ("mangacollec.com",)     # jamais une source de prix
LINK_ONLY_HOSTS = ("google.",)            # pages Google : lien pour l'utilisateur, jamais lues
STATUSES = ("ok", "introuvable", "refuse", "erreur")


# ---- politesse : délai par domaine et robots.txt -------------------------------------------
class Polite(net.Throttle):
    """Délai entre deux requêtes vers un même hôte, et cache des robots.txt."""

    def __init__(self, delay=DOMAIN_DELAY, **kwargs):
        super().__init__(delay, **kwargs)
        self._robots = {}


POLITE = Polite()


def _host(url):
    return urllib.parse.urlparse(url).netloc.lower()


def excluded(url_or_shop):
    url = url_or_shop.get("url", "") if isinstance(url_or_shop, dict) else url_or_shop
    host = (urllib.parse.urlparse(url).hostname or "").rstrip(".")  # sans le port, qui ferait passer l'hôte pour un autre
    shop_id = url_or_shop.get("id") if isinstance(url_or_shop, dict) else None
    return shop_id == "mangacollec" or any(host == h or host.endswith("." + h) for h in EXCLUDED_HOSTS)


def link_only(url):
    host = _host(url)
    return any(h in host for h in LINK_ONLY_HOSTS)


class Robots:
    """robots.txt selon la RFC 9309 : groupes par User-agent (jeton produit, sans casse ; sinon « * »),
    jokers `*` et `$`, règle la plus longue gagnante, Allow en cas d'égalité.
    (urllib.robotparser ignore les jokers : « Disallow: /*?q= » y passerait pour autorisé.)
    `everything` : True = tout autorisé (pas de robots.txt), False = tout refusé (401/403)."""

    def __init__(self, text="", everything=None):
        self.everything = everything
        self.groups = []          # [(agents, [(allow, motif)])]
        agents, rules, in_rules = [], [], False
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (x.strip() for x in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if in_rules:      # un User-agent après des règles ouvre un nouveau groupe
                    self.groups.append((agents, rules))
                    agents, rules, in_rules = [], [], False
                agents.append(value.lower())
            elif key in ("allow", "disallow"):
                in_rules = True
                if value:         # « Disallow: » vide = aucune restriction
                    rules.append((key == "allow", value))
            else:                 # Sitemap, Crawl-delay… : ferment la liste des agents
                in_rules = in_rules or bool(agents)
        if agents:
            self.groups.append((agents, rules))

    def _rules(self, user_agent):
        product = user_agent.split("/")[0].strip().lower()
        found = [r for agents, r in self.groups if product in agents]
        if not found:
            found = [r for agents, r in self.groups if "*" in agents]
        return [rule for group in found for rule in group]

    @staticmethod
    def _match(pattern, path):
        regex = "".join(".*" if ch == "*" else ("$" if ch == "$" and i == len(pattern) - 1 else re.escape(ch))
                        for i, ch in enumerate(pattern))
        return re.match(regex, path) is not None

    def can_fetch(self, user_agent, url):
        if self.everything is not None:
            return self.everything
        parsed = urllib.parse.urlparse(url)
        path = (parsed.path or "/") + (("?" + parsed.query) if parsed.query else "")
        best = None
        for allow, pattern in self._rules(user_agent):
            if self._match(pattern, path):
                key = (len(pattern), allow)
                if best is None or key > best:
                    best = key
        return True if best is None else best[1]


_PAGE_OPENER = net.public_opener(net.NoRedirect)
_ROBOTS_OPENER = net.public_opener(net.PublicRedirect)


def _network(request, timeout, redirects=False):
    """Seule sortie réseau des relevés boutiques (remplacée dans les tests) : sans redirection
    automatique pour une page, redirections publiques suivies pour robots.txt."""
    return (_ROBOTS_OPENER if redirects else _PAGE_OPENER)(request, timeout=timeout)


def _robots_open(request, timeout):
    return _network(request, timeout, True)


def _page_open(request, timeout):
    return _network(request, timeout, False)


def robots_allows(url, user_agent, opener=None, polite=None, timeout=TIMEOUT):
    """True/False selon robots.txt ; None si robots.txt est illisible (on ne lit pas la page)."""
    polite = polite or POLITE
    parsed = urllib.parse.urlparse(url)
    root = f"{parsed.scheme}://{parsed.netloc.lower()}"
    cached = polite._robots.get(root)
    if cached and cached[0] > polite.clock():
        parser = cached[1]
    else:
        polite.wait(parsed.netloc.lower())
        request = urllib.request.Request(root + "/robots.txt", headers={"User-Agent": user_agent, "Accept": "text/plain"})
        try:
            with NET_SLOTS, (opener or _robots_open)(request, timeout=timeout) as response:
                parser = Robots(response.read(512_000).decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                parser = Robots(everything=False)   # accès refusé au robots.txt : rien n'est autorisé
            elif 400 <= error.code < 500:
                parser = Robots(everything=True)    # pas de robots.txt : pas de restriction déclarée
            else:
                parser = None
        except (urllib.error.URLError, TimeoutError, OSError):
            parser = None
        polite._robots[root] = (polite.clock() + (ROBOTS_TTL if parser else ROBOTS_ERROR_TTL), parser)
    if parser is None:
        return None
    return parser.can_fetch(user_agent, url)


def own_ports():
    """(hôte, port) inhabituels que l'administrateur a écrits dans ses boutiques ; aucun dans les collections des autres."""
    if not registry.owned_by_admin(db.COLLECTION.get()):
        return set()
    with db.session() as connection:
        shop_list = db.get_setting(connection, "shops") or []
    return {net.odd_port(s[k]) for s in shop_list for k in ("url", "buy_url", "search_url") if s.get(k)} - {None}


def _refusal(url, opener):
    if net.port_of(url) is None:
        return "Adresse illisible."
    if excluded(url):
        return "Source exclue des relevés de prix."
    if link_only(url):
        return "Page de résultats Google : lien seulement (conditions d'utilisation)."
    if opener is None and not public_url(url):   # opener fourni = tests, aucun réseau réel
        return "Adresse non publique : lecture refusée."
    if net.odd_port(url) and net.odd_port(url) not in own_ports():
        return "Port inhabituel : seul un administrateur peut régler une telle boutique."
    return None


def polite_get(url, browser_ua=False, opener=None, polite=None, timeout=TIMEOUT):
    """{status: ok|refuse|erreur, page, url, detail} — robots.txt puis délai puis page.

    Redirections suivies à la main (MAX_REDIRECTS au plus) : chaque étape repasse par l'exclusion,
    la garde SSRF, robots.txt de son hôte et le délai par domaine."""
    polite = polite or POLITE
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        refused = _refusal(current, opener)
        if refused:
            return {"status": "refuse", "page": "", "url": current, "detail": refused}
        allowed = robots_allows(current, config.USER_AGENT, opener, polite, timeout)
        if allowed is None:
            return {"status": "erreur", "page": "", "url": current, "detail": "robots.txt illisible : page non lue."}
        if not allowed:
            return {"status": "refuse", "page": "", "url": current, "detail": "Refusé par robots.txt."}
        polite.wait(_host(current))
        with NET_SLOTS:
            status, page, final = shops._fetch(current, browser_ua, opener or _page_open, timeout=timeout)
        if status == "redirect":
            try:
                target = urllib.parse.urljoin(current, page)
            except ValueError:
                target = ""
            problem = net.redirect_problem(current, target)
            if problem:
                return {"status": "refuse", "page": "", "url": current, "detail": problem}
            current = target
            continue
        if status == "ok":
            return {"status": "ok", "page": page, "url": final, "detail": None}
        if status == "bloque":
            return {"status": "refuse", "page": "", "url": current, "detail": "Accès refusé par le site (anti-robot ou 401/403/429/503)."}
        return {"status": "erreur", "page": "", "url": current,
                "detail": "Site injoignable." if status == "injoignable" else f"Réponse {status[5:]}."}
    return {"status": "erreur", "page": "", "url": current, "detail": "Trop de redirections."}


def normalize_status(status):
    """Statuts historiques de `prices` (bloque, http_XXX, injoignable) vers le vocabulaire commun."""
    if status in STATUSES:
        return status
    if status in ("bloque", "robots"):
        return "refuse"
    if status in ("aucun",):
        return "introuvable"
    return "erreur"


# ---- relevé d'un tome dans les boutiques ----------------------------------------------------
def price_shops(shop_list):
    """Boutiques retenues pour la valeur : prix neuf, hors MangaCollec."""
    return [s for s in shop_list if s.get("condition") == "neuf" and not excluded(s)]


def scanned_shops(shop_list, used=True):
    """Boutiques relevées (« auto ») ; `used` faux = neuf seulement (relevé d'une série entière).
    eBay n'en fait partie qu'avec sa clé d'API : sinon, simple lien."""
    return [s for s in shop_list if s.get("auto") and not excluded(s) and (used or s.get("condition") == "neuf")
            and (s.get("preview") != "ebay" or ebay.ready())]


def _pick(products, page, isbn, number):
    """Produit retenu sur la page : exactement le bon livre, sinon rien (pas de prix approximatif)."""
    priced = [p for p in products if p.get("price")]
    if isbn:
        exact = [p for p in priced if (p.get("isbn") or "").upper() in (isbn.upper(), (shops.isbn10_of(isbn) or "").upper())
                 or shops.relevant(p, isbn=isbn)]
        if exact:
            return min(exact, key=lambda p: p["price"])
        if len(priced) == 1 and not priced[0].get("isbn"):
            return priced[0]   # recherche par ISBN redirigée vers la fiche du livre
        if not products:
            offers = {price for price, _ in shops.parse_offers(page)}
            if len(offers) == 1:
                return {"price": offers.pop(), "in_stock": None, "url": None}
        return None
    matching = [p for p in priced if number is not None and shops.relevant(p, number=number)]
    return matching[0] if len(matching) == 1 else None


def _read_shop(link, volume, get):
    """(offres, refus) d'une boutique : une offre par état, la meilleure. `refus` = réponse sans page."""
    isbn, preview = volume.get("isbn"), link.get("preview")
    if preview == "ebay":
        return ebay.offers(volume)
    if preview in ("fnac", "abebooks") and not isbn:
        return [], None
    got = get(link["url"])
    if got["status"] != "ok":
        return [], got
    page, url = got["page"], got["url"]
    if preview == "fnac":
        found = shops.parse_fnac(page, url, isbn)   # recherche redirigée vers la fiche
        product = None if found else shops.fnac_product_link(page)
        if product:
            got = get(product)
            if got["status"] != "ok":
                return [], got
            found = shops.parse_fnac(got["page"], got["url"], isbn)
        return found, None
    if preview == "abebooks":
        return shops.parse_abebooks(page, url, isbn), None
    if preview == "vinted":
        exact = [p for p in shops.parse_vinted(page, limit=200) if p["price"] and shops.listing_matches(
            p["title"], volume.get("series"), volume.get("number"), volume.get("edition"))]
        if not exact:
            return [], None
        best = min(exact, key=lambda p: p["total"] or p["price"])
        return [{"condition": "occasion", "price": best["price"], "total": best["total"], "url": best["url"], "in_stock": 1,
                 "marketplace": 1, "offers": len(exact), "detail": "Annonce reconnue à son titre : à vérifier."}], None
    products = shops.parse_products(page, url)
    best = _pick(products, page, isbn, volume.get("number"))
    if best:
        return [{"condition": link.get("condition") or "neuf", "price": best["price"], "url": best.get("url") or url,
                 "in_stock": best.get("in_stock"), "seller": best.get("seller"), "offers": best.get("offers") or 1}], None
    if not products and shops._BLOCKED.search(page[:20000]):
        return [], {"status": "refuse", "detail": "Défi anti-robot : ouvrir le lien."}
    return [], None


OFFER_FIELDS = ("shipping", "total", "seller", "offers", "marketplace", "detail")


def _item(link, **values):
    return {"shop": link["id"], "name": link["name"], "condition": link.get("condition") or "neuf", "status": "erreur",
            "price": None, "url": link["url"], "in_stock": None, "checked_at": timeutil.now_iso(), "cached": False,
            **dict.fromkeys(OFFER_FIELDS), **values}


# Boutiques lues sous le seul nom de MangaTrack : la FNAC refuse un robot qui se dit aussi navigateur et
# accepte celui qui s'annonce (essais du 26/12/2026). Un refus reste un refus : jamais de second essai.
OWN_NAME = {"fnac"}


def scan_shop(link, volume, opener=None, polite=None, timeout=TIMEOUT):
    """Relevés d'une boutique pour un tome (un par état trouvé, sinon un seul sans prix) ; ne lève jamais d'exception."""
    own_name = link.get("preview") in OWN_NAME
    token = shops.VISITOR.set(None if own_name else shops.VISITOR.get())
    try:
        browser_ua = bool(link.get("browser_ua")) and not own_name
        found, refusal = _read_shop(link, volume, lambda url: polite_get(url, browser_ua, opener, polite, timeout))
        if refusal:
            return [_item(link, status=refusal["status"], detail=refusal["detail"])]
        return [_item(link, status="ok", **offer) for offer in found] or [_item(link, status="introuvable")]
    except Exception as error:  # noqa: BLE001 - un relevé ne doit jamais casser la tâche
        log.warning("Relevé %s en échec : %s", link.get("id"), error)
        return [_item(link, detail="Erreur de lecture de la page.")]
    finally:
        shops.VISITOR.reset(token)


def _cached_shop_rows(connection, volume_id):
    rows = {}
    for r in connection.execute("SELECT * FROM prices WHERE volume_id=?", (volume_id,)):
        rows.setdefault(r["shop"], []).append(dict(r))
    return rows


def _last_try(rows):
    """(date, statut) du dernier essai d'une boutique, réussi ou non, tous états confondus."""
    return max((((r["tried_at"], r["tried_status"]) if r["tried_at"] else (r["fetched_at"], r["status"]))
                for r in rows or [] if r["fetched_at"]), default=(None, None))


def _fresh(rows, now, days, force=False):
    """Boutique à ne pas relire : dernier essai de moins de `days` jours. Une erreur réseau se retente le
    lendemain, ou tout de suite si l'utilisateur le demande (`force`)."""
    at, status = _last_try(rows)
    if not at:
        return False
    if normalize_status(status) == "erreur":
        return not force and at >= (now - timedelta(days=ERROR_TTL_DAYS)).isoformat()
    return at >= (now - timedelta(days=days)).isoformat()


def refresh_state(volume, shop_list, book):
    """Ce qu'un relevé relirait : {due, possible, next_at, hours, shops[]}. `due` : prix absents ou périmés (relevé
    lancé à l'ouverture) ; `possible` : y compris une boutique en erreur ; `next_at` : première péremption."""
    now = timeutil.now()
    with db.session() as connection:
        cached = _cached_shop_rows(connection, volume["id"])
        days = db.get_setting(connection, "price_cache_days")
    links = shops.links(volume, scanned_shops(shop_list)) if connectors.is_enabled("shops") else []
    due = [link["id"] for link in links if not _fresh(cached.get(link["id"]), now, days)]
    retry = [link["id"] for link in links if not _fresh(cached.get(link["id"]), now, days, force=True)]
    book_due = bool(volume["isbn"]) and connectors.is_enabled("googlebooks") and not _book_fresh(book.get("status"), book.get("checked_at"))
    tries = [_last_try(cached.get(link["id"]))[0] for link in links if link["id"] not in retry]
    next_at = (datetime.fromisoformat(min(tries)) + timedelta(days=days)).isoformat() if tries else None
    return {"due": bool(due), "possible": bool(retry) or book_due, "next_at": next_at, "hours": days * 24, "shops": retry}


def _row_view(link, row):
    return _item(link, condition=row["condition"], status=normalize_status(row["status"]), price=row["price"],
                 url=row["url"] or link["url"], in_stock=row["in_stock"], checked_at=row["fetched_at"], cached=True,
                 tried_at=row["tried_at"], **{k: row[k] for k in OFFER_FIELDS})


def _store_shop(connection, volume_id, item):
    """Écrit le relevé. Un échec n'efface jamais un prix relevé avec succès : il reste daté, et `detail`
    dit que le dernier essai a échoué. Une annonce d'occasion disparue, elle, n'est plus proposée."""
    condition = item.get("condition") or "neuf"
    previous = connection.execute("SELECT status FROM prices WHERE volume_id=? AND shop=? AND condition=?",
                                  (volume_id, item["shop"], condition)).fetchone()
    gone = item["status"] == "introuvable" and condition == "occasion"
    if item["status"] != "ok" and previous is not None and previous["status"] == "ok" and not gone:
        connection.execute("UPDATE prices SET detail=?, tried_at=?, tried_status=? WHERE volume_id=? AND shop=? AND condition=?",
                           (f"Dernier essai le {item['checked_at'][:10]} : {item.get('detail') or 'aucun résultat.'}",
                            item["checked_at"], item["status"], volume_id, item["shop"], condition))
        return
    connection.execute("INSERT OR REPLACE INTO prices(volume_id, shop, condition, price, in_stock, url, status, "
                       "fetched_at, source, shipping, total, seller, offers, marketplace, detail) "
                       "VALUES(?,?,?,?,?,?,?,?,'releve',?,?,?,?,?,?)",
                       (volume_id, item["shop"], condition, item["price"], item["in_stock"], item["url"], item["status"],
                        item["checked_at"], *(item.get(k) for k in OFFER_FIELDS)))
    if item["status"] == "ok" and item["price"]:
        connection.execute("INSERT INTO price_history VALUES(?,?,?,?,?,?)",
                           (volume_id, item["shop"], condition, item["price"], item["in_stock"], item["checked_at"]))


def _store_scan(volume_id, items):
    """Enregistre le relevé d'une boutique ; l'autre état, s'il n'est plus proposé, est retiré."""
    with db.session() as connection:
        for item in items:
            _store_shop(connection, volume_id, item)
        if items[0]["status"] in ("ok", "introuvable"):
            seen = {item["condition"] for item in items}
            for row in connection.execute("SELECT condition FROM prices WHERE volume_id=? AND shop=?",
                                          (volume_id, items[0]["shop"])).fetchall():
                if row["condition"] == "occasion" and "occasion" not in seen:
                    _store_shop(connection, volume_id, {**items[0], "condition": "occasion", "status": "introuvable",
                                                        "price": None, **dict.fromkeys(OFFER_FIELDS)})


def shop_prices(volume, shop_list, refresh=False, opener=None, polite=None, used=True, budget=COMPARE_BUDGET):
    """Relevés par boutique d'un tome : cache en base, réseau seulement si connecteur actif.

    `refresh` : None = jamais de réseau ; False = réseau pour les relevés absents ou périmés ;
    True = pareil, et les boutiques en erreur sont retentées tout de suite. Chaque boutique est enregistrée dès
    qu'elle a répondu (affichage progressif) ; au-delà de `budget` secondes, elle est en erreur."""
    links = shops.links(volume, scanned_shops(shop_list, used))
    now = timeutil.now()
    with db.session() as connection:
        cached = _cached_shop_rows(connection, volume["id"])
        days = db.get_setting(connection, "price_cache_days")
    enabled = connectors.is_enabled("shops")
    results, todo = [], []
    for link in links:
        rows = cached.get(link["id"]) or []
        if refresh is None or not enabled or _fresh(rows, now, days, force=refresh):
            main = link.get("condition") or "neuf"
            rows = [r for r in rows if r["condition"] == main or r["status"] == "ok"]
            results.extend(_row_view(link, r) for r in rows)
            if not rows:
                results.append(_item(link, status="non_releve" if enabled else "desactive", checked_at=None))
        else:
            todo.append(link)
    if todo:
        pool = ThreadPoolExecutor(max_workers=min(6, len(todo)))
        futures = {pool.submit(shops.bound(scan_shop), link, volume, opener, polite): link for link in todo}
        fresh = {}
        try:
            for future in as_completed(futures, timeout=budget):
                fresh[futures[future]["id"]] = future.result()
                _store_scan(volume["id"], future.result())
        except FuturesTimeout:
            for link in todo:
                if link["id"] not in fresh:
                    fresh[link["id"]] = [_item(link, detail="Délai dépassé.")]
                    _store_scan(volume["id"], fresh[link["id"]])
        pool.shutdown(wait=False, cancel_futures=True)
        items = [item for found in fresh.values() for item in found]
        ok = any(item["status"] in ("ok", "introuvable") for item in items)
        connectors.report("shops", ok, None if ok else "Aucune boutique n'a répondu (refus ou erreur).")
        results.extend(items)
    order = {link["id"]: i for i, link in enumerate(links)}
    main = {link["id"]: link.get("condition") or "neuf" for link in links}
    return sorted(results, key=lambda r: (order.get(r["shop"], 99), r["condition"] != main.get(r["shop"])))


# ---- Google Books (API publique officielle) --------------------------------------------------
_TAGS = re.compile(r"<[^>]+>")


def _summary(text, limit=320):
    text = re.sub(r"\s+", " ", html_lib.unescape(_TAGS.sub(" ", text or ""))).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def parse_googlebooks(data):
    """(statut, fiche) depuis la réponse de l'API ; prix retenu seulement en euros (listPrice d'abord)."""
    items = data.get("items") or []
    if not items:
        return "introuvable", None
    item = items[0]
    info, sale = item.get("volumeInfo") or {}, item.get("saleInfo") or {}
    price = currency = kind = None
    for key in ("listPrice", "retailPrice"):
        offer = sale.get(key) or {}
        if offer.get("currencyCode") == "EUR" and offer.get("amount"):
            price, currency, kind = round(float(offer["amount"]), 2), "EUR", key
            break
    card = {"title": " ".join(p for p in (info.get("title"), info.get("subtitle")) if p) or None,
            "publisher": info.get("publisher"), "published": info.get("publishedDate"),
            "description": _summary(info.get("description")) or None, "pages": info.get("pageCount"),
            "price": price, "currency": currency, "price_kind": kind,
            "url": info.get("canonicalVolumeLink") or info.get("infoLink"), "source": "googlebooks"}
    return "ok", card


def fetch_googlebooks(isbn, opener=None, timeout=TIMEOUT):
    """{status, card, detail} ; appelée seulement connecteur actif. La clé n'apparaît jamais dans le retour."""
    params = {"q": f"isbn:{isbn}", "country": "FR", "maxResults": 1}
    key = runtime.google_books_key()
    if key:
        params["key"] = key
    request = urllib.request.Request(GOOGLEBOOKS_URL + "?" + urllib.parse.urlencode(params),
                                     headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"})
    try:
        data = net.read_json(request, opener, timeout)
    except net.NetError as error:
        if error.code is None:
            return {"status": "erreur", "card": None, "detail": "Google Books injoignable."}
        status = "refuse" if error.code in (401, 403, 429) else "erreur"
        detail = "Quota Google Books atteint (429) : réessayer plus tard ou saisir une clé (Paramètres › Services connectés)." \
            if error.code == 429 else f"Google Books HTTP {error.code}."
        return {"status": status, "card": None, "detail": detail}
    status, card = parse_googlebooks(data)
    return {"status": status, "card": card, "detail": None}


def _book_fresh(status, at):
    days = BOOK_TTL_DAYS if status in ("ok", "introuvable") else ERROR_TTL_DAYS
    return bool(at) and at >= (timeutil.now() - timedelta(days=days)).isoformat()


def googlebooks(isbn, refresh=False, opener=None):
    """Fiche Google Books d'un ISBN depuis le cache (`book_info`), rafraîchie si demandé.

    `refresh` : None = jamais de réseau ; False = réseau si absente ou périmée ; True = toujours."""
    if not isbn:
        return {"status": "introuvable", "detail": "Tome sans ISBN.", "checked_at": None, "cached": False}
    with db.session() as connection:
        row = connection.execute("SELECT * FROM book_info WHERE isbn=?", (isbn,)).fetchone()
    enabled = connectors.is_enabled("googlebooks")
    if refresh is None or not enabled or (refresh is False and row and _book_fresh(row["status"], row["fetched_at"])):
        if row:
            return {**(json.loads(row["payload"]) if row["payload"] else {}), "status": row["status"],
                    "checked_at": row["fetched_at"], "cached": True}
        return {"status": "desactive" if not enabled else "non_releve", "checked_at": None, "cached": False}
    found = fetch_googlebooks(isbn, opener)
    connectors.report("googlebooks", found["status"] in ("ok", "introuvable"), found["detail"])
    now = timeutil.now_iso()
    card = found["card"] or {}
    with db.session() as connection:
        if found["status"] in ("ok", "introuvable") or row is None or row["status"] != "ok":
            connection.execute("INSERT OR REPLACE INTO book_info(isbn, source, status, price, currency, payload, fetched_at) "
                               "VALUES(?,?,?,?,?,?,?)",
                               (isbn, "googlebooks", found["status"], card.get("price"), card.get("currency"),
                                json.dumps(card, ensure_ascii=False) if card else None, now))
    return {**card, "status": found["status"], "detail": found["detail"], "checked_at": now, "cached": False}


# ---- rafraîchissement borné (tâche de fond) ---------------------------------------------------
_job = jobs.Job("price-refresh", "Un relevé de prix est déjà en cours.", total=0, done=0, ok=0, errors=0)


def _volume(cat, volume_id):
    volume = cat.volumes.get(volume_id)
    if not volume or volume["edition_id"] not in cat.editions:
        return None
    edition = cat.editions[volume["edition_id"]]
    series = cat.series.get(edition["series_id"], {})
    return {"id": volume_id, "isbn": volume.get("isbn"), "number": volume.get("number"), "series": series.get("title") or "",
            "edition": edition.get("title"), "asin": volume.get("asin")}


def refresh_volumes(volume_ids, force=False, opener=None, polite=None, progress=None, used=False):
    """Relève boutiques et Google Books pour ≤ 50 tomes (cache réutilisé : jamais une boutique lue depuis moins de
    `price_cache_days` ; `force` retente seulement celles en erreur).

    Le prix éditeur BnF n'en fait pas partie : source de base, il est relevé seul chaque jour
    par le planificateur (bnf.start). `used` : lit aussi les boutiques d'occasion (un seul tome)."""
    volume_ids = list(dict.fromkeys(volume_ids))[:MAX_REFRESH]
    with db.session() as connection:
        cat = catalog_module.Catalog(connection)
        shop_list = cat.settings["shops"]
        targets = [v for v in (_volume(cat, vid) for vid in volume_ids) if v]
    summary = {"total": len(targets), "ok": 0, "errors": 0}
    for volume in targets:
        rows = shop_prices(volume, shop_list, refresh=bool(force), opener=opener, polite=polite, used=used)
        book = googlebooks(volume["isbn"], opener=opener)
        if any(r["status"] == "ok" for r in rows) or book.get("status") == "ok":
            summary["ok"] += 1
        if rows and all(r["status"] in ("erreur", "refuse") for r in rows) and book.get("status") in ("erreur", "refuse"):
            summary["errors"] += 1
        if progress:
            progress(summary)
    with db.session() as connection:
        hits = target_hits(connection, [v["id"] for v in targets])
    notify.notify_targets(hits)
    return summary


def used_targets(connection, cat=None):
    """Seuils d'alerte occasion {volume_id: montant} : celui du tome (« à acheter »), sinon celui de la série en
    envie, valable pour chacun de ses tomes parus tant qu'aucun n'est possédé."""
    found = {}
    series = {r["series_id"]: r["used_target"] for r in connection.execute(
        "SELECT series_id, used_target FROM series_personal WHERE used_target IS NOT NULL")}
    if series:
        from .wishlist import editions_for  # import local : wishlist dépend de valuation, qui dépend de ce module
        cat = cat or catalog_module.Catalog(connection)
        today = timeutil.today()
        for series_id, target in series.items():
            if series_id not in cat.series or cat.owned_by_series.get(series_id):
                continue
            for edition in editions_for(cat, series_id):
                found.update({v["id"]: target for v in cat.volumes_by_edition.get(edition["id"], [])
                              if not v["not_sold"] and v["release_date"] and v["release_date"] <= today})
    found.update({r["ref_id"]: r["target_price"] for r in connection.execute(
        "SELECT ref_id, target_price FROM todos WHERE kind='volume' AND status='a_acheter' AND target_price IS NOT NULL")})
    return found


def best_offers(connection, volume_ids=None):
    """« À partir de » : {volume_id: {neuf: offre, occasion: offre}}, la moins chère de chaque état parmi les prix
    gardés en base, quel que soit leur âge (la date est affichée). Prix comparé : total avec les frais quand le site les annonce. Aucun réseau."""
    names = {shop["id"]: shop["name"] for shop in db.get_setting(connection, "shops")}
    found = {}
    for row in connection.execute(
            """SELECT volume_id, shop, condition, COALESCE(total, price) AS amount, url, offers, fetched_at FROM prices
               WHERE status='ok' AND price > 0 AND COALESCE(in_stock, 1) <> 0 ORDER BY amount"""):
        if row["shop"] in names and (volume_ids is None or row["volume_id"] in volume_ids):
            found.setdefault(row["volume_id"], {}).setdefault(row["condition"], {
                "price": row["amount"], "shop": row["shop"], "name": names[row["shop"]], "url": row["url"],
                "offers": row["offers"], "checked_at": row["fetched_at"]})
    return found


def target_hits(connection, volume_ids=None):
    """Tomes dont une offre **d'occasion** relevée depuis moins de 7 jours atteint le seuil d'alerte :
    {volume_id: {target, price, shop, name, condition, url, checked_at}}. Le neuf n'alerte pas : son prix est fixe."""
    targets = used_targets(connection)
    if volume_ids is not None:
        targets = {k: v for k, v in targets.items() if k in set(volume_ids)}
    since = (timeutil.now() - timedelta(days=ALERT_MAX_DAYS)).isoformat()
    hits = {}
    for volume_id, offers in (best_offers(connection, targets) if targets else {}).items():
        offer = offers.get("occasion")
        if offer and offer["checked_at"] >= since and offer["price"] <= targets[volume_id]:
            hits[volume_id] = {"target": targets[volume_id], "condition": "occasion",
                               **{k: offer[k] for k in ("price", "shop", "name", "url", "checked_at")}}
    return hits


def start_refresh(volume_ids, force=False):
    """Relevé de plusieurs tomes (série) ; RuntimeError si un tel relevé tourne déjà."""
    done = itertools.count(1)

    def progress(summary):
        _job.update(done=next(done), ok=summary["ok"], errors=summary["errors"])

    # En-têtes du visiteur emportés dans le fil de la tâche.
    return _job.start(shops.bound(lambda: refresh_volumes(volume_ids, force, progress=progress)), total=len(volume_ids))


def job_status():
    return _job.status()


_compare = db.PerCollection()   # tome → tâche « Comparer les prix » : deux tomes se comparent en même temps


def start_compare(volume_id):
    """« Comparer les prix » d'un tome, occasion comprise ; RuntimeError si ce tome est déjà en cours."""
    for key in [k for k, job in _compare.items() if k != volume_id and not job.status()["running"]]:
        _compare.pop(key, None)
    job = _compare.setdefault(volume_id, jobs.Job("price-compare", "Les prix de ce tome sont déjà en cours de relevé.", total=1))
    return job.start(shops.bound(lambda: refresh_volumes([volume_id], force=True, used=True)))


def compare_status(volume_id):
    """{running, started_at, finished_at, error} de la comparaison d'un tome."""
    job = _compare.get(volume_id)
    return job.status() if job else {"running": False, "started_at": None, "finished_at": None, "error": None}


# ---- mode magasin : recherche directe dans les boutiques ---------------------------------------
def search_shops(shop_list, wanted=None):
    """Boutiques interrogeables en direct : `search_url` renseignée, hors MangaCollec et Google."""
    found = []
    for shop in shop_list:
        url = shop.get("search_url") or ""
        if not url or excluded(shop) or excluded(url) or link_only(url):
            continue
        if wanted and shop["id"] not in wanted:
            continue
        found.append(shop)
    return found


def _search_url(template, terms):
    return template.replace("{isbn}", urllib.parse.quote(terms)).replace("{query}", urllib.parse.quote_plus(terms))


def _search_one(shop, url, isbn, opener, polite):
    base = {"shop": shop["id"], "name": shop["name"], "condition": shop.get("condition"), "url_recherche": url,
            "results": [], "checked_at": timeutil.now_iso(), "detail": None, "cached": False}
    got = polite_get(url, shop.get("browser_ua"), opener, polite, SEARCH_TIMEOUT)
    if got["status"] != "ok":
        return {**base, "status": got["status"], "detail": got["detail"]}
    if shop.get("preview") == "vinted":
        products = shops.parse_vinted(got["page"])
    else:
        products = shops.parse_products(got["page"], got["url"])
    if isbn:  # recherche par ISBN : le bon livre d'abord
        products.sort(key=lambda p: not shops.relevant(p, isbn=isbn) and (p.get("isbn") or "") != isbn)
    results = [{"title": p["title"], "price": p["price"], "url": p["url"], "image": p.get("image"),
                "in_stock": p.get("in_stock"), "isbn": p.get("isbn"), "condition": p.get("condition"),
                # Recherche par ISBN : `match` dit si c'est exactement ce livre (filtre du comparateur).
                "match": (shops.relevant(p, isbn=isbn) or (p.get("isbn") or "").upper() == isbn.upper()) if isbn else None}
               for p in products[:SEARCH_RESULTS]]
    if not results and shops._BLOCKED.search(got["page"][:20000]):
        return {**base, "status": "refuse", "detail": "Défi anti-robot : ouvrir le lien."}
    return {**base, "status": "ok" if results else "introuvable", "results": results}


def search(q="", isbn=None, wanted=None, opener=None, polite=None, budget=SEARCH_BUDGET, refresh=False):
    """Recherche directe (mode magasin, comparateur), aussi pour un titre hors collection.

    Requêtes en parallèle bornée, ≤ `budget` secondes au total ; cache par URL (`shop_cache`) pendant
    `price_cache_days`, puis gardé en secours si la boutique ne répond plus ; ignoré si `refresh` (le délai par domaine et robots.txt s'appliquent toujours)."""
    isbn = re.sub(r"[^0-9Xx]", "", isbn or "") or None
    terms = isbn or (q or "").strip()
    if not terms:
        raise ValueError("Saisir un titre ou un ISBN.")
    with db.session() as connection:
        shop_list = search_shops(db.get_setting(connection, "shops"), wanted)
        days = db.get_setting(connection, "price_cache_days")
    targets = [(shop, _search_url(shop["search_url"], terms)) for shop in shop_list]
    enabled = connectors.is_enabled("shops")
    limit = (timeutil.now() - timedelta(days=days)).isoformat()
    results, todo, old = {}, [], {}
    with db.session() as connection:
        for shop, url in targets:
            if not enabled:
                results[shop["id"]] = {"shop": shop["id"], "name": shop["name"], "condition": shop.get("condition"),
                                       "url_recherche": url, "results": [], "status": "desactive", "checked_at": None,
                                       "detail": "Connecteur « Boutiques » désactivé : lien seulement.", "cached": False}
                continue
            row = connection.execute("SELECT payload, fetched_at FROM shop_cache WHERE url=?", ("magasin:" + url,)).fetchone()
            if row:
                old[shop["id"]] = json.loads(row["payload"])
            if row and row["fetched_at"] >= limit and not refresh:
                results[shop["id"]] = {**json.loads(row["payload"]), "cached": True}
            else:
                todo.append((shop, url))
    if todo:
        pool = ThreadPoolExecutor(max_workers=min(6, len(todo)))
        futures = {pool.submit(shops.bound(_search_one), shop, url, isbn, opener, polite): (shop, url) for shop, url in todo}
        done, _ = wait(futures, timeout=budget)
        pool.shutdown(wait=False, cancel_futures=True)
        fresh = []
        for future, (shop, url) in futures.items():
            if future in done and future.exception() is None:
                item = future.result()
            else:
                item = {"shop": shop["id"], "name": shop["name"], "condition": shop.get("condition"), "url_recherche": url,
                        "results": [], "status": "erreur", "checked_at": timeutil.now_iso(), "cached": False,
                        "detail": "Délai dépassé." if future not in done else "Erreur de lecture de la page."}
            fresh.append(item)
            kept = old.get(shop["id"])
            if kept and item["status"] not in ("ok", "introuvable"):   # la boutique ne répond plus : anciens résultats, datés
                item = {**kept, "cached": True, "detail": f"Dernier essai sans résultat : {item['detail'] or item['status']}"}
            results[shop["id"]] = item
        with db.session() as connection:
            for item in fresh:
                if item["status"] in ("ok", "introuvable"):
                    connection.execute("INSERT OR REPLACE INTO shop_cache VALUES(?,?,?)",
                                       ("magasin:" + item["url_recherche"], json.dumps(item, ensure_ascii=False),
                                        item["checked_at"]))
        ok = any(item["status"] in ("ok", "introuvable") for item in fresh)
        connectors.report("shops", ok, None if ok else "Recherche magasin : aucune boutique n'a répondu.")
    return {"query": q, "isbn": isbn, "terms": terms, "results": [results[shop["id"]] for shop, _ in targets]}
