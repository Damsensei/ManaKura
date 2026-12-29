"""Occasions eBay par l'API officielle Browse (https://developer.ebay.com/api-docs/buy/browse/overview.html).

Les pages de recherche d'eBay sont interdites aux robots (robots.txt) : elles ne sont jamais lues. L'API demande
une clé d'application gratuite (identifiant + secret, Paramètres › Prix et boutiques), sans compte acheteur.
Recherche : occasion, achat immédiat (pas d'enchère), livrable en France ; par ISBN, sinon par titre exact
(`shops.listing_matches`, comme Vinted). Aucun nom de vendeur n'est gardé."""
import base64
import threading
import time
import urllib.parse
import urllib.request

from . import config, connectors, net, runtime, shops

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
SCOPE = "https://api.ebay.com/oauth/api_scope"
FILTER = "conditions:{USED},buyingOptions:{FIXED_PRICE},deliveryCountry:FR"
_lock = threading.Lock()
_token = {"for": None, "value": None, "until": 0}


def ready():
    return connectors.is_enabled("ebay") and bool(runtime.secret("ebay_client_id") and runtime.secret("ebay_client_secret"))


def _access_token():
    """Jeton d'application (2 h), gardé en mémoire et redemandé une minute avant la fin."""
    pair = (runtime.secret("ebay_client_id"), runtime.secret("ebay_client_secret"))
    with _lock:
        if _token["for"] == pair and _token["until"] > time.monotonic():
            return _token["value"]
        basic = base64.b64encode(":".join(pair).encode()).decode()
        data = net.read_json(urllib.request.Request(
            TOKEN_URL, data=urllib.parse.urlencode({"grant_type": "client_credentials", "scope": SCOPE}).encode(), method="POST",
            headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": config.USER_AGENT}))
        _token.update({"for": pair, "value": data["access_token"], "until": time.monotonic() + int(data.get("expires_in") or 0) - 60})
        return _token["value"]


def _search(**params):
    query = urllib.parse.urlencode({**params, "filter": FILTER, "sort": "price", "limit": 50})
    data = net.read_json(urllib.request.Request(f"{SEARCH_URL}?{query}", headers={
        "Authorization": f"Bearer {_access_token()}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_FR",
        "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DFR", "Accept": "application/json", "User-Agent": config.USER_AGENT}))
    return data.get("itemSummaries") or []


def _offer(item):
    """Offre en euros d'une annonce, port compris s'il est annoncé ; None si le prix n'est pas exploitable."""
    price = item.get("price") or {}
    if price.get("currency") != "EUR" or not item.get("itemWebUrl", "").startswith("https://"):
        return None
    try:
        amount = round(float(price["value"]), 2)
        cost = ((item.get("shippingOptions") or [{}])[0].get("shippingCost") or {})
        shipping = round(float(cost["value"]), 2) if cost.get("currency") == "EUR" else None
    except (KeyError, TypeError, ValueError):
        return None
    return {"price": amount, "shipping": shipping, "total": round(amount + shipping, 2) if shipping is not None else None,
            "url": item["itemWebUrl"].split("?")[0]} if amount > 0 else None


def _error(error):
    if error.code in (400, 401, 403):
        return {"status": "refuse", "detail": "Clé eBay refusée : vérifiez l'identifiant et le secret de production (Paramètres › Prix et boutiques)."}
    if error.code == 429:
        return {"status": "refuse", "detail": "Quota eBay du jour atteint."}
    return {"status": "erreur", "detail": "eBay injoignable." if error.code is None else f"eBay HTTP {error.code}."}


def offers(volume):
    """(offres, refus) comme `pricing._read_shop` : la meilleure annonce d'occasion, port compris."""
    try:
        items = _search(gtin=volume["isbn"]) if volume.get("isbn") else []
        exact = [i for i in items if not shops._LOT.search(shops._plain(i.get("title")))]
        by_title = not exact
        if by_title:
            exact = [i for i in _search(q=shops.query_for(volume)) if shops.listing_matches(
                i.get("title"), volume.get("series"), volume.get("number"), volume.get("edition"))]
    except net.NetError as error:
        found = _error(error)
        connectors.report("ebay", False, found["detail"])
        return [], found
    connectors.report("ebay", True)
    found = [o for o in map(_offer, exact) if o]
    if not found:
        return [], None
    best = min(found, key=lambda o: o["total"] or o["price"])
    return [{**best, "condition": "occasion", "in_stock": 1, "marketplace": 1, "offers": len(found),
             "detail": "Annonce reconnue à son titre : à vérifier." if by_title else None}], None
