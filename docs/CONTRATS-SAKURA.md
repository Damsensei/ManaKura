# Contrats du chantier Sakura (26 décembre 2026)

Décisions partagées entre les quatre responsables. Le coordinateur arbitre et tient `PROGRESS`, `BACKLOG`, `HANDOVER-CODEX`.

## Une collection = un fichier SQLite

- `mangatrack.db` ne bouge pas : c'est la collection par défaut (`db.DEFAULT`), propriété du compte historique (`registry.OWNER`).
  Les autres sont dans `DATA_DIR/collections/<16 hex>/` (base, `covers/`, `backups/`).
- `db.session()` ouvre la collection du contexte courant (`db.COLLECTION`). `with db.use(id)` en change. Un fil d'arrière-plan se
  lance avec `db.spawn`, jamais `threading.Thread`, sinon il écrirait dans la collection par défaut.
- Chemins : `db.path()` et `db.directory()`, jamais `config.DB_PATH` ni `config.DATA_DIR` pour une donnée de collection.
- `registry.session()` (`DATA_DIR/comptes.db`) : comptes, collections, membres, suivis de créateurs. Aucune donnée de collection.
- État gardé en mémoire (tâche en cours, cache, code d'association) : une entrée **par collection**.

## Requête → utilisateur, collection, rôle

- En-tête `X-MangaTrack-Collection: <id>` posé par `core/api.js` sur chaque appel : la destination est celle affichée au moment du geste.
  `?collection=<id>` pour une adresse ouverte sans script (image, téléchargement). À défaut, la collection active de l'utilisateur.
- Contrôle central, avant toute route : collection inconnue ou interdite → 404 (existence non révélée) ; écriture par un lecteur → 403 ;
  collection archivée → lecture seule (423).
- `auth.current_user(request)` → `{id, username, role, kind}` ; `auth.collection_role(user_id, collection_id)` →
  `proprietaire` | `contributeur` | `lecteur` | `None`.
- `require_owner` : réglages, clés, connecteurs, sauvegardes, restauration, appareils, jetons, partage. `require_admin` : comptes et sauvegarde
  complète du serveur.
- Les secrets du déploiement (Discord, SMTP, GitHub, Google Books…) ne valent que pour la collection par défaut : une autre
  collection n'écrit jamais dans le salon Discord de l'administrateur.
- `/api/status` ajoute `user`-objet `me: {id, username, role, kind}` et `collection: {id, name, role, archived}` ; champs existants inchangés.

## Collections et comptes (agent 2)

| Route | Effet |
| --- | --- |
| `GET /api/collections` | `[{id, name, role, owner, archived_at, active, volumes}]` |
| `POST /api/collections` `{name}` · `PATCH /api/collections/{id}` `{name}` | créer, renommer |
| `POST /api/collections/{id}/activer` · `/archiver` · `/restaurer` | choisir, archiver, restaurer |
| `GET·PUT·DELETE /api/collections/{id}/membres[/{user_id}]` | partage `{role}` |
| `GET·POST /api/comptes`, `PATCH /api/comptes/{id}` | administration (serveur) ou profils (téléphone) |
| `POST /api/profils/{id}/ouvrir` | téléphone seulement ; ce n'est pas une authentification |

## Exemplaires et ventes (agent 2) — migration v22, la seule de ce chantier pour les collections

- `copies` = exemplaires **en plus** du premier. Un tome possédé avec deux lignes en stock = trois exemplaires. `uid` identifie l'exemplaire.
- En stock : statuts `possede` et `a_vendre`. `vendu` = sorti.
- Colonnes : `copies.asking_price`, `copies.channel` ; `loans.copy_uid` (NULL = premier exemplaire).
- Table `sales` : `uid`, `copy_uid`, `volume_id`, `price`, `fees`, `channel`, `sold_at`, `request_id`, `created_at`, `cancelled_at`. Une seule vente
  non annulée par exemplaire (index unique partiel).
- `GET /api/ventes` ; `PUT /api/ventes/annonces` `{copies:[uid], asking_price, channel}` ; `DELETE /api/ventes/annonces` `{copies}` ;
  `POST /api/ventes` `{request_id, items:[{copy, price, sold_at, fees, channel}]}` ; `POST /api/ventes/{uid}/annuler`.
  Tout ou rien ; même `request_id` → même réponse, sans nouvel effet. Conflit → 409 avec `detail` lisible et `conflicts:[{copy, reason}]`.

## Autres routes

| Module | Responsable | Préfixe |
| --- | --- | --- |
| `app/api_transfer.py`, `app/transfer.py` | 3 | `/api/transfert/…` |
| `app/api_creators.py`, `app/creators.py` | 3 | `/api/createurs…` |
| `app/api_vault.py`, `app/vault.py` | 4 | `/api/coffre/…` |
| `app/api_releases.py`, `app/releases.py` | 4 | `/api/versions/…` |

## Qui écrit quoi

| Responsable | Fichiers |
| --- | --- |
| Coordinateur | `app/main.py` (hors contrôle d'accès), `docs/PROGRESS.md`, `docs/BACKLOG.md`, `docs/HANDOVER-CODEX.md`, licence |
| 1 Interface, documentation | `app/static/*.html`, `theme.js`, `style.css`, `v4/css/**`, `core/ui.js`, `core/nav.js`, `core/router.js`, `main.js`, `parametres.js`, pages existantes non citées ailleurs, `README.md`, `docs/**` restants, `CHANGELOG.md`, `tools/` |
| 2 Données, droits | `app/db.py`, `registry.py`, `auth.py`, `migrations.py`, `records.py`, `link.py`, `devices.py`, `purchases.py`, `ledger.py`, `catalog.py`, `valuation.py`, `stats.py`, `scheduler.py`, `sync.py`, `jobs.py`, `core/api.js`, `core/offline.js`, `core/store.js`, `sw.js`, contrôle d'accès de `main.py`, `parametres-collections.js`, `collection-ventes.js`, `serie-tome.js`, `magasin.js` |
| 3 Échanges, suivi | `transfer.py`, `creators.py`, `imports` existants (`library.py`, `mangacollec.py`, `sheet.py`), `exports.py`, `notify.py`, connecteurs, `parametres-transfert.js`, `createur.js`, `collection-createurs.js` |
| 4 Android, distribution | `android/**`, `vault.py`, `releases.py`, `backup.py`, `dbcopy.py`, `mobile.py`, `updates.py`, `phone.py`, `core/android.js`, `parametres-sauvegardes.js`, `parametres-aide.js`, `parametres-synchro.js`, `Dockerfile`, `compose.yml`, `.github/workflows/` |

Besoin d'un changement dans le fichier d'un autre : `Edit` ciblé de quelques lignes si c'est un simple branchement (import, lien, appel),
sinon le signaler dans le bilan. Relire le fichier juste avant : un autre responsable travaille peut-être dessus.
Chacun crée ses propres fichiers de test et sa propre feuille `css/pages/<page>.css`, avec les jetons et composants existants.
