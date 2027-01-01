# Modèle de données (schéma v22)

SQLite, **un fichier par collection**. Version courante : `meta.schema_version`
(voir `app/migrations.py`). Montants en euros décimaux (centimes arrondis).

## Fichiers
| Fichier | Contenu |
| --- | --- |
| `DATA_DIR/manakura.db` | collection par défaut (identifiant `principale`), celle du compte historique ; jamais déplacée |
| `DATA_DIR/collections/<16 hex>/` | une autre collection : `manakura.db`, `covers/`, `backups/` |
| `DATA_DIR/comptes.db` | comptes, collections, partages, suivis de créateurs ; aucune donnée de collection (`app/registry.py`) |

Tout ce qui suit, sauf « Comptes et collections », décrit une collection. Chacune est migrée séparément, à sa première ouverture.

## Comptes et collections (`comptes.db`)
| Table | Rôle |
| --- | --- |
| `users` | `kind` : `historique` (identifiants dans la collection par défaut ou le déploiement), `compte` (serveur, mot de passe scrypt), `local` (profil d'un téléphone, sans mot de passe) ; `role` : `admin` \| `membre` \| `viewer` (Admin, Utilisateur, Viewer) ; `disabled_at`, `session_version`, `active_collection` |
| `collections` | nom, propriétaire, `archived_at` (lecture seule) |
| `members` | collections associées : `contributeur` (Utilisateur) \| `lecteur` (Viewer). Le propriétaire est dans `collections.owner_id` |
| `creator_follows`, `creator_works`, `creator_alerts` | suivi de créateurs, par personne |

Version : `PRAGMA user_version` = nombre d'entrées de `registry.MIGRATIONS` appliquées. Ajouter une entrée, ne jamais en modifier une.
Un nouveau compte Admin reçoit une collection vide ; un Utilisateur ou un Viewer, celles qu'on lui associe. `meta` garde aussi `invitation:<compte>` (empreinte et échéance), `appareil:<empreinte du jeton>` (compte d'un téléphone invité) et, sur un téléphone, `consultation:<collection>`. 50 collections au plus par personne. Archiver ne supprime rien. Supprimer (app/erase.py) demande une collection archivée et laisse dans `meta` une trace `supprimee:<id>` : date et empreintes des téléphones associés.

## Identifiants
- Entités d'une source externe : identifiant de la source (UUID MangaCollec), conservé tel quel.
- Entités créées dans l'application : `local-<16 hex>` (jamais touchées par une synchronisation).
- `external_ids(entity, entity_id, source, external_id)` : correspondances (MangaCollec, AniList…).

## Catalogue
| Table | Rôle | Écrite par |
| --- | --- | --- |
| `series` | œuvre / série (titre, type, genres) | source ou local |
| `editions` | édition d'une série (éditeur, nombre de tomes, statut) | source ou local |
| `volumes` | tome (n°, date, ISBN/EAN, couverture) ; `date_precision='paru'` = sorti, date réelle inconnue | source ou local |
| `boxes` | coffret : édition, tomes contenus (`numbers` JSON), prix, ISBN | local |
| `publishers`, `types`, `kinds`, `authors`, `jobs`, `tasks` | référentiels | source ou local |
| `overrides` | **correction manuelle** d'un champ d'entité externe ; appliquée à la lecture, jamais écrasée par une synchro | utilisateur |

Champs corrigeables (`app/overrides.py`) : série (titre, adulte, démographie `demographic`), édition (titre, éditeur,
nombre de tomes, dernier tome, arrêt, inachevée), tome (titre, date, ISBN, couverture `image_url`
— alias API `image` : adresse https, ou fichier téléversé servi par `/api/covers/<nom>` et rangé dans
`DATA_DIR/covers/` —, pages, non vendu).

Démographie d'une série (`app/demographics.py`) : correction manuelle (`overrides`, ou colonne
`series.demographic` pour une série locale), sinon détection à la lecture depuis les genres de la
série, puis les tags/genres AniList en cache (`series_info.anilist_json`), puis le type ; codes
`shonen|seinen|shojo|josei|kodomo|autre`, NULL = inconnue. Les fichiers de `DATA_DIR/covers/` ne sont
pas dans la sauvegarde JSON personnelle (seule l'adresse `/api/covers/…` l'est) : sauvegarder ce
dossier avec `DATA_DIR`.

## Collection
| Table | Rôle |
| --- | --- |
| `follows`, `possessions`, `box_possessions` | état lu chez MangaCollec (remplacé à chaque synchro) |
| `local_follows` | suivi local : 1 suivi, 0 abandonné, −1 retiré — **prioritaire** |
| `local_possessions` | possession locale : 1 / 0 — **prioritaire** |
| `local_box_possessions` | possession locale d'un coffret — **prioritaire** |
| `source_decisions` | arbitrage d'un écart avec une source (v13) : `source`, `kind` (`volume`/`edition`/`box`), `ref_id`, `choice` (`push` à reporter, `ignore`), `expected` (valeur ManaKura au moment du choix, JSON), `decided_at` |
| `volume_notes` | premier exemplaire : prix payé, date d'achat, boutique, état, particularités, emplacement |
| `copies` | exemplaires **en plus** du premier : état, emplacement, prix, statut `possede`/`a_vendre` (en stock) ou `vendu` (sorti), prix souhaité et canal (`asking_price`, `channel`, v22). `status='vendu'`, `sold_price`, `sold_at` se déduisent de `sales` |
| `sales` (v22) | ventes, une seule non annulée par exemplaire ; voir « v22 » |
| `loans`, `series_personal` | prêts (`copy_uid`, v22 : exemplaire prêté, vide = le premier) ; note, avis, priorité (1-3) et favori d'une série (v8) ; `wish` : série non possédée en envie (v11, `GET /api/wishlist`) |
| `lists`, `list_items` | listes (v8) : `kind` = `favoris` \| `collection` \| `filtre` ; `payload` JSON (filtre sauvegardé) ; éléments `ref_kind` = `series` \| `edition` \| `volume` |
| `reads`, `reading_queue`, `reading` | tomes lus (date), liste de lecture ordonnée, « lu jusqu'au tome N » (dérivé, compatibilité) |

## Achats et budget
| Table | Rôle |
| --- | --- |
| `ledger` | **registre des dépenses (v6), source unique de « payé »** : `kind` (`achat`, `port`, `remboursement` < 0, `revente` > 0), `amount`, `booked_on` (date de débit, toujours renseignée depuis la v9 : date d'achat, sinon date de saisie de la source, posée une fois puis conservée), `source` (`todo`, `exemplaire`, `copie`, `coffret`, `manuel`) + `source_id` (unique par source et type), `volume_id`, `box_id`, `shop`, `label` |
| `todos` | liste d'envies / achats : `a_acheter` → `commande` \| `precommande` (`ordered_at`, `expected_at`, `shipping`, `order_ref`, `condition`) → `achete` (`received_at`, `purchased_at` = date de débit) ; annulation (retour `a_acheter`) ; `refund` + `refunded_at` ; `target_price` ; `gift` |
| `local_box_possessions` | possession locale d'un coffret + `paid_price`, `purchase_date`, `shop` (v6, prix payé ≠ prix public `boxes.price`) |
| `budgets` | annuel, exceptionnel (libellé `AAAA-MM…`), mensuel par série ; le budget mensuel global est le réglage `monthly_budget` (+ `budget_strict`, `budget_carry_over`) |
| `prices`, `price_history`, `edition_prices`, `shop_cache` | relevés de prix, prix manuels (`prices` : aussi les relevés de `app/pricing.py`, statuts `ok`/`introuvable`/`refuse`/`erreur` ; `source` (v12) = `releve` (relevé automatique de l'application), `capture` (prix envoyé par l'ancien favori « Envoyer à ManaKura », retiré en 2026-12 : lignes conservées et toujours prises en compte), NULL = relevé antérieur à la v12 ; écrire `prices` avec la liste de colonnes explicite ; `shop_cache` : clés `magasin:<url>` du mode magasin) |
| `book_info` (v10) | fiche Google Books par ISBN (cache 30 j) : `status`, `price` + `currency` (EUR seulement retenu), `payload` (titre, éditeur, date, résumé court) |

Règles (app/ledger.py, app/purchases.py) :
- **payé** = somme des lignes `achat` + `port` + `remboursement` du registre, au mois de `booked_on` ;
  la revente est comptée à part. Budget, stats, fiche série, `/api/data` (`paid`, `paid_total`) et
  `/api/ledger` lisent tous le registre : un seul chiffre.
- Alimentation : réception d'un article (prix, port), remboursement (date du crédit), prix payé du
  premier exemplaire (`volume_notes`), exemplaire supplémentaire (achat, revente), coffret acheté
  avec un prix, achat direct `POST /api/volumes/{id}/buy`, ligne manuelle `POST /api/ledger`.
- **Pas de double comptage** : le prix d'un premier exemplaire n'est pas repris quand le tome a une
  ligne d'achat issue de la liste (la réception ne recopie plus le prix dans `volume_notes`) ;
  saisir un prix payé sur un tome acheté via la liste corrige l'achat de la liste.
- **Vente d'un double** : ligne `revente` = prix − frais, à la date de vente. Le payé ne change pas. Prix inconnu : aucune ligne
  `revente`, et les frais connus sont une dépense (`port`, « Frais de vente »). L'annulation retire l'une et l'autre.
- Supprimer un article reçu de la liste ne supprime pas la dépense (la ligne reste).
- **Précommande** (v7) : commande d'un tome non paru (date future, ou annoncé sans date) ; statut
  `precommande` automatique à `/order`. Engagée sans être payée, imputée au mois de sa sortie
  attendue (`expected_at`, jamais avant le mois courant) ; débitée **à la réception, au mois de
  réception** : le mois de la commande n'est jamais réécrit. Une commande simple est débitée à
  la date de commande. Commandes et précommandes sont retirées de l'« estimé » (pas de double comptage).
- **engagé** du mois = commandes en cours (mois courant) + précommandes imputées au mois ;
  **estimé** = sorties suivies du mois ni achetées, ni commandées, ni précommandées.
- Le statut ne change que par `/order`, `/receive`, `/cancel`, `/refund` (ou `/api/volumes/{id}/buy`) :
  `PATCH /api/todos/{id}` refuse `status` (422) ; un article est créé `a_acheter`.
- Réception idempotente : `received_at` posé une fois, possession locale posée une fois.

## Système
`connectors` (activation : NULL = automatique, santé), `settings`, `meta`, `account`,
`sync_log`, `imports`, `outbox` (propagation assistée), `notified`, `dismissed`, `series_info`.

Clés `meta` notables : `session_version` (sessions révocables : incrémentée à la déconnexion et au
changement de mot de passe, tout cookie antérieur est refusé), `preferences` (JSON libre de
l'interface, `GET/PUT /api/preferences`, 20 000 caractères et 6 niveaux au maximum).

## Migrations
| v | Contenu |
| --- | --- |
| 1 | colonnes `todos.purchased_at`, `todos.gift` (ex-`db.migrate`) |
| 2 | `overrides`, `external_ids` (rempli pour MangaCollec et AniList), `boxes`, `local_box_possessions`, `copies`, colonnes de commande dans `todos` |
| 3 | `connectors` (installations existantes : état antérieur conservé), `budgets` |
| 4 | `volumes.date_precision` ; tomes locaux datés du jour de leur création requalifiés « paru, date inconnue » |
| 5 | `reads(volume_id, read_at)` lecture tome par tome ; `reading_queue(edition_id, position)` liste de lecture ; reprise de `reading.read_upto` (dates inconnues) |
| 6 | `ledger` (registre des dépenses) ; `todos.refunded_at` ; `local_box_possessions.paid_price/purchase_date/shop`. Reprise **sans double comptage** : achats reçus de la liste (prix, port, remboursement), puis `volume_notes.paid_price` seulement pour les tomes sans achat de liste, puis `copies` (achat, revente). Données d'origine inchangées |
| 7 | `todos.expected_at` ; reprise : une `commande` passée avant la date de sortie connue du tome (hors « paru ») devient `precommande` |
| 8 | `lists`, `list_items` ; `series_personal.priority`, `series_personal.favorite` |
| 10 | `book_info(isbn, source, status, price, currency, payload, fetched_at)` : fiches Google Books en cache (résumé, prix catalogue en euros) pour la valeur estimée |
| 11 | `series_personal.wish` (envies, défaut 0) ; `series.demographic` (démographie saisie d'une série locale ; NULL = détection). Ajouts de colonnes seulement, aucune donnée modifiée |
| 12 | `prices.source` (provenance du relevé, NULL pour l'existant). Reprise du journal temporaire `meta.price_captures` (captures enregistrées avant la v12) : les relevés encore identiques (tome, boutique, état, prix, date) passent en `capture`, puis la clé est supprimée. Aucun prix modifié |
| 13 | `source_decisions` (arbitrage des écarts entre ManaKura et les sources). Création de table seulement |
| 14 | `bug_reports` (rapports de bug et idées). Création de table seulement |
| 15 | `official_prices` (prix éditeur BnF par ISBN). Création de table seulement |
| 16 | `bug_reports.issue_url`, `bug_reports.issue_number` (ticket GitHub créé depuis un rapport, jamais deux pour le même). Ajout de colonnes seulement ; retour arrière : sauvegarde `pre-migration-v15-*.db` |
| 17 | `prices.shipping`, `total`, `seller`, `offers`, `marketplace`, `detail` (meilleure offre par boutique et par état). Colonnes seulement, aucun relevé modifié. Liste de boutiques enregistrée : FNAC et Vinted lues, AbeBooks ajoutée, `auto` vrai pour les boutiques neuves déjà relevées (une seule fois, `meta.shops_v17`) ; retour arrière : sauvegarde `pre-migration-v16-*` |
| 18 | `new_editions` (nouvelles éditions de séries possédées). Création de table seulement ; retour arrière : sauvegarde `pre-migration-v17-*.db` |
| 9 | `ledger.booked_on` renseigné pour les lignes sans date (prix saisi sans date d'achat : compté dans Stats mais dans aucun mois du Budget) : date d'achat de la source, sinon sa date de saisie, sinon création de la ligne, sinon jour de la reprise. Seule la date change (mêmes lignes, mêmes montants) |
| 19 à 22 | voir les sections du même nom plus bas |

Procédure : sauvegarde `pre-migration-vN-<date>-<collection>.db` (`principale` pour la collection par défaut, sinon
l'identifiant du dossier `collections/<id>` ; `-2`, `-3`… si deux copies tombent dans la même seconde) dans `BACKUP_DIR` (volume `/backups`, hors du volume
de la base) s'il est configuré et inscriptible et que la sauvegarde de nuit n'est pas chiffrée, sinon dans `DATA_DIR/backups`, avant toute migration
d'une base contenant des données, puis chaque migration dans un SAVEPOINT. Ces copies sont **sans
secrets** (voir « Copie complète `.db` ») ; les 5 plus récentes de chaque collection sont gardées
dans chaque dossier (purge après une migration et chaque nuit), sans toucher à celles des autres collections. Les copies
faites avant les collections multiples n'ont pas d'identifiant (`pre-migration-vN-<date>.db`) : elles appartiennent à la
collection par défaut.

**Migration qui échoue à chaque démarrage** : tant qu'elle n'a pas abouti, la première copie de chaque schéma reste en plus des 5, et
une base inchangée n'est pas recopiée. Un arrêt brutal pendant la copie laisse un dossier `copie-xxxxxxxx` (base avec ses secrets) à
côté de la base : le démarrage suivant l'efface, sauf si un autre processus s'en sert encore.

**Base plus récente que le code** : l'application refuse de démarrer, sans rien écrire dans la base
(`migrations.refuse_newer`, message dans les journaux du conteneur).

**Rollback** (étapes 2 et 3 pour **chaque** collection : la version précédente refuse une base plus récente ; la base est
`DATA_DIR/manakura.db` pour `principale`, `DATA_DIR/collections/<id>/manakura.db` pour les autres) :
1. si l'application répond encore, télécharger la sauvegarde personnelle (.json), qui contient les
   saisies faites depuis la migration ;
2. arrêter l'application ; mettre de côté `manakura.db` avec ses fichiers `-wal` et `-shm` (ne
   pas laisser ces deux derniers à côté de la base restaurée) ;
3. copier la `pre-migration-…` de cette collection (identifiant en fin de nom) à la place de `manakura.db` (lisible et inscriptible par l'UID 10001) ;
4. redéployer la version précédente, puis suivre « Après une restauration » ci-dessous ;
5. restaurer la sauvegarde personnelle de l'étape 1 (colonnes inconnues ignorées).

## Sauvegarde personnelle (`personal-v3`)
JSON : tables personnelles (dont `ledger`, `lists`, `list_items`, `sales`) + catalogue local
(`local_series`, `local_editions`, `local_volumes`, `local_boxes`, `local_publishers`,
`local_types`) + `preferences`. La restauration remplace ces données sans toucher aux lignes des
sources externes ; rejouable sans doublon. **Un instantané de la base courante est écrit avant
toute restauration** (`DATA_DIR/backups/pre-restore-*.db`, 10 conservés ; nom renvoyé dans
`restored._snapshot`). Les formats `personal-v1` et `personal-v2` restent acceptés : leur
registre est reconstruit depuis les achats, exemplaires et coffrets restaurés (règles de la v6).

## Copie complète `.db`
`GET /api/backup/full.sqlite` renvoie par défaut une copie **sans secrets** (en-tête
`X-Backup-Secrets: exclus`) : table `account` vidée, clés `meta` `session_secret`,
`session_version`, `discord_webhook`, `brave_api_key`, `calendar_token`, `gift_token` retirées,
puis `VACUUM` (aucune page libre ne les conserve). Restaurer ce fichier ramène à l'assistant de
première installation (compte à recréer, adresses calendrier/cadeaux à régénérer).
`?secrets=1` donne la copie intégrale, à protéger comme un mot de passe. La liste des clés retirées
est celle de `runtime.SECRETS` (`dbcopy.strip_secrets`).

La sauvegarde nocturne et les copies d'avant migration sont elles aussi sans secrets depuis le lot 6
(26/12/2026). Les fichiers écrits avant cette date en contiennent encore ; ils restent restaurables.
Seuls les instantanés `pre-restore-*` restent intégraux : ils ne quittent pas le volume de la base.

### Après une restauration
- Compte : fourni par le déploiement, il fonctionne tel quel ; sinon l'assistant de première
  installation s'ouvre (réseau local seulement). **Le terminer aussitôt** : il crée le compte.
- Toutes les sessions sont fermées : nouvelle clé de session, ou nouvelle version de session si la
  clé est fournie par le déploiement.
- À ressaisir si elles ne viennent pas du déploiement : clés API et webhook Discord. À recréer :
  adresses du calendrier et de la liste cadeaux.

## Imports et exports
- Import CSV/XLSX borné : 50 000 lignes, 60 colonnes, 2 000 caractères par cellule ; XLSX refusé
  au-delà de 60 Mo décompressés (bombe de décompression) ; analyse hors de la boucle d'événements.
  Le classeur exporté par l'application est relu depuis sa feuille « Tomes possédés ».
- La colonne **Édition** est respectée : rapprochement « série + édition + tome » (vide ou
  « Édition simple » = édition simple) ; une édition inconnue d'une série existante est créée
  dans cette série (un Collector n'est jamais fusionné avec l'édition simple).
- Export CSV : Série, Édition, Éditeur, Tome, ISBN, Possédé, Lu, Date de lecture, Date de sortie
  (jamais la sentinelle interne `0001-01-01`), Ajouté le, Prix payé (registre), État,
  Particularités, Emplacement, Prêté à, Commande, Note.

## v14 — rapports de bug et idées

`bug_reports(id INTEGER PK AUTOINCREMENT, kind bug|idee, title, description, steps, expected, context JSON|NULL, status ouvert|traite, created_at, updated_at, issue_url TEXT|NULL, issue_number INTEGER|NULL)` (`issue_*` : v16).
Rédigés dans Paramètres › Aide et diagnostic (app/reports.py) ; table incluse dans la sauvegarde personnelle (`backup.PERSONAL_TABLES`).

## v15 — prix éditeur officiels

`official_prices(isbn TEXT PK, source DEFAULT 'bnf', status ok|introuvable|refuse|erreur, price REAL|NULL, currency, title, url, fetched_at)`.
Prix BnF des tomes témoins (app/bnf.py, 3 par catégorie de prix × éditeur) : lus une seule fois (trouvé ou absent : définitif), une erreur est retentée après un jour et ne remplace jamais un prix trouvé. Le tarif d'une catégorie (médiane des témoins) est calculé à la lecture (`catalog.bnf_tariffs`), sans table dédiée.
Donnée publique, recalculable : non incluse dans la sauvegarde personnelle.

## v16 — ticket GitHub d'un rapport

`bug_reports.issue_url`, `bug_reports.issue_number` : renseignés par `POST /api/reports/{id}/github`
(app/reports.py). Colonnes facultatives, aucune donnée modifiée ; migration idempotente
(`tests/test_settings_lot4.py`, inventaire identique avant/après).

## v17 — comparer les prix

`prices` : une ligne par (tome, boutique, état), la meilleure offre. Nouvelles colonnes, toutes facultatives :
`shipping` (port, NULL si inconnu), `total` (port ou frais du site compris), `seller`, `offers` (nombre d'offres
résumées : > 1 = « à partir de »), `marketplace` (1 = vendeur tiers : affiché, jamais retenu comme valeur neuve),
`detail` (précision, ou échec du dernier essai quand un prix antérieur est gardé). Une annonce d'occasion disparue
passe en `introuvable`. `price_history` est inchangée.

## v18 — nouvelles éditions

`new_editions(edition_id, series_id, found_at, dismissed)` : une ligne par édition apparue dans le catalogue
pour une série déjà lue en entier (`series.fetched_at`), écrite par `sync.store_catalog`. Les filtres
(série possédée, édition non suivie, tome récent) s'appliquent à la lecture (`app/new_editions.py`) : une
ligne peut donc exister sans être affichée. `notified` reçoit aussi `kind='edition'` (identifiant
d'édition dans `volume_id`) et `kind='cible-<seuil>-<annonce>'` (occasion sous le seuil ; `<annonce>` = empreinte de son adresse).

## v19 — surveillance des prix

`series_personal.used_target` (REAL, null = aucune alerte) : seuil d'alerte occasion d'une série en envie, par tome. Celui
d'un tome reste `todos.target_price`. eBay est ajoutée une seule fois à une liste de boutiques enregistrée (`meta.shops_v19`).
Réglages `price_watch_enabled|hours|count`, `price_cache_days` ; état du dernier passage dans `meta` (`price_watch_started`,
`price_watch_last`). Rien n'est supprimé. Retour arrière : restaurer `pre-migration-v18-*.db` avec la version précédente.
`meta.api_token` : empreinte SHA-256 et date de création du jeton d'API, retirées des copies sans secrets.

## v20 — cache des prix

`prices.tried_at`, `prices.tried_status` : dernier essai raté quand l'ancien prix est gardé (null après une lecture réussie).
L'ancienneté d'une boutique se juge sur ce dernier essai : un refus n'est pas répété avant `price_cache_days` (3 jours).
Rien n'est supprimé ; retour arrière : `pre-migration-v19-*.db` avec la version précédente.

## v21 — synchronisation avec l'application Android

- `uid` (unique, posé par un déclencheur) sur les tables à numéro automatique : les numéros diffèrent entre deux appareils, pas l'`uid`.
- `devices` (serveur) : téléphones associés, empreinte du jeton, dernier passage. Vidée des copies sans secrets.
- `sync_base` (téléphone) : dernier état commun. `sync_conflicts` (téléphone) : écarts à trancher.

Ce qui circule et la règle de chaque table sont dans `app/records.py` (`TABLES`) : **une table ajoutée au schéma ne circule que si elle
y est déclarée**. Un serveur et un téléphone de schémas différents refusent d'échanger. Rien n'est supprimé ; retour arrière :
`pre-migration-v20-*.db` avec la version précédente.

## v22 — vente des doubles

`sales(uid PK, copy_uid, volume_id, price|NULL, fees, channel, sold_at, request_id, created_at, cancelled_at, previous_status)`, plus
`copies.asking_price`, `copies.channel` et `loans.copy_uid`.

- **`sales` fait foi** : une ligne non annulée = exemplaire vendu. `sales.settle` en déduit le statut de l'exemplaire et la ligne
  `revente` du registre, après une vente, une annulation ou un échange entre appareils.
- Index uniques : `sales_active` (une vente non annulée par exemplaire), `sales_request` (une demande rejouée ne refait rien).
- Annuler remplit `cancelled_at` et rend à l'exemplaire son statut d'avant (`previous_status`) ; la ligne reste dans l'historique.
- En stock = premier exemplaire + `copies` au statut `possede` ou `a_vendre`. Le premier n'est pas dans `copies` : il ne se vend jamais.
- Reprise : chaque exemplaire déjà `vendu` reçoit une vente `reprise-<uid de l'exemplaire>`, avec son prix et sa date ; un prix inconnu
  reste vide. Montants et registre inchangés. Même identifiant sur le téléphone et le serveur, donc une seule vente après échange.
  Même reprise pour une sauvegarde personnelle ou un fichier d'avant la v22 (`migrations.adopt_sales`).
- Synchronisation : deux ventes identiques du même exemplaire n'en font qu'une ; deux ventes différentes donnent un écart à trancher.
  `request_id` ne circule pas. Deux fiches différentes peuvent aussi se contredire : tome vidé par une vente d'un côté et un retrait
  de l'autre, exemplaire vendu ici et prêté là. L'écart (`sync_conflicts`, clé `a-verifier|…`) attend un choix ; rien n'est défait avant.
  Garder un côté défait ce que l'autre a fait : vente annulée, premier exemplaire remis, ou prêt clos.
- Vente dont l'exemplaire a été supprimé ailleurs : toujours valable, signalée « à vérifier », annulable. Sa recette est une ligne
  `vente` du registre, déduite sur chaque appareil et jamais échangée.
- Sauvegarde personnelle : un exemplaire qui contredit sa vente est réaccordé ; deux ventes valables du même exemplaire, une vente en
  double ou incomplète font refuser le fichier avant toute écriture.

Serveur et téléphone doivent passer en v22 ensemble : d'ici là, l'échange est refusé, sans perte. Rien n'est supprimé ; retour arrière :
`pre-migration-v21-*.db` avec la version précédente (ventes enregistrées depuis perdues).
