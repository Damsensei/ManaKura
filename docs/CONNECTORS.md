# Connecteurs

Registre fixe : `app/connectors.py` (aucun plugin tiers, aucune exécution de code externe).
Interface : Paramètres › **Connecteurs**, tous réunis par catégorie (`CATEGORIES`) : une phrase sur ce qu'on y récupère (`gets`), activation, clé,
capacités, conditions, dernier succès, dernière erreur, retrait. Prix et boutiques, Notifications et Aide n'en montrent que l'état, avec un lien.
API : `GET /api/connectors`, `PUT /api/connectors/{id}` `{"enabled": bool}`, `DELETE /api/connectors/{id}` (coupe et efface `secrets` ; propriétaire de la collection seulement).

| Catégorie | Connecteurs | Se retire |
| --- | --- | --- |
| Fourni avec ManaKura | BnF | non, toujours actif |
| Importer ma collection | MangaCollec ; Bubble et les autres applications par fichier | oui, les tomes importés restent |
| Informations des séries | AniList, MangaUpdates, Wikipédia FR | se coupe |
| Livres et ISBN | Open Library, Google Books | se coupe ; clé Google Books effacée |
| Prix et boutiques | boutiques, eBay | se coupe ; clé eBay effacée |
| Alertes et envois | Discord, e-mail | se coupe ; webhook ou serveur effacé |
| Application | GitHub | se coupe ; jeton effacé |

Aucun connecteur n'est la référence : la collection appartient à ManaKura.

## Activation
- Choix explicite de l'utilisateur (`connectors.enabled` = 0/1) : toujours respecté.
- Sans choix : actif **seulement si configuré** (pseudo MangaCollec, webhook Discord,
  SMTP). Les sources publiques sans configuration (AniList, Wikipédia, Open Library,
  Google Books, aperçus boutiques) sont **désactivées** sur une installation neuve.
- Installation existante migrée (v3) : état antérieur conservé pour ne rien casser.
- Un pseudo MangaCollec sert à tout le profil : `GET /api/sources` → `mangacollec.elsewhere` nomme la collection qui l'a déjà. Deux pseudos restent possibles.
- Couper ou retirer MangaCollec copie d'abord tomes, coffrets et suivis lus dans la collection locale (`library.keep_imported`) : rien ne disparaît.

| Id | Capacités | Point d'appel gardé | Conditions |
| --- | --- | --- | --- |
| `mangacollec` | catalogue, import, sorties, recherche | `mangacollec.Client.page`, `sync.run` | **lecture interrompue, constat du 27/12/2026** (pages sans données) : un essai par jour, voir [sources-et-limites.md](sources-et-limites.md) ; pages publiques, 1 requête à la fois, pause, pas d'API privée ni de jeton |
| `anilist` | recherche, infos, recommandations, note de référence (repli), casting | `enrich._http_json`, `enrich_collection` ; `references.anilist_details` (note `averageScore`/10, tags « Demographic » sans filtre de rang, `staff` et `characters` ≤ 25, cache 30 j `book_info` clé `anilist:<série>`) | API GraphQL publique, lots limités, crédit « Données : AniList » |
| `mangaupdates` | note de référence, infos | `mangaupdates._call` (`references.series_reference`, `/api/series/{id}/reference`) | API publique officielle `api.mangaupdates.com/v1`, sans compte ; crédit « Données : MangaUpdates » affiché ; 1 requête/s ; cache 30 j (`book_info`, clé `mangaupdates:<série>`, introuvable 7 j) ; UA de l'application ; seul le titre de la série est envoyé |
| `wikipedia` | infos | `enrich._http_json` | API REST Wikimedia |
| `openlibrary`, `googlebooks` | ISBN | `library.isbn_lookup` ; `googlebooks` aussi `pricing.googlebooks` (résumé + prix catalogue EUR, cache `book_info` 30 j) | API publiques ; Google Books : API officielle seulement, clé facultative `GOOGLE_BOOKS_API_KEY` (sans clé : quota anonyme, 429 constaté) |
| `ebay` | prix (occasion) | `app/ebay.py` : jeton d'application (2 h, en mémoire), recherche par ISBN puis titre exact | API officielle Browse ; identifiant et secret obligatoires, sinon simple lien |
| `shops` | prix, disponibilité | `pricing.shop_prices` (`POST /api/volumes/{id}/prices` et `/api/prices/refresh` : 409 si inactif) et `pricing.search` (`/api/shops/search`, liens seuls si inactif) | pages publiques, aucun contournement anti-robot ; `pricing` : robots.txt respecté (RFC 9309, jokers), redirections revérifiées, adresses non publiques refusées, 3 à 5 s par domaine, délai court, jamais MangaCollec ni Google |
| `discord` | notifications | `notify.post` | webhook fourni |
| `smtp` | envoi d'exports et de la liste cadeaux | `exports.send_mail`, réglages `runtime.smtp()` (`/api/account/smtp`) | serveur de l'utilisateur ; certificat vérifié pour un serveur saisi |
| `bnf` | prix, isbn | `bnf.official_price`, `bnf.start` (planificateur, `/api/prices/official/*`) ; hors du relevé des prix en boutique (`pricing.refresh_volumes`) | **Source de base, toujours active** (non désactivable ; relevé automatique quotidien par le planificateur). API SRU publique du catalogue général de la BnF, sans compte ; robots.txt et 3 à 5 s entre deux requêtes ; prix éditeur (UNIMARC 010 $d) de 3 tomes témoins par catégorie × éditeur, lus une seule fois |
| `github` | mises à jour de l'application | `updates.check` (`/api/system/update`, `/api/system/update/check`) | API publique des versions du dépôt `UPDATE_REPO`, sans compte ; au plus une lecture par 24 h hors « Vérifier maintenant » ; rien n'est téléchargé ni installé |

## Sources sans connecteur (liens seulement)
Manga-Sanctuary (CGU : reproduction interdite), Bédéthèque, Manga-News : liens de **recherche**
construits depuis le titre ou l'ISBN (`GET /api/series/{id}/external-links`), aucune page lue.
Jikan (MyAnimeList non officiel) : **exclu** (contraire à la licence MAL).
La capture de prix par favori et partage PWA a été retirée (2026-12). Clé Google Books : saisissable
dans Paramètres › Connecteurs (ou secret de déploiement, prioritaire).

## Garanties vérifiées par les tests
- Installation neuve : tous inactifs ; démarrage, création manuelle, données, budget, plan,
  identification ISBN et synchronisation sans **aucun** appel réseau (`urlopen` et
  `socket.create_connection` remplacés par une erreur) — `test_fresh_install_has_every_connector_disabled_and_no_network`.
- Navigateur : toute requête hors `127.0.0.1` est bloquée et comptée → 0 — `tests/e2e`.
- Un connecteur en panne n'interrompt ni la synchro (statut « partiel »), ni les sauvegardes, ni les notifications.

## Suivi des créateurs
`app/creators.py` lit la page d'une personne suivie chez `mangacollec` (page auteur publique) et `anilist` (API publique, 25 œuvres les plus
récentes), si le connecteur est actif dans une collection dont la personne est propriétaire. Lecture `mangacollec` interrompue (27/12/2026) : seul
`anilist` répond. Une lecture par créateur et par jour au plus. Guide :
[CREATEURS.md](CREATEURS.md).

## Imports (sources fichiers)
Un fichier n'est pas un connecteur : aucun réseau, rien à activer. Écran Paramètres › Importer / Exporter, routes `/api/transfert/*` : aperçu sans
écriture, confirmation, annulation. Un format particulier se décrit en texte (`app/transfer_format.py`, [ECHANGES.md](ECHANGES.md#décrire-un-format)). Règles et limites : [FORMAT-CSV.md](FORMAT-CSV.md). État service par service, sans essai réel à ce
jour : [INTEROPERABILITE.md](INTEROPERABILITE.md).

Les anciennes routes `POST /api/import/csv|xlsx|isbn` (`?preview=true`, `allow_unown=true`) et `GET /api/export/collection.csv` restent disponibles pour
les scripts ; l'interface ne les utilise plus.

## Ajouter un connecteur
Voir le skill `.claude/skills/connecteurs/SKILL.md`.
