"""Contrôle d'accès, avant toute route : qui appelle, sur quelle collection, avec quel droit.

`enforce` est une dépendance de l'application entière. Elle identifie la personne, choisit la collection
(en-tête, `?collection=`, sinon la dernière choisie), vérifie le rôle, puis pose `db.COLLECTION` : tout le code
appelé ensuite lit et écrit cette collection-là, et aucune autre.

**Toute route doit figurer dans `_TABLE`.** Une route absente est refusée, et `tests/test_access.py` échoue. Une
route est classée selon son effet, pas selon son verbe : un GET qui lance une tâche va dans WRITE.

Second verrou : pour un lecteur et pour une collection archivée, la base elle-même refuse les écritures
(`db.READ_ONLY`) et les connecteurs se taisent (app/connectors.py) : une page consultée montre ce qui est déjà en
cache, sans requête extérieure faite au nom du propriétaire."""
import hashlib
import hmac
import sqlite3

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import auth, db, legacy, registry

HEADER = "x-manakura-collection"
ACCOUNT_HEADER = "x-manakura-account"  # facultatif : compte pour lequel la page a été ouverte

# Sans session. Celles qui portent un secret dans leur adresse (`/calendar`, `/gift`, `/vitrine`) le vérifient elles-mêmes.
PUBLIC = "public"
# Jeton d'un téléphone associé : il désigne la collection.
DEVICE = "appareil"
# Personne connectée, hors de toute collection.
SESSION = "session"
# Administrateur du serveur, hors de toute collection.
ADMIN = "admin"
# Dans une collection : (rôle minimal, écrit). Trois comptes possibles (docs/COLLECTIONS.md) :
# - Viewer (« lecteur ») : la vitrine, et rien d'autre (app/vitrine.py). Aucune autre lecture ne lui est ouverte ;
# - Utilisateur (« contributeur ») : gère sa collection, tomes, achats et réglages ;
# - Admin (« proprietaire ») : en plus, ce qui est secret, sort du serveur ou survit à une session (clés, envois, liens
#   publics, jetons, téléphones, sauvegardes).
VIEW = ("lecteur", False)
READ = ("contributeur", False)
WRITE = ("contributeur", True)
OWNER_READ = ("proprietaire", False)
OWNER = ("proprietaire", True)

_TABLE = {
    PUBLIC: """
        GET /health
        GET /login
        GET /setup
        GET /api/setup
        POST /api/setup
        POST /api/login
        POST /api/logout
        GET /
        GET /capture
        GET /api/mobile
        GET /telecharger/ManaKura.apk
        GET /sw.js
        GET /assets/{filename}
        GET /assets/v4/{path:path}
        GET /calendar/{token}.ics
        GET /gift/{token}
        GET /vitrine/{token}
        GET /vitrine/{token}/couverture/{name}
        POST /api/appareils/associer
        GET /rejoindre
        POST /api/appareils/rejoindre
        POST /api/appareils/connexion
        POST /api/appareils/rattacher
    """,
    DEVICE: """
        POST /api/appareils/echange/comparer
        POST /api/appareils/echange/lire
        POST /api/appareils/echange/ecrire
        POST /api/appareils/echange/couvertures
        GET /api/appareils/echange/couverture/{name}
        PUT /api/appareils/echange/couverture/{name}
        DELETE /api/appareils/echange/moi
        GET /api/appareils/compte
        GET /api/appareils/vitrine
    """,
    # Collections et partage : chaque route vérifie le droit sur la collection nommée dans l'adresse.
    SESSION: """
        POST /api/account/password
        GET /api/collections
        POST /api/collections
        PATCH /api/collections/{collection_id}
        POST /api/collections/{collection_id}/activer
        POST /api/collections/{collection_id}/archiver
        POST /api/collections/{collection_id}/restaurer
        POST /api/collections/{collection_id}/deplacer
        GET /api/collections/{collection_id}/suppression
        DELETE /api/collections/{collection_id}
        GET /api/collections/{collection_id}/membres
        PUT /api/collections/{collection_id}/membres/{user_id}
        DELETE /api/collections/{collection_id}/membres/{user_id}
        POST /api/profils/{user_id}/ouvrir
        GET /api/ensemble
        GET /api/ensemble/series
        GET /api/ensemble/series/{series_id}
        GET /api/ensemble/stats
        GET /api/ensemble/rapprochements
        PUT /api/ensemble/rapprochements
        GET /api/personnages
        POST /api/liaison/verifier
        POST /api/liaison/rejoindre
        POST /api/liaison/connexion
        POST /api/liaison/rattacher
    """,
    ADMIN: """
        GET /api/comptes
        POST /api/comptes
        PATCH /api/comptes/{user_id}
        GET /api/comptes/{user_id}/suppression
        DELETE /api/comptes/{user_id}
        POST /api/comptes/{user_id}/invitation
        GET /api/serveur/options
        PUT /api/serveur/options
        PUT /api/versions/application
        POST /api/versions/application/verifier
        POST /api/versions/application/telecharger
        POST /api/coffre/nuit/phrase
        POST /api/coffre/nuit/verifier
    """,
    VIEW: """
        GET /api/status
        GET /api/vitrine
        GET /api/covers/{name}
        GET /api/preferences
        PUT /api/preferences
    """,
    READ: """
        GET /api/data
        GET /api/settings
        GET /api/connectors
        GET /api/system/schema
        GET /api/system/update
        GET /api/todos
        GET /api/ledger
        GET /api/ventes
        GET /api/lists
        GET /api/lists/{list_id}
        GET /api/valuation
        GET /api/wishlist
        GET /api/stats
        GET /api/reading
        GET /api/boxes
        GET /api/budget/overview
        GET /api/budgets
        POST /api/plan
        POST /api/shops/basket
        GET /api/shops/search
        GET /api/prices/refresh
        GET /api/prices/watch
        GET /api/prices/official/status
        GET /api/volumes/{volume_id}/shops
        GET /api/volumes/{volume_id}/prices
        GET /api/volumes/{volume_id}/personal
        GET /api/volumes/{volume_id}/copies
        GET /api/volumes/{volume_id}/suppression
        GET /api/loans
        GET /api/isbn/{isbn}
        GET /api/isbn/{isbn}/identify
        GET /api/catalog/search
        GET /api/catalog/anilist
        GET /api/discover/{anilist_id}
        GET /api/series/{series_id}/info
        GET /api/series/{series_id}/sheet
        GET /api/series/{series_id}/reference
        GET /api/series/{series_id}/casting
        GET /api/series/{series_id}/external-links
        GET /api/series/{series_id}/concordance
        GET /api/enrich
        GET /api/recommendations
        GET /api/sources
        GET /api/sources/diff
        GET /api/outbox
        POST /api/export
        GET /api/export/workbook.xlsx
        GET /api/export/collection.csv
        GET /api/transfert
        GET /api/transfert/export.csv
        GET /api/createurs
        GET /api/createurs/recherche
        GET /api/createurs/fiche/{key}
        PUT /api/createurs/fiche/{key}/suivi
        DELETE /api/createurs/fiche/{key}/suivi
        POST /api/createurs/alertes/lues
        GET /api/gift/export.{kind}
    """,
    WRITE: """
        POST /api/sync
        POST /api/enrich
        POST /api/todos
        POST /api/todos/bulk
        PATCH /api/todos/{todo_id}
        DELETE /api/todos/{todo_id}
        POST /api/todos/{todo_id}/order
        POST /api/todos/{todo_id}/receive
        POST /api/todos/{todo_id}/cancel
        POST /api/todos/{todo_id}/refund
        PUT /api/todos/{todo_id}/target
        POST /api/suggestions/{ref_id}/dismiss
        POST /api/suggestions/restore
        POST /api/ledger
        DELETE /api/ledger/{line_id}
        POST /api/ledger/{line_id}/retirer
        POST /api/lists
        PUT /api/lists/{list_id}
        DELETE /api/lists/{list_id}
        POST /api/lists/{list_id}/items
        DELETE /api/lists/{list_id}/items
        PUT /api/wishlist/series/{series_id}
        PUT /api/wishlist/series/{series_id}/target
        POST /api/prices/refresh
        POST /api/prices/watch
        POST /api/prices/official/refresh
        PUT /api/editions/{edition_id}/price
        PUT /api/editions/{edition_id}/follow
        POST /api/editions/{edition_id}/owned-range
        POST /api/volumes/{volume_id}/buy
        POST /api/volumes/{volume_id}/prices
        POST /api/volumes/{volume_id}/cover
        DELETE /api/volumes/{volume_id}/cover
        PUT /api/volumes/{volume_id}/personal
        PUT /api/volumes/{volume_id}/owned
        POST /api/volumes/{volume_id}/read
        POST /api/volumes/{volume_id}/read-until
        POST /api/owned/undo
        POST /api/new-editions/{edition_id}/dismiss
        POST /api/copies
        PATCH /api/copies/{copy_id}
        DELETE /api/copies/{copy_id}
        PUT /api/ventes/annonces
        DELETE /api/ventes/annonces
        POST /api/ventes
        PATCH /api/ventes/{uid}
        POST /api/ventes/{uid}/annuler
        POST /api/loans
        POST /api/loans/{loan_id}/return
        POST /api/reading/queue/{edition_id}
        DELETE /api/reading/queue/{edition_id}
        PUT /api/reading/queue
        POST /api/boxes
        PUT /api/boxes/{box_id}/owned
        POST /api/budgets
        DELETE /api/budgets/{budget_id}
        PUT /api/catalog/{entity}/{entity_id}
        DELETE /api/catalog/{entity}/{entity_id}/corrections
        POST /api/catalog/series/{series_id}/follow
        POST /api/catalog/online/adopt
        POST /api/local/series
        POST /api/local/series/create
        DELETE /api/local/series/{series_id}
        POST /api/local/editions/{edition_id}/volumes
        POST /api/volumes/{volume_id}/doublon
        DELETE /api/volumes/{volume_id}
        POST /api/volumes/suppression/{token}/annuler
        POST /api/series/{series_id}/editions
        POST /api/series/{series_id}/todos
        POST /api/series/{series_id}/remove
        POST /api/series/{series_id}/restore
        PUT /api/series/{series_id}/anilist
        PUT /api/series/{series_id}/personal
        POST /api/sources/diff/decisions
        POST /api/import/csv
        POST /api/import/xlsx
        POST /api/import/isbn
        POST /api/transfert/import
        POST /api/transfert/import/{token}/apercu
        POST /api/transfert/import/{token}/confirmer
        DELETE /api/transfert/import/{token}
        POST /api/transfert/annuler/{import_id}
        POST /api/transfert/profils
        DELETE /api/transfert/profils
        POST /api/transfert/formats
        DELETE /api/transfert/formats
        POST /api/createurs/fiche/{key}/actualiser
        POST /api/outbox/{item_id}/done
        PUT /api/settings
        PUT /api/personnage
        POST /api/personnage/records
        POST /api/personnage/voie
        PUT /api/connectors/{connector_id}
        PUT /api/sources/mangacollec
        POST /api/sources/mangacollec/adopt
    """,
    OWNER_READ: """
        GET /api/calendar
        GET /api/gift
        GET /api/vitrine/lien
        GET /api/account/smtp
        GET /api/reports
        GET /api/reports/context
        GET /api/reports/export.md
        GET /api/appareils
        GET /api/backup/full.sqlite
        GET /api/backup/personal.json
        GET /api/liaison
        GET /api/liaison/conflits
        POST /api/diagnostics/preview
        POST /api/diagnostics.zip
        GET /api/coffre
        POST /api/coffre/archive
        GET /api/versions/application
    """,
    OWNER: """
        POST /api/vitrine/lien
        PUT /api/account/integrations
        DELETE /api/connectors/{connector_id}
        PUT /api/account/smtp
        DELETE /api/account/smtp
        POST /api/account/smtp/test
        POST /api/account/api-token
        DELETE /api/account/api-token
        POST /api/calendar
        POST /api/gift
        POST /api/gift/mail
        POST /api/mail
        POST /api/notify/{action}
        POST /api/system/update/check
        POST /api/reports
        PATCH /api/reports/{report_id}
        DELETE /api/reports/{report_id}
        POST /api/reports/mail
        POST /api/reports/{report_id}/github
        POST /api/backup/restore
        POST /api/appareils/code
        DELETE /api/appareils/{device_id}
        POST /api/liaison
        DELETE /api/liaison
        POST /api/liaison/echanger
        POST /api/liaison/conflits
        POST /api/coffre/depot
        POST /api/coffre/depot/{token}/ouvrir
        POST /api/coffre/depot/{token}/restaurer
        DELETE /api/coffre/depot/{token}
        POST /api/coffre/retour/{name}
    """,
}
ROUTES = {line.strip(): level for level, lines in _TABLE.items() for line in lines.strip().splitlines()}

ARCHIVED = "Collection archivée : lecture seule. Restaurez-la pour la modifier."
ERASED = ("Cette collection a été supprimée du serveur. Celle de ce téléphone est intacte : gardez-la ici en vous dissociant, "
          "ou associez le téléphone à une autre collection.")
UNAVAILABLE = "Cette collection est illisible pour le moment. Son fichier n'a pas été modifié ; vos autres collections restent ouvertes."
OTHER_ACCOUNT = "Un autre compte est maintenant connecté dans ce navigateur : rechargez la page."
READER = "Vous pouvez consulter cette collection, pas la modifier."
ADMINS = "Réservé à l'administrateur."
NO_COLLECTION = "Aucune collection ne vous est encore ouverte. Demandez à l'administrateur de vous en associer une."


def level_of(request):
    method = "GET" if request.method == "HEAD" else request.method
    route = request.scope.get("route")
    return ROUTES.get(f"{method} {getattr(route, 'path', '')}")


def _bearer(request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def _digest(request):
    return hashlib.sha256(_bearer(request).encode()).hexdigest()


def _device_collection(request):
    digest = _digest(request)
    return registry.find(lambda c: c.execute("SELECT 1 FROM devices WHERE token_hash=?", (digest,)).fetchone(), archived=True)


# Téléphone d'un Viewer : la vitrine, ses images, et se retirer.
VIEWER_DEVICE = {"/api/appareils/compte", "/api/appareils/vitrine", "/api/appareils/echange/couverture/{name}", "/api/appareils/echange/moi"}


def _device_role(request, collection):
    """Téléphone rattaché à un compte (invitation) : son droit est celui du compte, relu à chaque appel. Compte désactivé, supprimé
    ou collection retirée : refusé. Le jeton le dit lui-même (`ma_`) : sans rattachement connu, il n'ouvre rien."""
    token = _bearer(request)
    request.state.device_account = None
    if not token.startswith(registry.ACCOUNT_TOKEN):
        return
    user = registry.user(registry.device_account(_digest(request)) or "")
    role = registry.role_of(user["id"], collection) if user and not user["disabled_at"] else None
    if not role:
        raise HTTPException(status_code=401, detail="Téléphone inconnu ou révoqué.")
    if role == "lecteur" and (request.scope["route"].path not in VIEWER_DEVICE or request.method == "PUT"):
        raise HTTPException(status_code=403, detail=READER)
    request.state.device_account = {"id": user["id"], "role": role, "admin": user["role"] == "admin"}


def _by_token(request):
    """Accès par jeton d'API : la collection est celle du jeton ; adresses fermées, lecture seule."""
    collection = auth.token_collection(_bearer(request))
    if not collection:
        raise HTTPException(status_code=401, detail="Jeton d'API inconnu ou révoqué.")
    if request.method != "GET" or not auth.TOKEN_PATHS.fullmatch(request.scope["path"]):
        raise HTTPException(status_code=403, detail="Ce jeton d'API ne donne pas accès à cette adresse (lecture seule).")
    request.state.collection = {**registry.collection(collection), "role": "lecteur"}
    return collection, True


def _resolve(request, level):
    """(collection, lecture seule), ou None hors de toute collection."""
    if level == DEVICE:
        found = _device_collection(request)
        if not found and registry.erased_phone(_digest(request)):
            raise HTTPException(status_code=410, detail=ERASED)
        if not found and _bearer(request) and registry.damaged:  # un 401 ferait croire au téléphone qu'il doit être associé de nouveau
            raise HTTPException(status_code=503, detail="Une collection du serveur est illisible : échange suspendu, rien n'est perdu sur ce téléphone.")
        if not found:
            raise HTTPException(status_code=401, detail="Téléphone inconnu ou révoqué.")
        if registry.collection(found)["archived_at"]:
            raise HTTPException(status_code=423, detail="Cette collection est archivée sur le serveur.")
        _device_role(request, found)
        return found, False
    user = auth.current_user(request)
    if not user:
        if _bearer(request):
            return _by_token(request)
        raise HTTPException(status_code=401, detail="Connexion requise.")
    if (legacy.header(request, ACCOUNT_HEADER) or user["id"]) != user["id"]:  # autre session ouverte depuis dans ce navigateur
        raise HTTPException(status_code=412, detail=OTHER_ACCOUNT)
    if level == ADMIN and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Réservé à l'administrateur du serveur.")
    if level in (SESSION, ADMIN):
        return None
    wanted = legacy.header(request, HEADER) or request.query_params.get("collection")
    if wanted:
        found = next((c for c in registry.visible(user["id"]) if c["id"] == wanted), None)
    else:
        found = registry.current_collection(registry.user(user["id"]))
    if not found:  # même réponse pour « inconnue » et « interdite » : l'existence n'est pas révélée
        raise HTTPException(status_code=404, detail="Collection introuvable." if wanted or registry.visible(user["id"]) else NO_COLLECTION)
    role, writes = level
    if registry.ROLES[found["role"]] < registry.ROLES[role]:
        raise HTTPException(status_code=403, detail=READER if role == "contributeur" else ADMINS)
    if writes and found["archived_at"]:
        raise HTTPException(status_code=423, detail=ARCHIVED)
    request.state.collection = found
    return found["id"], found["role"] == "lecteur" or bool(found["archived_at"])


async def enforce(request: Request):
    db.begin()  # avant toute lecture : une restauration survenue ensuite arrêtera cette requête (db.Replaced)
    level = level_of(request)
    if level is None:
        raise HTTPException(status_code=403, detail="Adresse non classée dans app/access.py : accès refusé.")
    if level == PUBLIC:
        return
    # Hors de la boucle d'événements (verrou de la base) ; le contexte, lui, se pose ici : la route en hérite.
    found = await run_in_threadpool(_resolve, request, level)
    if found:
        db.COLLECTION.set(found[0])
        db.READ_ONLY.set(found[1])


def refused_write(request, error: sqlite3.OperationalError):
    """Écriture arrêtée par la base (second verrou) : (code, message), ou None pour une autre erreur."""
    if isinstance(error, db.Unavailable):
        return 503, UNAVAILABLE
    if "readonly" not in str(error):
        return None
    found = getattr(request.state, "collection", None) or {}
    return (423, ARCHIVED) if found.get("archived_at") else (403, READER)


def find_secret(key, token):
    """Collection dont l'adresse secrète (calendrier, liste cadeaux, vitrine) est `token`, ou None."""
    def accept(connection):
        expected = db.get_meta(connection, key)
        return bool(expected) and hmac.compare_digest(token.encode(), expected.encode())
    return registry.find(accept)
