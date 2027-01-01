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
- Contrôle central, avant toute route : collection inconnue ou interdite → 404 (existence non révélée) ; un lecteur n'obtient que la vitrine, le reste → 403 ;
  collection archivée → lecture seule (423).
- `auth.current_user(request)` → `{id, username, role, kind}` ; `auth.collection_role(user_id, collection_id)` →
  `proprietaire` | `contributeur` | `lecteur` | `None`. À l'écran : Admin, Utilisateur, Viewer. Le rôle du compte (`users.role` : `admin`, `membre`, `viewer`) fixe celui
  de toutes ses collections associées (`registry.LINKED`).
- `require_owner` : clés, envois, sauvegardes, restauration, appareils, jetons, lien public, partage. `require_admin` : comptes et sauvegarde
  complète du serveur.
- Les secrets du déploiement (Discord, SMTP, GitHub, Google Books…) ne valent que pour la collection par défaut : une autre
  collection n'écrit jamais dans le salon Discord de l'administrateur.
- `/api/status` ajoute `user`-objet `me: {id, username, role, kind}` et `collection: {id, name, role, archived}` ; champs existants inchangés.

## Collections et comptes

| Route | Effet |
| --- | --- |
| `GET /api/collections` | `[{id, name, role, owner, archived_at, active, volumes}]` |
| `POST /api/collections` `{name}` · `PATCH /api/collections/{id}` `{name}` | créer (Admin), renommer |
| `POST /api/collections/{id}/activer` · `/archiver` · `/restaurer` | choisir, archiver, restaurer |
| `POST /api/collections/{id}/deplacer` `{to, series[], check?}` | séries vers une autre collection (`app/moves.py`). Sans `check` : aperçu `{series, volumes, copies, read, loans, orders, listed, purchases, sales, doubles, joined[], blocked[{id, title, reason}], check}`. Avec celui de l'aperçu : écrit, ou 409 si l'une a changé. Écriture permise des deux côtés (404, 403, 423) |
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

## Source et profil (`app/profile_view.py`, `app/sources_diff.py`)

- Une source est comparée au **propriétaire**, pas à une collection : union de toutes les siennes, archivées comprises, jamais celles d'un autre compte. Un invité ne reçoit rien.
- `local-…` est rapproché de l'identifiant de la source par ISBN, puis par numéro dans une édition déjà rapprochée ; au moindre doute, non.
- Une collection illisible rend l'union incomplète : aucun « absent de ManaKura », aucune décision fermée.
- Décisions : `source_decisions` de la collection reliée, sous l'identifiant de la source ; toutes les collections sont relues, la plus récente compte.
- `sync.run` → `set_aside` : une série qui arrive pour la première fois et vit déjà dans une autre collection non reliée est masquée ici (`collection_removed`).
- Les connecteurs se disent coupés en lecture seule : lire leur état dans une autre collection passe par `profile_view.plainly`.

## Autres routes

| Module | Préfixe |
| --- | --- |
| `app/api_transfer.py`, `app/transfer.py`, `app/transfer_format.py` | `/api/transfert/…` |
| `app/api_creators.py`, `app/creators.py` | `/api/createurs…` |
| `app/api_vault.py`, `app/vault.py` | `/api/coffre/…` |
| `app/api_releases.py`, `app/releases.py` | `/api/versions/…` |

## Vue d'ensemble

« Toutes les collections » est une vue, jamais une collection : rien n'est créé ni enregistré, et aucun identifiant ne la désigne. Côté serveur, les routes
`/api/ensemble…` sont au niveau SESSION de `app/access.py` et ne modifient aucune collection ; côté interface, `core/api.js` refuse toute écriture qui ne nomme pas la
sienne. Depuis la fiche d'une série réunie, chaque bouton écrit dans la collection de sa colonne ; dès que plusieurs l'ont, il la nomme.

- **Périmètre** : `shelves.visible`, relu à chaque appel. Une collection accessible par deux chemins compte une fois. Archivées exclues, sauf `archives=true`.
  Collection illisible : nommée dans `unavailable`, les autres répondent.
- **Un module, un rôle** : `app/shelves.py` lit (base verrouillée), `app/ensemble.py` calcule (fonctions pures), `app/api_ensemble.py` répond.
- Des séries de même titre et d'identifiants différents restent séparées tant que la personne ne les réunit pas (voir Rapprochements). Les états d'un même tome restent côte à côte, un par collection.

| Indicateur | Définition | Unité | Identifiant dédoublonné | Agrégation |
| --- | --- | --- | --- | --- |
| Possessions | tomes possédés, un par collection qui l'a | tome × collection | aucun | somme |
| Tomes, éditions, séries différents | au moins un tome possédé quelque part | tome, édition, série | identifiant du tome, de l'édition, de la série | union |
| Possessions lues, à lire | tome possédé et lu (ou non) dans la même collection | tome × collection | aucun | somme |
| Part lue | possessions lues ÷ possessions ; « — » sans possession | % | aucun | recalculée, jamais moyennée |
| Manquants, prêtés, doubles | comme dans chaque collection | tome ou exemplaire | aucun | somme |
| Valeur neuve | prix neuf × exemplaires | € | aucun | somme |
| Acquis, lectures, dépenses, reventes | réponse de `stats.overview` de chaque collection | tome, € | aucun | somme ; un achat noté dans deux registres compte deux fois, sauf décision contraire |
| Par genre | une série compte dans chacun de ses genres | — | — | les lignes ne s'additionnent pas |

Mana, expérience, parcours et classe appartiennent à une collection : la vue d'ensemble ne les réunit pas.

## Personnage (`app/characters.py`)

Une collection = un personnage. Son nom est facultatif ; classe, niveau et caractéristiques sont calculés par l'interface.

- `POST /api/personnage/records` accepte `{ranks, awards}` pour la collection active. Conserve le meilleur rang par édition et la première date de chaque distinction. Les constats viennent du client.
- `POST /api/personnage/voie` accepte `{archetype, title, base, revision}`. La révision correspond au nombre de chapitres. Le serveur vérifie le niveau, la voie et la révision. Un conflit renvoie 409. Les deux écritures suivent les droits de modification du personnage.
- `GET /api/personnages` (session) : une entrée par collection visible, archivées comprises :
  `{id, name, role, owner, archived, shared, unavailable, character, feminine, identity, owned, read, series: [{id, demographic, genres, owned, read}], mana}`.
  Les gestionnaires reçoivent aussi `chapters` et `records`.
  `owned` et `read` sont des nombres de tomes ; seules les séries avec un tome possédé y figurent. Collection illisible : `unavailable`, tout le reste à `null`,
  les autres répondent.
- `mana` : `{charge, gain, potions, history: [{on, potions}]}`. Tout est en **pour cent de la réserve** : aucun montant ni budget n'en sort. `charge` : ce qui reste aujourd'hui.
  `gain` : zéro. Une entrée de repos porte `potions: 0`. `potions` : celles du mois. `history` : toutes, par jour. Une réserve vaut le budget du mois (`purchases.month_budgets`), ou 100 € sans budget.
  Lignes `achat`, `port` et `remboursement` du registre, à leur date ; une ligne sans date, à venir ou notée un autre mois que le sien ne compte pas ; le jour retenu est celui de la saisie. L'interface en fait des points selon le niveau.
  Règles et exemples : [personnage](personnage/README.md#mana).
- **Viewer** : `read` et `mana` à `null`, à tous les niveaux, sans être calculés. Son téléphone lit la dernière vitrine reçue (qui porte `character` et `demographic`), jamais
  l'ancienne base d'un droit retiré. Le lien public ne montre ni nom de personnage, ni dépense, ni lecture.
- Le booléen `feminine` des fiches disponibles sélectionne le portrait féminin. Par défaut, le style est masculin. Une écriture sans ce champ conserve le choix précédent.
- `PUT /api/personnage` `{name, feminine?}` → `{character}` : écriture (Admin et Utilisateur ; Viewer → 403, archivée → 423). Espaces réunis, 40 caractères au plus (422) ; `null` ou vide
  efface. Rejouée, elle n'écrit rien.
- **Rangement** : fiches `character_name` et `character_feminine` de la table `settings`, sans migration. Un téléphone et un serveur de schémas différents n'échangent plus (409) : une table de plus
  aurait arrêté la synchronisation avec la 0.20 jusqu'à la mise à jour des deux. Ici, la 0.20 garde la fiche, la transmet et la sauvegarde sans la lire. Deux noms donnés de chaque
  côté : un écart à trancher.

## Rapprochements

ManaKura signale, la personne décide. `app/matches.py` range ses décisions avec son compte (`meta` de `comptes.db`), jamais dans une collection.

- **Séries jumelles** : même titre, identifiants différents, collections différentes. Réunir ou laisser distinctes ; à la main aussi, depuis la fiche. Deux séries d'une même
  collection ne se réunissent pas. Les tomes se rejoignent par édition et numéro ; chaque collection garde ses identifiants (`own`, `volume`).
- **Achats identiques** : même montant, même jour, même tome ou libellé. Compter une fois (dans la vue réunie seulement), deux achats, ou retirer le montant de l'une des
  collections : seule action qui en modifie une, après confirmation.
- « Revoir » oublie une décision. Un compte effacé emporte les siennes.

## Enregistrer d'abord ici (`core/offline.js`, `core/local-writes.js`)

Navigateur seulement : dans l'application Android, la base est déjà sur le téléphone.

- **Lesquelles** : possession, lecture, « lu jusqu'au », suivi, modification et retrait dans la liste d'achats. Une écriture n'y entre que si elle se rejoue sans second
  effet et si son résultat se calcule ici. Achats, ventes, prix, prêts et notes attendent le serveur, seul à connaître le registre.
- **Ordre** : rangée sur l'appareil, affichée, puis envoyée. La page attend la réponse 0,8 s au plus ; ensuite, l'envoi continue sans elle, puis reprend toutes les 30 s et au
  retour du réseau. Chaque écriture nomme sa collection : en changer n'attend pas.
- **Relecture** : une réponse du serveur partie avant une écriture la reçoit par-dessus (`localWrites`).
- **Jour** : le corps porte `day`, jour du geste. Le serveur le garde comme date de lecture ou d'acquisition s'il est passé.
- **Annuler** : pas encore partie, l'écriture quitte la file ; déjà traitée, on rend au serveur l'état d'avant, dans la collection du geste ; réponse perdue, l'inverse prend sa
  place dans la file. La file se relit avant chaque envoi : une écriture annulée ne part pas.
- **Indisponible** : une collection en 503 attend sans retenir les autres. 401, 412, 429, 502, 504 : toute la file attend.
- **Refus** : l'écran revient à ce que dit le serveur ; si la page n'attend plus, le refus rejoint la liste du bandeau.
- `noQueue: true` réserve une écriture au serveur ; `background: true` est réservé à la file.

## Changement de collection (`core/collections.js`)

- La nouvelle collection est lue **avant** d'être affichée ; un échec laisse l'ancienne en place. Le nom et les chiffres changent ensemble.
- `core/api.js` numérote chaque portée : une réponse partie de l'ancienne est rejetée (`ScopeChanged`). Une écriture garde la collection où elle est née, comme
  l'« Annuler » de son message.
- Pendant le remplacement, la page est figée et ses fenêtres fermées ; une action qui a commencé à écrire (`guard`) finit dans sa collection.
- Un cache de page propre à une collection se vide par `onScope` ; une copie sur l'appareil porte le nom de sa collection.
- Une collection absente de la liste reçue est traitée comme un accès retiré : une autre s'ouvre, ses copies hors ligne sont effacées.

## Classe d'une collection

Purement visuelle : aucun effet sur un autre chiffre, ni sur le niveau. Rien n'est enregistré, tout est recalculé.

- **Règles = données** : `static/v4/classes/01-bases.json` à `04-bonus.json`, remplaçables sans toucher au code si `version` est la même dans les quatre.
- `core/classes.js` calcule (fonctions pures), `core/class-rules.js` charge, `core/characters.js` réunit collections, règles et calcul.
- Base : démographie de plus de la moitié des séries reconnues, sinon « mixte ». « mixte » ne vote pas. Moins de séries que `seuil` : « Apprenti ». Aucune démographie
  reconnue : « Aventurier ».
- Archétype : une série = une voix, partagée entre ses archétypes selon le poids le plus fort de chacun. Égalité ou aucun genre reconnu : la base seule.
- Matrice absente ou incohérente : seul ce qui en dépend s'éteint. Sans bases, « Classe indisponible » ; la navigation ne dépend d'aucune matrice.
- Référence : `tests/fixtures/classes-reference.json`, rejouée par `tests/e2e/test_v4_collections.py`.

## Pièges connus

- Toute nouvelle route figure dans la table de droits de `app/access.py` ; une action d'écriture de l'interface porte `write: true` ou `data-write`.
- Pydantic 1 sur Android : `BaseModel`, `Field`, `field_validator` viennent de `app/schemas.py`.
- Paramètres : `SETTINGS_GROUPS` (`core/nav.js`) et `SECTIONS` se tiennent ensemble ; un connecteur n'apparaît qu'à un seul endroit.
- Accueil : `home.shown` = widgets affichés, dans l'ordre ; absent = accueil simple.
- XP, butin, rangs des pouvoirs et chemins : `core/mana.js` est la seule source des règles ; niveau : `core/level.js` ; caractéristiques : `core/traits.js` et `classes/05-caracteristiques.json` ; statut du mana : `core/mana-status.js`. `announce()` avant l'écriture, `watch()` quand seul le serveur sait quels tomes changent.
- Anciens noms (base, sauvegardes, en-têtes d'un ancien client) : `app/legacy.py`, et nulle part ailleurs.
