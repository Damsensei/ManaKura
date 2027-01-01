"""Registre des connecteurs : sources et services externes, tous facultatifs.

Chaque connecteur déclare ses capacités. Il est actif seulement si l'utilisateur l'a activé
(table `connectors`) ; sans choix explicite, il ne l'est que s'il a été configuré par
l'utilisateur ou le déploiement (pseudo MangaCollec, webhook Discord, SMTP).
Un identifiant retiré du registre (ex. « brave », 26/12/2026) peut rester en base : il est ignoré.
Une installation neuve sans configuration ne fait donc aucun appel réseau externe, sauf vers les
sources « de base » (`always_on`) : la BnF, qui fournit le prix éditeur officiel des tomes.

Tout appel réseau passe par `guard(id)` puis `report(id, ok, error)` (état de santé).
Aucune exécution de code tiers : la liste est fixe.

Aucun connecteur n'est la référence : la collection appartient à ManaKura. Un connecteur de la catégorie « import » y
apporte ce que l'utilisateur tient ailleurs ; le couper ou le retirer garde les tomes déjà lus (library.keep_imported).
"""
from . import config, db, runtime, timeutil

CAPABILITIES = {
    "catalogue": "Catalogue (séries, éditions, tomes)",
    "import": "Import de collection",
    "recherche": "Recherche de séries",
    "isbn": "Identification par ISBN",
    "sorties": "Dates de sortie",
    "infos": "Informations de série",
    "recommandations": "Recommandations",
    "notes": "Note de référence",
    "casting": "Casting (auteurs, personnages)",
    "prix": "Prix",
    "disponibilite": "Disponibilité",
    "notifications": "Notifications",
    "export": "Envoi d'exports",
    "mises_a_jour": "Mises à jour de l'application",
}

# Rubriques de Paramètres › Connecteurs, dans l'ordre d'affichage.
CATEGORIES = {
    "base": "Fourni avec ManaKura",
    "import": "Importer ma collection",
    "infos": "Informations des séries",
    "livres": "Livres et ISBN",
    "prix": "Prix et boutiques",
    "envoi": "Alertes et envois",
    "application": "Application",
}

# `gets` : ce que le connecteur apporte, en une phrase, montrée telle quelle. `secrets` : réglages effacés quand on le retire.
# Le serveur d'e-mail n'en a pas : il se retire par sa propre route, réservée à l'administrateur (DELETE /api/account/smtp).
CONNECTORS = {
    "bnf": {"name": "BnF (prix éditeur officiel)", "category": "base",
            "gets": "Le prix éditeur officiel des tomes, cherché par leur ISBN.",
            "capabilities": ["prix", "isbn"],
            "terms": "API SRU officielle du catalogue général de la BnF, données ouvertes (Licence Ouverte) ; "
                     "recherche par ISBN, robots.txt respecté, 3 à 5 s entre deux requêtes, cache 6 mois. "
                     "Source de base : toujours active.",
            "configured": lambda: True, "always_on": True},
    "mangacollec": {"name": "MangaCollec", "category": "import",
                    "gets": "Votre collection publique : tomes possédés, coffrets et éditions suivies, avec leurs nouveaux tomes et dates de sortie.",
                    "secrets": ("mangacollec_user",),
                    "capabilities": ["catalogue", "import", "sorties", "recherche"],
                    "terms": "Pages publiques uniquement, une requête à la fois, aucune API privée ni jeton.",
                    "configured": lambda: bool(runtime.mangacollec_user())},
    "anilist": {"name": "AniList", "category": "infos",
                "gets": "Résumés, genres, notes, auteurs, personnages et suggestions de lecture.",
                "capabilities": ["recherche", "infos", "recommandations", "notes", "casting"],
                "terms": "API GraphQL publique officielle, lots limités.", "configured": lambda: False},
    "mangaupdates": {"name": "MangaUpdates", "category": "infos",
                     "gets": "La note des lecteurs et l'avancement de la parution.",
                     "capabilities": ["notes", "infos"],
                     "terms": "API publique officielle (sans compte) ; crédit « Données : MangaUpdates » affiché, "
                              "requêtes espacées, cache 30 jours.", "configured": lambda: False},
    "wikipedia": {"name": "Wikipédia FR", "category": "infos",
                  "gets": "Un résumé en français quand la série a sa page.",
                  "capabilities": ["infos"],
                  "terms": "API REST officielle de Wikimedia.", "configured": lambda: False},
    "openlibrary": {"name": "Open Library", "category": "livres",
                    "gets": "Le titre et l'éditeur d'un livre à partir de son ISBN.",
                    "capabilities": ["isbn"],
                    "terms": "API publique d'Open Library.", "configured": lambda: False},
    "googlebooks": {"name": "Google Books", "category": "livres",
                    "gets": "Le titre, l'éditeur et parfois le prix d'un livre à partir de son ISBN.",
                    "secrets": ("google_books_api_key",),
                    "capabilities": ["isbn"],
                    "terms": "API publique Google Books ; clé facultative pour un quota propre.",
                    "configured": lambda: bool(runtime.google_books_key())},
    "shops": {"name": "Boutiques (aperçus de prix)", "category": "prix",
              "gets": "Le prix neuf et la disponibilité d'un tome chez les boutiques de votre liste.",
              "capabilities": ["prix", "disponibilite"],
              "terms": "Pages publiques ; aucun contournement anti-robot ; liens seuls sinon.", "configured": lambda: False},
    "ebay": {"name": "eBay (occasions)", "category": "prix",
             "gets": "Le prix des annonces d'occasion en vente immédiate.",
             "secrets": ("ebay_client_id", "ebay_client_secret"),
             "capabilities": ["prix"],
             "terms": "API officielle Browse, clé d'application gratuite ; annonces d'occasion en achat immédiat, livrables "
                      "en France. Les pages du site, interdites aux robots, ne sont jamais lues.",
             "configured": lambda: bool(runtime.secret("ebay_client_id") and runtime.secret("ebay_client_secret"))},
    "discord": {"name": "Discord (webhook)", "category": "envoi",
                "gets": "Ne récupère rien : publie vos alertes dans un salon Discord.",
                "secrets": ("discord_webhook",),
                "capabilities": ["notifications"],
                "terms": "Webhook fourni par l'utilisateur.", "configured": lambda: bool(runtime.discord_webhook())},
    "smtp": {"name": "E-mail (SMTP)", "category": "envoi",
             "gets": "Ne récupère rien : envoie vos exports et vos alertes par e-mail.",
             "capabilities": ["export", "notifications"],
             "terms": "Serveur SMTP de l'utilisateur.", "configured": lambda: bool(runtime.smtp()["host"])},
    "github": {"name": "GitHub (mises à jour, signalements)", "category": "application",
               "gets": "Le numéro de la dernière version publiée de ManaKura.",
               "secrets": ("github_token",),
               "capabilities": ["mises_a_jour"],
               "terms": "API publique des versions du dépôt, sans compte ; au plus une vérification par jour, "
                        "ou à la demande. Rien n'est installé automatiquement.", "configured": lambda: False},
}


class ConnectorDisabled(Exception):
    """Le connecteur est désactivé : aucune requête externe n'est faite."""


def _row(connection, connector_id):
    return connection.execute("SELECT * FROM connectors WHERE id=?", (connector_id,)).fetchone()


def is_enabled(connector_id, connection=None):
    if connector_id not in CONNECTORS:
        return False
    if db.READ_ONLY.get():  # lecteur ou collection archivée : on montre le cache, sans requête au nom du propriétaire
        return False
    if CONNECTORS[connector_id].get("always_on"):
        return True
    if connection is None:
        with db.session() as own:
            row = _row(own, connector_id)
    else:
        row = _row(connection, connector_id)
    if row is not None and row["enabled"] is not None:
        return bool(row["enabled"])
    return bool(CONNECTORS[connector_id]["configured"]())


def guard(connector_id):
    if not is_enabled(connector_id):
        name = CONNECTORS.get(connector_id, {}).get("name", connector_id)
        if db.READ_ONLY.get():
            raise ConnectorDisabled(f"« {name} » n'est pas interrogé depuis une collection en lecture seule.")
        raise ConnectorDisabled(f"Connecteur « {name} » désactivé (Paramètres › Connecteurs).")


def set_enabled(connector_id, enabled):
    if connector_id not in CONNECTORS:
        raise ValueError("Connecteur inconnu.")
    if CONNECTORS[connector_id].get("always_on"):
        raise ValueError(f"« {CONNECTORS[connector_id]['name']} » est une source de base : toujours active.")
    with db.session() as connection:
        connection.execute(
            """INSERT INTO connectors(id, enabled, updated_at) VALUES(?,?,?)
               ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled, updated_at=excluded.updated_at""",
            (connector_id, int(enabled), timeutil.now_iso()))
        if connector_id == "mangacollec":
            # Les données déjà lues restent prises en compte tant que la source est active.
            db.set_meta(connection, "mangacollec_disabled", "0" if enabled else "1")
    return {"id": connector_id, "enabled": bool(enabled)}


def remove(connector_id):
    """Retire un connecteur : coupé, et ses réglages (clé, pseudo, serveur) effacés. Ce que le déploiement impose reste à lui."""
    result = set_enabled(connector_id, False)
    with db.session() as connection:
        connection.executemany("DELETE FROM meta WHERE key=?", [(key,) for key in CONNECTORS[connector_id].get("secrets", ())])
    return result


def report(connector_id, ok, error=None):
    """État de santé : dernier succès, dernière erreur (message court, sans secret)."""
    now = timeutil.now_iso()
    with db.session() as connection:
        connection.execute("INSERT OR IGNORE INTO connectors(id, enabled, updated_at) VALUES(?,NULL,?)", (connector_id, now))
        if ok:
            connection.execute("UPDATE connectors SET last_ok=? WHERE id=?", (now, connector_id))
        else:
            connection.execute("UPDATE connectors SET last_error=?, last_error_at=? WHERE id=?",
                               (str(error or "erreur")[:300], now, connector_id))


def listing():
    with db.session() as connection:
        rows = {r["id"]: dict(r) for r in connection.execute("SELECT * FROM connectors")}
        result = []
        for connector_id, spec in CONNECTORS.items():
            row = rows.get(connector_id, {})
            result.append({
                "id": connector_id, "name": spec["name"], "terms": spec["terms"],
                "category": {"id": spec["category"], "label": CATEGORIES[spec["category"]]}, "gets": spec["gets"],
                "capabilities": [{"id": c, "label": CAPABILITIES[c]} for c in spec["capabilities"]],
                "enabled": is_enabled(connector_id, connection), "explicit": row.get("enabled") is not None,
                "configured": bool(spec["configured"]()), "removable": bool(spec.get("secrets")), "always_on": bool(spec.get("always_on")),
                "last_ok": row.get("last_ok"), "last_error": row.get("last_error"), "last_error_at": row.get("last_error_at"),
            })
    return result
