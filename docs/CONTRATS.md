# Contrats du code

Ce que tout changement doit respecter : données, droits, routes. Une évolution d'un contrat se note ici et dans [DECISIONS](DECISIONS.md).

## Une collection = un fichier SQLite

- `manakura.db` ne bouge pas : c'est la collection par défaut (`db.DEFAULT`), propriété du compte historique (`registry.OWNER`).
  Les autres sont dans `DATA_DIR/collections/<16 hex>/` (base, `covers/`, `backups/`).
- `db.session()` ouvre la collection du contexte courant (`db.COLLECTION`). `with db.use(id)` en change. Un fil d'arrière-plan se
  lance avec `db.spawn`, jamais `threading.Thread`, sinon il écrirait dans la collection par défaut.
- Chemins : `db.path()` et `db.directory()`, jamais `config.DB_PATH` ni `config.DATA_DIR` pour une donnée de collection.
- `registry.session()` (`DATA_DIR/comptes.db`) : comptes, collections, membres, suivis de créateurs. Aucune donnée de collection.
- État gardé en mémoire (tâche en cours, cache, code d'association) : une entrée **par collection**.

## Requête → utilisateur, collection, rôle

- En-tête `X-ManaKura-Collection: <id>` posé par `core/api.js` sur chaque appel : la destination est celle affichée au moment du geste.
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

## Collections et comptes

| Route | Effet |
| --- | --- |
| `GET /api/collections` | `[{id, name, role, owner, archived_at, active, volumes}]` |
| `POST /api/collections` `{name}` · `PATCH /api/collections/{id}` `{name}` | créer, renommer |
| `POST /api/collections/{id}/activer` · `/archiver` · `/restaurer` | choisir, archiver, restaurer |
| `GET·PUT·DELETE /api/collections/{id}/membres[/{user_id}]` | partage `{role}` |
| `GET·POST /api/comptes`, `PATCH /api/comptes/{id}` | administration (serveur) ou profils (téléphone) |
| `GET /api/comptes/{id}/suppression` | `{name, collections, counts{volumes,copies,read,purchases,sales,loans}, unreadable, members, devices}` : quantités seulement |
| `DELETE /api/comptes/{id}` `{name}` | administrateur ou téléphone ; compte désactivé ou profil fermé, nom exact ; tout ou rien |
| `POST /api/profils/{id}/ouvrir` | téléphone seulement ; ce n'est pas une authentification |

## Exemplaires et ventes (migration v22)

- `copies` = exemplaires **en plus** du premier. Un tome possédé avec deux lignes en stock = trois exemplaires. `uid` identifie l'exemplaire.
- En stock : statuts `possede` et `a_vendre`. `vendu` = sorti.
- Colonnes : `copies.asking_price`, `copies.channel` ; `loans.copy_uid` (NULL = premier exemplaire).
- Table `sales` : `uid`, `copy_uid`, `volume_id`, `price`, `fees`, `channel`, `sold_at`, `request_id`, `created_at`, `cancelled_at`. Une seule vente
  non annulée par exemplaire (index unique partiel).
- `GET /api/ventes` ; `PUT /api/ventes/annonces` `{copies:[uid], asking_price, channel}` ; `DELETE /api/ventes/annonces` `{copies}` ;
  `POST /api/ventes` `{request_id, items:[{copy, price, sold_at, fees, channel}]}` ; `POST /api/ventes/{uid}/annuler`.
  Tout ou rien ; même `request_id` → même réponse, sans nouvel effet. Conflit → 409 avec `detail` lisible et `conflicts:[{copy, reason}]`.

## Autres routes

| Module | Préfixe |
| --- | --- |
| `app/api_transfer.py`, `app/transfer.py` | `/api/transfert/…` |
| `app/api_creators.py`, `app/creators.py` | `/api/createurs…` |
| `app/api_vault.py`, `app/vault.py` | `/api/coffre/…` |
| `app/api_releases.py`, `app/releases.py` | `/api/versions/…` |

## Pièges connus

- Toute nouvelle route figure dans la table de droits de `app/access.py` ; une action d'écriture de l'interface porte `write: true` ou `data-write`.
- Pydantic 1 sur Android : `BaseModel`, `Field`, `field_validator` viennent de `app/schemas.py`.
- Paramètres : `SETTINGS_GROUPS` (`core/nav.js`) et `SECTIONS` se tiennent ensemble ; un connecteur n'apparaît qu'à un seul endroit.
- Accueil : `home.shown` = widgets affichés, dans l'ordre ; absent = accueil simple.
- Mana : `core/mana.js` est la seule source des règles ; `announce()` avant l'écriture, `watch()` quand seul le serveur sait quels tomes changent.
- Anciens noms (base, sauvegardes, en-têtes d'un ancien client) : `app/legacy.py`, et nulle part ailleurs.
