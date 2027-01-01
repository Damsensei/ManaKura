# Architecture

```text
Navigateur ──HTTPS──► Caddy (proxy, CA interne) ──► app : FastAPI + uvicorn (1 worker)
                                                      ├─ SQLite (/data, volume Docker)
                                                      ├─ planificateur (thread)
                                                      └─► connecteurs actifs (CONNECTORS.md)
                                                          sources · boutiques · Discord · SMTP
```

Un seul processus : le planificateur et le verrou de synchronisation vivent en mémoire,
d'où `--workers 1`. Le conteneur `app` est en lecture seule (`/data` et `/tmp` exceptés),
sans capacités Linux, utilisateur non root `10001`.

## Modules (`app/`)

| Module | Rôle |
| --- | --- |
| `main.py` | application, en-têtes de sécurité et CSRF, pages, fichiers statiques, première installation, connexion, `/api/data`, `/api/status`, synchronisation |
| `api_prices.py`, `api_calendar.py`, `api_todos.py`, `api_settings.py`, `api_exports.py` | routes par domaine : prix et boutiques, agenda .ics, liste d'achats, réglages et secrets, exports et notifications |
| `api_v4.py`, `api_sources.py`, `standalone.py`, `features.py`, `reports.py` | routes : registre et fiche série, sources et écarts, catalogue/achats/budget, partage/sauvegardes/imports, rapports et diagnostic |
| `net.py` | réseau commun : lecture JSON des API, délai par hôte (`Throttle`), redirections sûres, garde SSRF |
| `jobs.py` | tâche de fond unique avec progression (`Job`) : relevés de prix, tarifs BnF |
| `pricing.py` | relevés de prix polis : robots.txt, délai de 3 à 5 s, mode magasin, Google Books |
| `shops.py` | liens boutiques, lecture des pages produit, identité envoyée aux boutiques |
| `bnf.py`, `valuation.py` | tarifs éditeur officiels ; valeur de la collection |
| `auth.py`, `config.py`, `runtime.py` | session et essais de connexion ; environnement ; table des secrets |
| `db.py`, `migrations.py`, `dbcopy.py`, `backup.py` | connexion et schéma ; versions ; copies sans secrets ; formats historiques et sauvegarde de nuit |
| `vault.py`, `sealed.py`, `api_vault.py` | archive complète, aperçu, restauration et points de retour ; chiffrement ; routes ([guide](SAUVEGARDES.md)) |
| `releases.py`, `apkfile.py`, `api_releases.py` | versions de l'application Android ; lecture et signature d'un APK ; routes ([guide](MISES-A-JOUR.md)) |
| `catalog.py` | vue métier : statut, complétion, prix (`price_info`), manquants, suggestions |
| `vitrine.py`, `api_vitrine.py` | ce que voient un Viewer et le lien public : liste fermée de champs ; routes |
| `shelves.py`, `ensemble.py`, `matches.py`, `api_ensemble.py` | toutes les collections réunies : lecture, calcul pur, décisions de la personne, routes ([contrat](CONTRATS.md#vue-densemble)) |
| `ledger.py`, `purchases.py`, `wishlist.py` | dépenses ; exemplaires, commandes, budget, plan d'achat ; envies |
| `reading.py`, `stats.py`, `sheet.py`, `library.py` | lecture ; statistiques ; fiche série ; créations et imports locaux |
| `mangacollec.py`, `sync.py`, `sources_diff.py`, `profile_view.py` | pages publiques ; synchronisation ; écarts entre sources ; collections de la personne réunies |
| `enrich.py`, `mangaupdates.py`, `references.py`, `demographics.py`, `covers.py` | AniList et Wikipédia ; MangaUpdates ; notes et liens ; démographie ; couvertures |
| `connectors.py`, `overrides.py` | registre des connecteurs ; corrections manuelles verrouillées |
| `notify.py`, `exports.py`, `ics_feed.py`, `scheduler.py`, `updates.py`, `diagnostics.py` | Discord ; Excel et SMTP ; agenda ; tâches périodiques ; versions ; journal expurgé |
| `static/` | `v4/` : interface (modules ES, voir `static/v4/README.md`) ; `login.js`, `setup.js`, `join.js`, `theme.js`, `style.css` : connexion, installation, invitation, liste cadeaux, vitrine publique ; `sw.js` : service worker |

## Principe : la base locale fait foi

Collection effective = sources synchronisées actives (aujourd'hui MangaCollec : `follows`, `possessions`), puis
**saisies locales prioritaires** : `local_follows` (1 suivi, 0 abandonné, −1 retiré) et
`local_possessions` (1 possédé, 0 non possédé). Désactiver MangaCollec
(`meta.mangacollec_disabled`) ignore ses tables ; « Adopter » les copie en local.
Séries/éditions/tomes créés dans l'application ont des identifiants `local-…` et ne sont jamais
touchés par une synchronisation. Modules : `library.py` (création, retrait, imports,
export, propagation), routes dans `features.py`.

## Modèle de données

Copie locale du catalogue (écrasée à chaque lecture) :
`series`, `editions`, `volumes`, `publishers`, `kinds`, `types`, `authors`, `jobs`,
`tasks` (auteur ↔ série ↔ rôle).

État de la collection (remplacé à chaque synchronisation) :
`follows` (édition, suivie ou abandonnée), `possessions` (tome, date d'ajout),
`box_possessions`.

Données propres à l'application (jamais écrasées) :
`account` (compte unique de l'assistant), `todos`, `prices` (relevés par tome/boutique/condition), `edition_prices` (prix manuels),
`dismissed` (idées écartées), `notified` (alertes déjà envoyées), `settings`, `meta`,
`sync_log` (50 dernières).

## Synchronisation

1. `/user/<pseudo>/collection` → catalogue des éditions suivies + possessions + suivis.
2. Pour chaque série de la collection dont le cache est périmé → `/series/<id>` :
   toutes les éditions (y compris non suivies), tous les tomes, éditeurs, genres, auteurs.
   Périmé = plus de 20 h si une édition suivie est en cours, sinon 7 jours.
3. Pour chaque auteur de ces séries lu il y a plus de 14 jours → `/authors/<id>` :
   ses autres séries (source des idées « mêmes auteurs » et « même univers »).
4. Les tomes **à paraître** apparus dans une édition suivie déclenchent l'alerte
   « nouveau tome » (pas lors de la toute première synchronisation).

Une erreur sur une page n'interrompt pas la synchronisation (statut « partiel »).

## Calculs

- **Statut d'édition** : arrêt de commercialisation > inachevée > terminée
  (`last_volume_number` connu) > en cours.
- **Manquant** : tome paru (date ≤ aujourd'hui, vendu) d'une édition suivie, non possédé.
- **Prix d'un tome** (`Catalog.price_info`, seule cascade) : relevé boutique le plus récent → prix
  saisi pour l'édition → Google Books → tarif BnF de sa catégorie → barème fixe de sa catégorie.
- **Occasion** : prix d'occasion relevé, sinon prix neuf × coefficient.

## Interface

Une seule requête `/api/data` (≈ 1 Mo, compressée en gzip) charge toute la collection ;
recherche, tri et filtres sont faits dans le navigateur, d'où la fluidité. Les tableaux
affichent 150 lignes puis « Afficher plus ». La CSP interdit tout script ou style externe
ou inline.

## Sécurité

- Première installation : tant qu'aucun identifiant n'existe (ni secret, ni compte en
  base), `/` et `/login` redirigent vers `/setup`. `POST /api/setup` n'est accepté que
  depuis une adresse privée ou locale et crée l'unique compte (`account.id = 1`,
  `INSERT OR IGNORE` : le premier arrivé l'emporte), puis l'assistant est refusé (409).
- Cookie `HttpOnly`, `Secure`, `SameSite=Strict` ; toute requête API non GET exige
  l'en-tête `X-Requested-With: fetch`.
- 5 échecs de connexion en 15 minutes par IP → refus temporaire (429).
- Exports Excel : les cellules commençant par `= + - @` sont neutralisées (injection de formules).
- Aucun secret dans l'image, le dépôt ou les logs ; secrets montés en lecture seule.

## Priorité des données

**Corrections et saisies locales > sources actives.** Une synchronisation réécrit ses tables
(`follows`, `possessions`, catalogue) mais jamais `overrides`, `local_*`, `copies`, `todos`,
`budgets`. Modèle détaillé : [DATA-MODEL.md](DATA-MODEL.md).
