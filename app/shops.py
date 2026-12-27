"""Boutiques : liens de recherche et lecture des pages produit (schema.org, cartes Vinted).

Le réseau passe uniquement par app/pricing.py (robots.txt RFC 9309, délai par domaine,
redirections revérifiées, garde SSRF). Rien n'est contourné : une page bloquée (403/429/503, captcha) est signalée et le lien
direct reste proposé. Formats lus :
- « jsonld » : données produit standard schema.org (Product/Offer, ItemList), microdonnées ;
- « vinted » : cartes d'annonces rendues côté serveur (image, titre, état, prix) ;
- « fnac » : page de recherche (lien du premier livre papier) puis fiche (EAN, prix, vendeur, autres offres) ;
- « abebooks » : page d'un ISBN (offres neuves et d'occasion, port compris).

En-têtes envoyés (décision D10, 26/12/2026) : quand l'utilisateur lance lui-même un relevé ou un
aperçu, le User-Agent et la langue de son navigateur (ordinateur ou téléphone ; `VISITOR`, posé par
le middleware de main.py), **suivis de « MangaTrack/version »** : le site sait toujours qui lit la
page (exception : la FNAC, lue sous le seul nom de MangaTrack, `pricing.OWN_NAME`). Jamais ses cookies ni aucune donnée de session. Sans visiteur (tâches planifiées),
l'application s'annonce avec son propre User-Agent, ou un User-Agent de navigateur générique, lui
aussi signé, si l'option « browser_ua » de la boutique est cochée. robots.txt est toujours lu et
appliqué avec l'identité « MangaTrack », et un refus (403, défi anti-robot) n'est jamais réessayé
autrement.
"""
import contextvars
import html as html_lib
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import config

VISITOR = contextvars.ContextVar("mangatrack_visitor_headers", default=None)
_HEADER_OK = re.compile(r"^[\x20-\x7e]{1,400}$")


def visitor_headers(user_agent, accept_language=None):
    """En-têtes transmissibles du navigateur de l'utilisateur ; None si le User-Agent est absent ou invalide."""
    if not user_agent or not _HEADER_OK.match(user_agent):
        return None
    headers = {"User-Agent": user_agent}
    if accept_language and _HEADER_OK.match(accept_language):
        headers["Accept-Language"] = accept_language[:200]
    return headers


def bound(fn):
    """Emporte tout le contexte de l'appelant dans un autre fil (pool, tâche de fond) : en-têtes du visiteur, mais aussi
    collection et lecture seule. Un fil de pool part sinon d'un contexte neuf : collection par défaut, écriture permise.
    À appeler une fois par tâche : deux fils ne peuvent pas partager la même copie."""
    context = contextvars.copy_context()
    return lambda *args, **kwargs: context.run(fn, *args, **kwargs)


def request_headers(browser_ua=False):
    visitor = VISITOR.get()
    headers = {"User-Agent": BROWSER_UA if browser_ua else config.USER_AGENT,
               "Accept": "text/html,application/xhtml+xml", "Accept-Language": "fr-FR,fr;q=0.9"}
    if visitor:
        headers.update(visitor)
    if "mangatrack" not in headers["User-Agent"].lower():
        headers["User-Agent"] += f" MangaTrack/{config.APP_VERSION}"
    return headers


BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
MAX_RESULTS = 12
_JSONLD = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
_ITEMPROP_PRICE = re.compile(r'itemprop=["\']price["\'][^>]*content=["\']([0-9.,]+)', re.I)
_BLOCKED = re.compile(r"captcha|datadome|cf-chl|access denied|robot check", re.I)
_VINTED_CARD = re.compile(
    r'<img[^>]*?src="([^"]+)"[^>]*?alt="([^"]*)"[^>]*?data-testid="product-item-id-(\d+)--image--img"', re.S)
_EUROS = re.compile(r"(\d+(?:[.,]\d+)?)\s*€")


def query_for(volume):
    parts = [volume.get("series") or ""]
    if volume.get("number") is not None:
        parts.append(f"tome {volume['number']}")
    return " ".join(parts).strip()


_ASIN = re.compile(r"^[A-Z0-9]{10}$")


def _buy_url(template, isbn, isbn10, asin):
    """Fiche produit directe, ou None si un identifiant du gabarit manque (la recherche reste proposée).

    {asin} = ASIN connu (MangaCollec le fournit, y compris « B0… » pour les ISBN 979), sinon
    ISBN-10 (ISBN 978 seulement : un ISBN 979 n'a pas d'ISBN-10). Gabarit Amazon enregistré
    avant l'ajout de {asin} (« /dp/{isbn10} ») : l'ASIN y est aussi prioritaire."""
    if not template or not (isbn or asin):
        return None
    if "amazon." in urllib.parse.urlparse(template).netloc:
        template = template.replace("{isbn10}", "{asin}")
    values = {"{asin}": asin or isbn10, "{isbn10}": isbn10, "{isbn}": isbn or None}
    for placeholder, value in values.items():
        if placeholder in template:
            if not value:
                return None
            template = template.replace(placeholder, urllib.parse.quote(value))
    return template


def links(volume, shops):
    isbn = volume.get("isbn") or ""
    query = volume.get("query") or query_for(volume)
    asin = str(volume.get("asin") or "").strip().upper()
    asin = asin if _ASIN.match(asin) else None
    result = []
    isbn10 = isbn10_of(isbn) if len(isbn) == 13 else (isbn if len(isbn) == 10 else None)
    for shop in shops:
        template = shop["url"]
        if not isbn and "{isbn" in template.split("?")[0]:
            continue  # adresse par ISBN seulement (AbeBooks) : aucun lien valable pour ce tome
        if ("{isbn}" in template or "{isbn10}" in template) and not isbn:
            template = template.replace("{isbn10}", "{query}").replace("{isbn}", "{query}")
        url = (template.replace("{isbn10}", urllib.parse.quote(isbn10 or isbn)).replace("{isbn}", urllib.parse.quote(isbn))
               .replace("{query}", urllib.parse.quote_plus(query)))
        # Achat direct : fiche produit (ASIN > ISBN-10 > ISBN) quand la boutique a une adresse stable ;
        # sinon None et le lien de recherche par ISBN (`url`) reste proposé.
        buy_url = _buy_url(shop.get("buy_url") or "", isbn, isbn10, asin)
        result.append({"id": shop["id"], "name": shop["name"], "condition": shop["condition"], "url": url,
                       "buy_url": buy_url, "auto": bool(shop.get("auto")), "preview": shop.get("preview") or "",
                       "browser_ua": bool(shop.get("browser_ua"))})
    return result


CART_MAX = 30  # tomes par lien : l'adresse reste courte et la page de confirmation lisible


def cart_urls(shop, asins):
    """Adresses ouvrant le panier de la boutique avec plusieurs tomes, ou [] si elle n'en propose pas.

    Seul Amazon a une adresse publique pour cela (formulaire « Add to Cart » de son programme partenaires :
    la page demande confirmation avant d'ajouter). Aucun lien public trouvé pour la FNAC, BDfugue ou Cultura
    (12/2026) : leurs tomes s'ouvrent un par un. MangaTrack n'appelle jamais ces adresses, il les affiche."""
    host = urllib.parse.urlparse(shop["url"]).netloc
    if not re.fullmatch(r"www\.amazon\.(fr|com|de|es|it|co\.uk|com\.be)", host):
        return []
    urls = []
    for start in range(0, len(asins), CART_MAX):
        query = {}
        for index, asin in enumerate(asins[start:start + CART_MAX], start=1):
            query[f"ASIN.{index}"], query[f"Quantity.{index}"] = asin, 1
        urls.append(f"https://{host}/gp/aws/cart/add.html?{urllib.parse.urlencode(query)}")
    return urls


def asin_of(volume):
    """ASIN d'un tome : celui du catalogue, sinon son ISBN-10 (identique chez Amazon pour un livre), sinon None."""
    asin = str(volume.get("asin") or "").strip().upper()
    if _ASIN.match(asin):
        return asin
    isbn = volume.get("isbn") or ""
    return isbn10_of(isbn) if len(isbn) == 13 else isbn if len(isbn) == 10 else None


def basket(volumes, shop_list):
    """Panier en ligne : pour chaque boutique de neuf, adresses groupées et tomes à ouvrir un par un."""
    result = []
    for shop in shop_list:
        if shop["condition"] != "neuf":
            continue
        pages, grouped = [], []
        for volume in volumes:
            link = next(iter(links(volume, [shop])), None)
            if link:
                pages.append({"volume_id": volume["id"], "url": link["buy_url"] or link["url"]})
            asin = asin_of(volume)
            if asin:
                grouped.append((volume["id"], asin))
        urls = cart_urls(shop, [asin for _, asin in grouped])
        result.append({"id": shop["id"], "name": shop["name"], "cart_urls": urls,
                       "grouped": [volume_id for volume_id, _ in grouped] if urls else [], "pages": pages})
    # Boutiques à panier groupé d'abord (l'ordre des réglages est gardé ensuite).
    return sorted(result, key=lambda s: not s["cart_urls"])


def _price(value):
    try:
        return round(float(str(value).replace(",", ".").replace(" ", "").strip()), 2)
    except ValueError:
        return None


def _walk(node):
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "itemListElement", "item", "offers", "mainEntity"):
            if key in node:
                yield from _walk(node[key])


def _type(node):
    kind = node.get("@type")
    return " ".join(kind) if isinstance(kind, list) else str(kind or "")


def _jsonld_blocks(page):
    for block in _JSONLD.findall(page):
        try:
            yield json.loads(block.strip())
        except json.JSONDecodeError:
            continue


def _stock(availability):
    availability = str(availability or "")
    return None if not availability else ("InStock" in availability or "PreOrder" in availability)


def parse_offers(page):
    """Retourne [(prix, en_stock)] trouvés dans la page."""
    offers = []
    for data in _jsonld_blocks(page):
        for node in _walk(data):
            if "Offer" not in _type(node):
                continue
            price = _price(node.get("price") or node.get("lowPrice") or "")
            if price is None or price <= 0:
                continue
            offers.append((price, _stock(node.get("availability"))))
    if not offers:
        offers = [(p, None) for p in (_price(v) for v in _ITEMPROP_PRICE.findall(page)) if p]
    return offers


def _image(value):
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl")
    return value if isinstance(value, str) and value.startswith("http") else None


def parse_products(page, page_url):
    """Aperçu générique : produits schema.org (fiche produit ou liste de résultats)."""
    results, seen = [], set()
    for data in _jsonld_blocks(page):
        for node in _walk(data):
            if "Product" not in _type(node) or not node.get("name"):
                continue
            offers = node.get("offers") or {}
            offer = offers[0] if isinstance(offers, list) and offers else offers if isinstance(offers, dict) else {}
            price = _price(offer.get("price") or offer.get("lowPrice") or "")
            count = offer.get("offerCount") or (len(offers) if isinstance(offers, list) else 1)
            seller = offer.get("seller")
            url = node.get("url") or offer.get("url") or page_url
            key = (node["name"], url)
            if key in seen:
                continue
            seen.add(key)
            stock = _stock(offer.get("availability"))
            isbn = re.sub(r"[^0-9Xx]", "", str(node.get("isbn") or node.get("gtin13") or node.get("gtin") or "")) or None
            results.append({"title": html_lib.unescape(str(node["name"])), "price": price, "total": None,
                            "condition": "neuf", "image": _image(node.get("image")), "url": url,
                            "in_stock": None if stock is None else int(stock), "isbn": isbn,
                            "offers": int(count) if str(count).isdigit() else 1,
                            "seller": seller.get("name") if isinstance(seller, dict) else None})
    return results[:MAX_RESULTS]


def parse_vinted(page, limit=MAX_RESULTS):
    """Cartes d'annonces Vinted : alt = « titre, état: X, prix €, prix avec frais € »."""
    results = []
    for image, alt, item_id in _VINTED_CARD.findall(page):
        alt = html_lib.unescape(alt)
        prices = [_price(p) for p in _EUROS.findall(alt)]
        state = re.search(r"état\s*:\s*([^,]+)", alt, re.I)
        title = re.split(r",\s*(?:état|marque|taille)\s*:", alt, maxsplit=1, flags=re.I)[0].strip()
        results.append({"title": title, "price": prices[0] if prices else None,
                        "total": prices[1] if len(prices) > 1 else None,
                        "condition": state.group(1).strip() if state else "occasion",
                        "image": html_lib.unescape(image), "url": f"https://www.vinted.fr/items/{item_id}",
                        "in_stock": 1})
        if len(results) >= limit:
            break
    return results


# ---- FNAC et AbeBooks ---------------------------------------------------------------------------
_FNAC_CARD = re.compile(r'<article[^>]+class="Article-itemGroup')
_FNAC_OTHERS = re.compile(r"(\d+)\s+(neuf|occasion)s?\s+(?:à|dès)\s+(\d+(?:[.,]\d+)?)\s*€")
_ABE_BLOCK = re.compile(r'<div id="book-\d+"')


def fnac_product_link(page):
    """Fiche du premier livre papier d'une page de recherche FNAC ; None si aucun résultat."""
    for card in _FNAC_CARD.split(page)[1:]:
        if 'data-nature="physic"' not in card:
            continue  # version numérique
        product = re.search(r'data-prid="(\d+)"', card)
        link = product and re.search(rf'href="(https://www\.fnac\.com/(?:[\w-]+/)?a{product.group(1)}/[^"#?]*)', card)
        if link:
            return html_lib.unescape(link.group(1))
    return None


def parse_fnac(page, page_url, isbn):
    """Meilleure offre neuve et meilleure offre d'occasion d'une fiche FNAC, seulement si l'EAN est le bon."""
    product = next((p for p in parse_products(page, page_url) if p["isbn"] == isbn), None)
    if not product:
        return []
    summary = re.search(r'data-automation-id="\d+-offers-button-\d+"[^>]*>(.*?)</button>', page, re.S)
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", summary.group(1))) if summary else ""
    others = {kind: (int(count), _price(price)) for count, kind, price in _FNAC_OTHERS.findall(re.sub(r"\s+", " ", text))}
    found = []
    count, lowest = others.get("neuf", (0, None))
    price, seller = product["price"], product["seller"]
    own = bool(price) and (seller or "").upper().startswith("FNAC")
    if price or lowest:
        cheaper = lowest is not None and (not price or lowest < price)
        found.append({"condition": "neuf", "price": lowest if cheaper else price, "in_stock": product["in_stock"],
                      "url": product["url"], "seller": None if cheaper else seller,
                      "marketplace": int(cheaper or not own),
                      # Le résumé « 4 neufs à… » compte l'offre de la fiche quand il part du même prix.
                      "offers": max(1, count if lowest == price or not price else count + 1)})
    count, lowest = others.get("occasion", (0, None))
    if lowest:
        found.append({"condition": "occasion", "price": lowest, "in_stock": 1, "url": product["url"], "seller": None,
                      "marketplace": 1, "offers": count})
    return found


def parse_abebooks(page, page_url, isbn):
    """Meilleure offre (port compris) par état sur la page AbeBooks d'un ISBN."""
    nodes = [node for data in _jsonld_blocks(page) for node in _walk(data)]
    known = {str(n.get("isbn") or "").upper() for n in nodes if "Book" in _type(n)}
    if not known & {isbn.upper(), isbn10_of(isbn)}:
        return []
    listed = {"neuf": [], "occasion": []}
    for block in _ABE_BLOCK.split(page)[1:]:
        data = dict(re.findall(r'data-csa-c-(cost|shipping-cost|item-condition|purchase-currency)="([^"]*)"', block))
        price, shipping = _price(data.get("cost", "")), _price(data.get("shipping-cost", ""))
        if not price or data.get("purchase-currency") != "EUR":
            continue
        seller = re.search(r'navigate="sellerstorefront"[^>]*>([^<]+)', block)
        condition = "occasion" if "occasion" in data.get("item-condition", "") else "neuf"
        listed[condition].append({"price": price, "shipping": shipping, "total": round(price + (shipping or 0), 2),
                                  "seller": html_lib.unescape(seller.group(1)).strip() if seller else None})
    found = []
    for condition, schema in (("neuf", "NewCondition"), ("occasion", "UsedCondition")):
        summary = next((n for n in nodes if "AggregateOffer" in _type(n) and n.get("priceCurrency") == "EUR"
                        and str(n.get("itemCondition") or "").endswith(schema)), {})
        best = min(listed[condition], key=lambda o: o["total"], default=None)
        if not best and _price(summary.get("lowPrice") or ""):
            best = {"price": _price(summary["lowPrice"]), "shipping": None, "total": None, "seller": None}
        if best:
            found.append({**best, "condition": condition, "in_stock": 1, "url": page_url, "marketplace": 1,
                          "offers": max(int(summary.get("offerCount") or 0), len(listed[condition]), 1)})
    return found


# ---- annonces sans ISBN (Vinted) : le titre doit désigner exactement ce tome --------------------
_LOT = re.compile(r"\b(lots?|tomes|mangas|livres|volumes|collection|pack|double)\b|\b\d+\s*(?:a|au|et)\s*\d+\b")
_SPECIAL = re.compile(r"\b(collector|jaquette|exclusi\w*|limitee?|variant\w*|deluxe|luxe|perfect|coffret|leclerc|speciale?|"
                      r"ultimate|kanzenban|integrale|couleurs?|color|master)\b")
_FOREIGN = re.compile(r"\b(anglais|english|japonais|japan\w*|vo|allemand|deutsch|italien|italiano|espagnol|espanol)\b")
_NEUTRAL = {"tome", "t", "vol", "volume", "n", "no", "numero", "manga", "livre", "bd", "edition", "originale", "vf",
            "francais", "francaise", "en", "le", "de", "du", "neuf", "glenat", "kana", "pika", "kurokawa", "panini"}


def _plain(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def listing_matches(title, series, number, edition=None):
    """Vrai si une annonce sans ISBN désigne ce tome : série exacte (ni « Magazine », ni « Super »),
    un seul numéro, pas un lot, pas une autre édition ni une autre langue. Dans le doute : faux."""
    if number is None or number != int(number):
        return False
    text, key = _plain(re.sub(r"\([^)]*\)", " ", title)), _plain(re.sub(r"\([^)]*\)", " ", series))
    place = re.search(rf"(?<!\S){re.escape(key)}(?!\S)", text) if key else None
    if not place:
        return False
    before, after = text[:place.start()], text[place.end():]
    rest = f"{before} | {after}"
    if _LOT.search(rest) or _FOREIGN.search(rest):
        return False
    wanted, found = set(_SPECIAL.findall(_plain(edition))), set(_SPECIAL.findall(rest))
    if (wanted and not wanted & found) or (not wanted and found):
        return False
    numbers = re.findall(r"(?<!\d)\d{1,3}(?!\d)", rest)
    if len(numbers) != 1 or int(numbers[0]) != int(number):
        return False
    # Mots entre la série et le numéro (ou collés à la série) : seulement « tome », « édition »…
    if re.search(r"\d", after):
        near = before.split() + re.split(r"\d", after, maxsplit=1)[0].split()
    else:
        near = before.split() + after.split()[:1]
    near = [re.sub(r"\d+", "", word) for word in near]
    return all(not word or word in _NEUTRAL or word in wanted for word in near)


_META_CHARSET = re.compile(rb'<meta\s+(?:charset=["\']?|[^>]*?content=["\'][^"\'>]*?charset=)([\w-]+)', re.I)


def _decode(body, headers=None):
    """Texte d'une page selon le jeu de caractères annoncé (en-tête, sinon balise meta), UTF-8 par défaut."""
    declared = headers.get_content_charset() if hasattr(headers, "get_content_charset") else None
    if not declared:
        meta = _META_CHARSET.search(body[:200_000])
        declared = meta.group(1).decode("ascii") if meta else "utf-8"
    if declared.lower() in ("iso-8859-1", "latin-1", "latin1"):
        declared = "cp1252"  # ce que lisent les navigateurs
    try:
        return body.decode(declared, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _fetch(url, browser_ua=False, opener=None, timeout=20):
    """(statut, page, url finale) ; statut ∈ ok, bloque, redirect, http_XXX, injoignable.
    « redirect » : `page` porte l'adresse cible (opener sans redirection automatique) ;
    app/pricing.py la revérifie (hôte, robots.txt) avant de la suivre. Seul app/pricing.py
    appelle cette fonction : connecteur « shops », robots.txt, délai par domaine et délai court."""
    request = urllib.request.Request(url, headers=request_headers(browser_ua))
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            page = _decode(response.read(6_000_000), getattr(response, "headers", None))
            final = response.geturl() if hasattr(response, "geturl") else url
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as error:
        location = (error.headers or {}).get("Location") if 300 <= error.code < 400 else None
        if location:
            return "redirect", location, url
        return ("bloque" if error.code in (401, 403, 429, 503) else f"http_{error.code}"), "", url
    except (urllib.error.URLError, TimeoutError, OSError):
        return "injoignable", "", url
    if status == 202 or (len(page) < 20000 and _BLOCKED.search(page)):
        return "bloque", "", final  # Amazon répond 202 + page de vérification
    return "ok", page, final


def _tome_pattern(number):
    # « tome 5 », « T05 », « t.5 », « vol. 5 », « Tome 05 » — sans prendre « 15 » pour « 5 ».
    return re.compile(rf"(?:\b(?:tome|t|vol(?:ume)?)\.?\s*0*{number}\b)", re.I)


def isbn10_of(isbn13):
    if len(isbn13) != 13 or not isbn13.startswith("978"):
        return None
    core = isbn13[3:12]
    check = (11 - sum((10 - i) * int(d) for i, d in enumerate(core)) % 11) % 11
    return core + ("X" if check == 10 else str(check))


# Numéro entier de 10 à 17 caractères, tirets acceptés (978-2-7234-8852-5), jamais les espaces :
# ils colleraient l'ISBN au chiffre voisin (« …525 6,99 € »).
_ISBN_LIKE = re.compile(r"(?<![\dXx-])\d[\d-]{8,15}[\dXx](?![\dXx-])")


def relevant(result, isbn=None, number=None):
    """Filtre regex : l'ISBN-13 ou ISBN-10 complet, ou le numéro de tome, doit apparaître."""
    text = " ".join(str(result.get(k) or "") for k in ("title", "url", "snippet"))
    if isbn:
        found = {m.replace("-", "").upper() for m in _ISBN_LIKE.findall(text)}
        wanted = {isbn.upper(), (isbn10_of(isbn) or "").upper()} - {""}
        return bool(found & wanted)
    if number is not None:
        return bool(_tome_pattern(number).search(text))
    return True
