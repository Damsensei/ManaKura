# API 4.0 (livrée par le lot L1) — référence pour le front

Toutes les routes : session requise ; écritures avec `X-Requested-With: fetch`. Erreurs 422 : `detail` en français (+ `errors[]`).

- `GET /api/data` (ETag faible, 304) : collection complète ; chaque tome : `state` (possede|autre_edition|manquant|a_paraitre|date_inconnue|non_suivi), `read`, `read_at` (date de lecture), `read_on` (jour où elle a été notée), `loaned_to`, `order_status` (null|commande|precommande), `paid` (registre), `price_new`, `price_source`, `in_todo`… **`related`/`universe` ne sont plus dans le payload** (→ fiche).
- `GET /api/series/{id}/sheet` → `{series:{id,title,type,genres,authors:[{id,name,role}],alt_titles,synopsis,synopsis_source,status_label,cover,score,years}, in_collection, removed, progress:{owned,released,read,missing,upcoming,completion,read_rate}, editions:[édition + in_collection, volumes[], boxes[]], upcoming[], related[], universe[], purchases:{orders,history,received}, spending{paid,…}, completion_cost, personal:{rating,note,priority,favorite}, lists[]}` ; 404 si inconnue.
- `PUT /api/series/{id}/personal {rating?,note?,priority 1-3?,favorite?}` (partiel).
- Lecture : `POST /api/volumes/{id}/read {read, read_at?}` ; `POST /api/volumes/{id}/read-until {read}` (1→N lus / N→fin non lus) ; `GET /api/reading` (listes + stats) ; `POST|DELETE /api/reading/queue/{edition_id}` ; `PUT /api/reading/queue {edition_ids}`.
- Possession : `PUT /api/volumes/{id}/owned {owned}` et `POST /api/editions/{id}/owned-range {numbers:"3-12", owned}` renvoient `undo`, à transmettre tel quel à `POST /api/owned/undo` pour revenir à l'état d'avant ; `POST /api/volumes/{id}/buy {price?,purchased_at?,shop?,condition?,extra_copy?}` → `{mode, ref, owned, paid}` (achat direct, 422 si déjà possédé sans extra_copy) ; exemplaires `GET /api/volumes/{id}/copies`, `POST /api/copies`, `PATCH|DELETE /api/copies/{id}`.
- Éditions/séries locales : `POST /api/local/series/create`, `POST /api/series/{id}/editions`, `POST /api/local/editions/{id}/volumes {number? | numbers?:"4-6", release_date?, isbn?, owned, paid_price?}` → `{volume_id, number, volumes}` (toute édition ; 422 si un numéro y est déjà), `POST /api/volumes/{id}/doublon {into}` (tome ajouté à la main = tome `into` de la source ; `null` : deux tomes différents ; cas à trancher dans `doubles` de `GET /api/series/{id}/sheet`), suppression d'un tome ajouté à la main : `GET /api/volumes/{id}/suppression` → `{refused, lost, check}`, `DELETE /api/volumes/{id}?check=` → `{undo, number}` (422 si refusé ou modifié depuis), `POST /api/volumes/suppression/{undo}/annuler` (404 après un redémarrage ou cinq autres suppressions), `PUT /api/editions/{id}/follow {following}`, corrections `PUT /api/catalog/{series|edition|volume}/{id} {field,value}`, `DELETE …/corrections`.
- Coffrets : `GET /api/boxes`, `POST /api/boxes {edition_id,title,numbers,price?,paid_price?,purchase_date?,shop?,owned}`, `PUT /api/boxes/{id}/owned`.
- Liste d'achats : `GET /api/todos` (`target_hit` : `{target, price, shop, name, condition, url, checked_at}` si une offre **d'occasion** de moins de 7 jours atteint le seuil, sinon null ; `best` : `{neuf?, occasion?}`, offre la moins chère de chaque état `{price, shop, name, url, offers, checked_at}`) ; `POST /api/todos` (statut a_acheter seulement) ; `POST /api/todos/bulk` (≤ 5 000) ; `PATCH /api/todos/{id}` (prix, boutique, note, priorité, cadeau — **jamais le statut**, 422) ; `POST /api/todos/{id}/order {ordered_at?,price?,shipping?,shop?,order_ref?,condition?}` → `{status:"commande"|"precommande", expected_at}` ; `POST …/receive {received_at?,price?}` ; `POST …/cancel` ; `POST …/refund {amount, refunded_at?}` ; `PUT …/target {target_price}` ; `DELETE /api/todos/{id}`.
- Registre : `GET /api/ledger?from=&to=` → `{totals:{paid,purchases,shipping,refunds,resale,net,lines}, lines[], by_month[]}` ; `POST /api/ledger {kind,amount,booked_on,label,shop?,volume_id?}` ; `DELETE /api/ledger/{id}` (manuelles).
- Budget : `GET /api/budget/overview?month=` (`budget_configured` : false tant qu'aucun budget mensuel n'a été saisi — montants budgétaires alors à 0, afficher « Définir mon budget » ; paid, committed, estimated, remaining, available, refunds, resale, carry_over, exceptional, strict, `orders{count,amount}`, `preorders{count,amount,this_month}`, `shipping`, forecast[12]{month,count,cost,estimated_prices,preorders,committed}, history[12], annual, series_budgets, completion_cost, unknown_prices) ; `GET|POST /api/budgets`, `DELETE /api/budgets/{id}` ; réglages `PUT /api/settings {monthly_budget, budget_strict, budget_carry_over, shipping_per_order}` ; `GET|PUT /api/settings` renvoient `monthly_budget` (**null** si jamais saisi ; plus de 60 € par défaut) et `budget_configured` (calculé : une valeur est enregistrée ; une base existante qui avait enregistré 60 € le garde). Payé : chaque ligne du registre a une date de débit (date d'achat, sinon date de saisie ; migration v9), donc Stats, Budget, Accueil, `/api/ledger` et `sheet.spending` concordent.
- Plan : `POST /api/plan {budget?, strategy: equilibre|sorties|completer|economies, include_shipping, discover?: false, cart:[volume_ids]}` → `{available, shipping, strict, forecast:{budget,configured,months[12],undated}, discover: null|{found,ideas[{title,because}]}, plan:{label,items[{id,series_id,series,edition,number,image,release_date,price,price_known,why}],total,left,count,estimated_prices,skipped[]}, alternatives, cart:{lines[{id,label,price,status}],total,remaining_after,over_budget}}`. `forecast.months` = `forecast` de `/api/budget/overview`. `discover: true` : premier tome des séries recommandées (AniList, sans requête), `alternatives` vide.
- État d'un tome (`volumes[].state` de `/api/data`) : `possede`, `autre_edition` (non possédé ici, mais même numéro possédé dans une autre édition de même découpage : `owned_elsewhere` = son nom ; ni manquant ni proposé, sauf s'il est dans la liste d'achats — `app/same_volume.py`), `manquant`, `a_paraitre`, `date_inconnue`, `non_suivi`. Édition : `owned_elsewhere` = nombre de ces tomes.
- Stats : `GET /api/stats?from=&to=&publisher=&kind=&series=` → `filters, overview, collection, finance, reading, by_author, by_publisher, by_kind, by_edition, timeline, progression` (+ by_series, by_type, by_year).
- Listes : `GET /api/lists?kind=`, `POST /api/lists {kind:favoris|collection|filtre,name,payload?}`, `GET|PUT|DELETE /api/lists/{id}`, `POST /api/lists/{id}/items {items:[{ref_kind,ref_id}]}`, `DELETE /api/lists/{id}/items?ref_kind=&ref_id=`. Préférences : `GET|PUT /api/preferences` (JSON libre ≤ 20 000 car.).
- Autres : `GET /api/isbn/{isbn}` (tome du catalogue), `GET /api/isbn/{isbn}/identify` (connecteurs), `GET /api/volumes/{id}/shops` (liens + prix relevés), `GET /api/discover/{anilist_id}`, `GET /api/recommendations`, `GET /api/catalog/search?q=`, `GET /api/calendar`, `POST /api/sync`, `GET /api/status`, `GET /api/connectors`.
- Recherche universelle et règle « collection = possession » : `GET /api/catalog/search?q=` renvoie aussi `owned` (tomes possédés), `following`, `removed` par série ; `POST /api/catalog/online/adopt {title, authors?, publisher?, type_name?, released, total?, cover? (https), anilist_id?, follow=true, owned=""}` → `{series_id, edition_id, created, followed, volumes[{id,number}]}` (réutilise la série locale de même `anilist_id` ou de même titre normalisé ; jamais de possession implicite, `owned` seulement via « Je possède déjà des tomes ») ; `POST /api/series/{id}/todos {numbers:"1-3", edition_id?}` → `{added, added_numbers, skipped_numbers, missing_numbers}` (liste d'achats « à acheter », sans suivi ni possession ; 404 série inconnue, 422 numéros illisibles). `GET /api/stats` : `overview.editions_owned` (éditions avec au moins un tome possédé).
- Import CSV/Excel (`POST /api/import/csv|xlsx?preview=`) : en plus de la possession, reprend les colonnes **Lu** (+ « Date de lecture »), **Prix payé** (+ « Date d'achat » ou « Ajouté le » ; au registre comme prix du premier exemplaire, seulement si le tome n'a encore rien de payé, sinon conflit listé), **Emplacement** et **Note**. Réponse (aperçu et import) : `personal{read,paid,location,note}` (nombre de tomes concernés), `personal_conflicts[]` (prix non importés), `ignored_columns[]` (en-têtes non reconnus, jamais ignorés en silence). Lu n'est jamais retiré par l'import.
- Application Android, public : `GET /api/mobile` (`app`, `version`, `sync`, `apk` ou null ; `apk` : `{version, code, schema, sha256, size, url}`, `code` et `schema` null si inconnus) et `GET /telecharger/ManaKura.apk`.
- Synchronisation, côté serveur (`app/devices.py`) : `GET /api/appareils`, `POST /api/appareils/code` → `{code, minutes}`, `DELETE /api/appareils/{id}` (session) ; `POST /api/appareils/associer {code, name}` → 201 avec le jeton (public, code à usage unique ; 403 code inconnu, 429 trop d'essais). Avec `Authorization: Bearer <jeton>` seulement : `/api/appareils/echange/` `comparer` (empreintes ; 409 si les versions de données diffèrent), `lire`, `ecrire` (412 si une fiche a changé entre-temps), `couvertures`, `couverture/{name}`, `moi` (DELETE : se retirer).
- Synchronisation, côté qui appelle (`app/link.py`) : l'application, ou l'Admin d'un serveur relié à un autre (403 sinon) ; `GET /api/liaison` donne aussi `allowed` et `hub {name, origin, here}`. Routes : `GET|POST|DELETE /api/liaison`, `POST /api/liaison/verifier {url}`, `POST /api/liaison/echanger {answer?: garder|suivre}`, `GET /api/liaison/conflits` → `[{table, key, label, deleted, fields, effects{telephone, serveur}}]` (`effects` : ce que fait chaque choix), `POST /api/liaison/conflits {choice, table?, key?}`.
- Hors ligne : `/sw.js` contient la version des fichiers (nom du cache) et la liste à pré-cacher (page, ressources, tous les modules et feuilles v4) ; au retour du réseau, un écran en erreur est relancé automatiquement.

## Collection visée et droits (app/access.py)

- En-tête `X-ManaKura-Collection: <id>` sur chaque appel, ou `?collection=<id>` pour une adresse ouverte sans script. Absent : dernière
  collection choisie (anciens clients inchangés).
- 404 collection inconnue ou fermée ; 403 rôle insuffisant ; 423 écriture dans une collection archivée ; 503 collection illisible.
- `GET /api/status` → `me: {id, username, role, kind}` et `collection: {id, name, role, archived}`.

## Collections, partage et comptes (app/api_collections.py)

- `GET /api/collections` → `[{id, name, role: proprietaire|contributeur|lecteur, owner, archived_at, active, volumes, unavailable, shared}]` (`shared` : ouverte à au moins une autre personne ; `unavailable` : fichier illisible, `volumes` null).
- `POST /api/collections {name}` → **201** (Admin seulement, sinon 403 ; ne change pas la collection affichée ; 409 au-delà de 50) ; `PATCH /api/collections/{id} {name}`.
- `POST /api/collections/{id}/activer|archiver|restaurer` → la collection ; 409 en archivant sa dernière collection ouverte.
- `GET /api/collections/{id}/membres` → `[{id, username, role, added_at}]` ; `PUT …/membres/{identifiant ou nom exact} {role: contributeur|lecteur}` ;
  `DELETE …/membres/{user_id}` (retrait par le propriétaire, ou départ du membre).
- `GET /api/comptes` → avec `collections [{id, name}]` associées par vous et `others` (combien d'autres) ;
  `POST /api/comptes {username, password (10 min.), role: admin|membre|viewer, collections?, color?}` → **201** ;
  `PATCH /api/comptes/{id} {username?, password?, role?, collections?, disabled?, color?}`. Administrateur seulement. `membre` et `viewer` demandent au moins une collection (422). Mot de passe changé ou compte désactivé :
  sessions fermées. 409 : nom pris, ses propres droits, compte principal.
- `revoke_accesses: true`, avec `password` ci-dessus ou dans `POST /api/account/password {current, new, revoke_accesses?}` : coupe aussi jeton d'API,
  calendrier, liste cadeaux, lien public et téléphones du compte → `revoked {api_token, calendar, gift, showcase, devices, unreadable}`. Faux par défaut.
- `POST /api/comptes/{id}/invitation` → **201** `{code, days}` (Admin) : rattache un téléphone à ce compte, un seul usage ; remplace la précédente.
- `POST /api/appareils/rejoindre {code, name}` (public, invitation valide) → **201** `{account, collections [{id, name, role, token}]}` ; 403 invitation sans valeur, 429 trop
  d'essais. Côté téléphone : `POST /api/liaison/rejoindre {url, code, name, fingerprint?}`.
- Avec un compte, deux temps. `POST /api/appareils/connexion {username, password}` (public, mêmes limites que `/api/login`) → `{account, ticket, can_create, collections [{id, name, role}]}` ; ticket de 10 minutes, à
  usage unique, qui n'ouvre rien d'autre. `POST /api/appareils/rattacher {ticket, name, collections[], create?}` → **201**, même réponse que `rejoindre`, la collection créée en premier ; 403 ticket expiré ou création
  refusée, 404 collection inconnue de ce compte. Côté appelant : `POST /api/liaison/connexion {url, fingerprint?, username, password, collection}` puis `POST /api/liaison/rattacher {collection, here: creer|<id>|null, receive[], name}`.
- `GET|PUT /api/serveur/options {members_create}` (Admin) : un Utilisateur peut déposer ses collections. `GET /api/mobile` porte `accounts` (connexion par compte possible) et `instance` (un serveur s'y reconnaît).
- Jeton du téléphone : `GET /api/appareils/compte`, `GET /api/appareils/vitrine`.
- Téléphone : mêmes routes pour les profils, sans mot de passe ; `POST /api/profils/{id}/ouvrir` change de profil (404 sur un serveur).

## Vitrine (app/vitrine.py, app/api_vitrine.py)

- `GET /api/vitrine` → `{today, series [{id, title, type, demographic, authors, genres, publishers, cover, owned, missing, upcoming, missing_numbers, editions [{…, volumes [{id, number, title,
  state, release_date, isbn, image}]}]}], summaries {série: {text, source, url}}}` ; `ETag`. Seule lecture ouverte à un Viewer, avec `/api/status` (réduit), ses préférences et les couvertures.
- `GET /api/vitrine/lien` → `{token}` ; `POST /api/vitrine/lien {action: create|disable}` : propriétaire seulement. Page publique : `GET /vitrine/{token}?q=&manquants=`, 404 si fermée.

## Toutes les collections et personnages (app/api_ensemble.py)

Session requise, sans collection visée ; aucune de ces routes ne modifie une collection. Définitions : [CONTRATS](CONTRATS.md#vue-densemble). `archives=true` ajoute les archivées. Chaque réponse
`/api/ensemble…` porte `today`, `collections` (lues) et `unavailable` (illisibles).

- `GET /api/ensemble` → `archived` (nombre), `totals`, `each: {id: chiffres}`.
- `GET /api/ensemble/series?q=&etat=tous|a-lire|lus|manquants|partagees&genre=&tri=titre|possessions|ajout&collection=<id>&page=` →
  `{total, page, pages, genres, items}` ; chaque entrée de `items[].collections` porte `series`, l'identifiant dans cette collection. `collection` se répète ; 404 si l'une
  n'est pas accessible, 422 filtre ou tri inconnu.
- `GET /api/ensemble/series/{id}` → `{id, title, cover, cover_collection, holders, own: {collection: id de la série}, editions: [{…, volumes: [{…, states:
  [{collection, volume, owned, read, …}]}]}]}`. Pour écrire : `volume` avec l'en-tête de sa `collection`.
- `GET /api/ensemble/stats?from=&to=&publisher=&kind=&demographic=` → `totals`, `each`, `acquired`, `read_in_period`, `finance`, `timeline`, `by_publisher`, `by_kind`,
  `by_demographic`, `choices`, `merged: {purchases, amount}` (achats comptés une seule fois). Mêmes filtres que `GET /api/stats`.
- `GET /api/ensemble/rapprochements` → `series: [{ids, title, sides}]` et `purchases: [{ids, amount, booked_on, label, sides: [{collection, line, …}]}]` à trancher,
  `decided: {series, purchases}`.
- `PUT /api/ensemble/rapprochements` `{kind: series|depenses, ids, choice: reunir|distinct|oublier}` : décision de la personne. 404 élément inaccessible, 409 une
  collection contient les deux séries, 422 choix inconnu.
- `day` (AAAA-MM-JJ, facultatif) dans `PUT …/owned`, `POST …/read` et `POST …/read-until` : jour d'un geste envoyé plus tard ; ignoré s'il n'est pas passé.
- `POST /api/ledger/{id}/retirer` (dans une collection) : efface le montant d'un achat ; le tome reste possédé. 422 si ce n'est pas un achat.
- `GET /api/personnages` et `PUT /api/personnage` (app/characters.py) : champs, droits et calculs dans [CONTRATS](CONTRATS.md#personnage-appcharacterspy).

`GET /api/data` ajoute `kind_ids` à chaque édition, dans l'ordre de `kinds`.

## Vente des doubles (app/api_sales.py, app/sales.py)

Un exemplaire est désigné par `copy`, son `uid`. Tout ou rien : au premier refus, **409** `{detail, conflicts: [{copy, reason}]}` et rien n'est écrit.

- `GET /api/ventes` → `{copies[…, uid, status, asking_price, channel, stock, blocked], sales[…, uid, copy, price, fees, net, channel, sold_at, cancelled_at, copy_exists, lent, check], summary{doubles, listed, asking, sold, revenue, fees, net, unknown_price, to_check}}`.
  `blocked` : raison qui empêche la vente, sinon null. `check` : raison de vérifier une vente (exemplaire supprimé ou prêté ailleurs), sinon null.
  `revenue` null : aucun prix connu. `net` retire les frais des ventes au prix inconnu, comme le registre ; null si rien n'est connu.
- `PUT /api/ventes/annonces {copies[1-500], asking_price?, channel?}` → `{listed}` ; `DELETE /api/ventes/annonces {copies}` → `{withdrawn}`. L'exemplaire reste en stock.
- `POST /api/ventes {request_id (8-80), items[{copy, price?, sold_at?, fees?, channel?}]}` → `{sales[]}`. Même `request_id` et même contenu : même réponse, sans nouvel
  effet ; `cancelled_at` est rempli si la vente a été annulée depuis. Même `request_id`, contenu différent : 409. Date qui n'existe pas : 422.
  `price` absent : inconnu, aucune recette au registre ; ses frais y sont une dépense (`port`, « Frais de vente »).
- `POST /api/ventes/{uid}/annuler` → `{copy, volume_id, stock}` ; répétable, même si l'exemplaire n'existe plus. 404 vente inconnue.
- `GET /api/volumes/{id}/copies` : chaque exemplaire porte `uid`, `sale` et `lent`. `PATCH /api/copies/{id} {status: "vendu"}` passe par les mêmes contrôles ;
  `DELETE /api/copies/{id}` : 409 si l'exemplaire est vendu ou prêté.
- `POST /api/loans {…, copy_uid?}` : exemplaire prêté ; absent = le premier.

## Payé réel et valeur estimée (app/valuation.py, app/pricing.py)

Deux montants **distincts, jamais additionnés** : « Payé réel » = registre `ledger` (inchangé) ; « Valeur actuelle estimée »
(fictive) = prix public neuf des tomes possédés (+ exemplaires supplémentaires possédés). Valeur d'un tome : 1) prix neuf relevé
sur une boutique configurée (le plus récent ; `source: "boutique:<id>"`), 2) prix catalogue Google Books en euros (`googlebooks`),
3) tarif BnF de sa catégorie et de son éditeur, à défaut de sa catégorie (`editeur:bnf`, `source_kind: "editeur"`, `label` :
« tarif BnF Manga poche · Kana » ; hors coffret), 4) barème fixe
de sa catégorie (`bareme:<catégorie>`, `estimated: true`). La clé `estimation` de `by_source` reste pour compatibilité
(toujours 0). Côté catalogue, `price_source` vaut alors « tarif BnF <catégorie> · <éditeur> ». Jamais MangaCollec. Le barème n'est plus modifiable :
`price_reference` et les anciens prix par défaut envoyés à `PUT /api/settings` sont ignorés.

- `GET /api/valuation?group=categorie|serie|editeur` → `{paid_total, estimated_value, difference, owned, by_source:{boutique,editeur,googlebooks,estimation,bareme:{count,value}}, unknown (tomes estimés : moyenne ou barème), coverage (% de tomes avec un prix observé), group, groups[{key,label,count,paid,value,by_source}], reference{catégorie: prix} (fixe), reference_date, reference_labels, estimated:true, note}`. Le payé non rattachable à un tome/coffret (port groupé, saisie manuelle) est dans le groupe `non_rattache` (valeur 0). 422 si groupe inconnu.
- `GET /api/volumes/{id}/prices` → `{volume_id, isbn, owned, valuation:{price,source,source_kind,date,url,category,category_label,estimated}, shops[{shop,name,condition,status,price,shipping,total,seller,offers,marketplace,url,in_stock,checked_at,cached,detail}], job:{running,started_at,finished_at,error}, googlebooks:{status,title,publisher,published,description,pages,price,currency,price_kind,url,checked_at,cached,detail}, bareme:{category,label,price,date,estimated}, connectors:{shops,googlebooks}}`. Statuts : `ok | introuvable | refuse | erreur`, plus `desactive` (connecteur coupé) et `non_releve` (jamais relevé). `refuse` = robots.txt, 401/403/429/503 ou défi anti-robot : afficher le lien `url` (jamais de contournement). Seules les boutiques **neuf** hors MangaCollec sont relevées ; une boutique dont l'URL est une recherche Google est toujours `refuse` (lien seulement). 404 si tome inconnu.
- `POST /api/volumes/{id}/prices` → **202** : « Comparer les prix » de ce tome (boutiques cochées, neuf et occasion, et Google Books), tâche de fond par tome ; 409 si ce tome est déjà en cours ou si les deux connecteurs sont coupés. Interroger le `GET` tant que `job.running`. Une boutique lue il y a moins d'une heure n'est pas relue ; 30 s au plus.
- `GET /api/volumes/{id}/prices` porte aussi `best` (« à partir de », même forme que `GET /api/todos`). Et `refresh` : `{due, possible, next_at, hours, shops[]}`, ce qu'un `POST` relirait (rien avant `price_cache_days`, 3 par défaut ; `possible` compte aussi les boutiques en erreur).
- `GET /api/prices/watch` → `{running, total, done, started_at, finished_at, error, last:{at, checked, found, refused[], waiting}|null, waiting, available}` ; `POST /api/prices/watch` → **202**, lance un passage de la surveillance ; 409 si un passage est en cours ou si le connecteur `shops` est coupé.
- `GET /api/prices/official/status` → `{running, total, done, ok, missing, errors, started_at, finished_at, error, enabled, known, not_found, categories, categories_priced, tariffs: [{category, label, publisher, price, samples}]}` : tarifs BnF par catégorie (app/bnf.py).
- `POST /api/prices/official/refresh {force?}` → **202** même forme : relève en tâche de fond les tomes témoins manquants : 3 par (catégorie, éditeur), les plus récents parus, une édition différente d'abord. Un témoin trouvé ou absent n'est jamais relu (une erreur est retentée après un jour) ; `force` relit les témoins. 409 si un relevé tourne déjà. Le connecteur `bnf` est toujours actif (`always_on` dans `GET /api/connectors` ; `PUT /api/connectors/bnf` → 422) et le planificateur lance ce relevé une fois par jour. L'interface n'expose plus de bouton (route gardée pour l'API) ; `POST /api/prices/refresh` (relevé boutiques) n'interroge pas la BnF.
- `POST /api/prices/refresh {volume_ids? | series_id?, force?}` (un seul des deux ; ≤ 50 tomes, sinon 422) → **202** `{running, total, done, ok, errors, started_at, finished_at, error, volume_ids, skipped}` : tâche de fond (tomes possédés de la série d'abord ; relevés de moins de 7 jours réutilisés sauf `force`). 409 si les deux connecteurs sont coupés ou si une tâche tourne déjà. `GET /api/prices/refresh` → état de la tâche.
- `GET /api/shops/search?q=&isbn=&shops=id1,id2&refresh=0|1` (mode magasin et comparateur, aussi hors collection ; `refresh=1` ignore le cache (`price_cache_days`) ; chaque résultat porte `match` — exactement cet ISBN — pour une recherche par ISBN ; `q` ou `isbn` requis, sinon 422) → `{query, isbn, terms, results[{shop,name,condition,status,url_recherche,results[{title,price,url,image,in_stock,isbn,condition}] (≤ 5),checked_at,cached,detail}]}`. Boutiques interrogées : celles qui ont un `search_url` (Réglages ; par défaut BDfugue, Vinted, Cultura — Decitre retirée le 26/12/2026), hors MangaCollec et Google. Requêtes en parallèle, ≈ 8 s au plus au total (`erreur` + « Délai dépassé. » au-delà) ; cache 6 h des réponses `ok`/`introuvable`. Connecteur « Boutiques » coupé : `status: "desactive"` et lien `url_recherche` seulement.
- `GET|PUT /api/settings` : `price_reference {poche, grand_format, kanzenban, collector, coffret, light_novel, artbook, manhwa, bd}` (partiel accepté, 0 < prix ≤ 1000, catégorie inconnue → 422) ; boutiques : champ `search_url` (https, `{query}`).
- `GET /api/budget/overview` : en plus, `estimated_value`, `collection.estimated_value` et `valuation{paid (tout l'historique), estimated_value, difference, by_source, unknown, coverage, owned}` ; `paid` (du mois) et `collection.paid_recorded` inchangés.
- `GET /api/stats` : `finance.estimated_value` et `finance.valuation{…, paid = finance.paid de la période}` ; la valeur suit le périmètre (éditeur, genre, série), pas la période.

## Besoins 4.1 — envies, démographie, couverture par tome (backend)

- **Envies / liste par priorité (B5)** — `GET /api/wishlist?sort=priority|release|cost` (défaut `priority` ; autre valeur → 422) → `{sort, items[], totals:{count, series, volumes, cost, estimated, by_priority[{priority, count, series, volumes, cost, estimated}]}, note}`. Éléments :
  - `kind:"series"` : série **sans aucun tome possédé**, suivie (`status:"suivie"`), marquée envie (`"envie"`) ou idée en liste d'achats (`todos` kind `suggestion`, `"a_acheter"`) ; `priority` = `series_personal.priority` (sinon celle de l'idée, sinon 2), `volumes` (tomes parus de l'édition suivie, sinon principale), `total`, `volumes_in_list` (déjà en liste comme tomes, exclus du coût), `next_release`, `cost`, `cost_estimated`, `following`, `wish`, `demographic`, `image`, `todo_id`.
  - `kind:"volume"` : tome non possédé de la liste d'achats en statut `a_acheter` ; `priority` = priorité de l'article, `todo_id`, `number`, `label`, `release_date`, `next_release` (si à paraître), `released`, `cost` (prix saisi sur l'article → `price_source:"liste"`, sinon prix connu ou barème → `boutique:<id>` | `googlebooks` | `bareme:<catégorie>`), `cost_estimated`.
  - Tri `priority` : priorité, puis prochaine sortie, puis titre ; `release` : prochaine sortie d'abord ; `cost` : coût décroissant. Lecture seule : rien n'est compté comme payé, le registre n'est pas modifié.
- `PUT /api/wishlist/series/{id} {wish: bool, priority?: 1-3}` → `{series_id, wish, priority}` : ajoute/retire une série des envies **sans suivi ni possession**. 404 série inconnue ; 422 si `wish:true` sur une série dont un tome est possédé (déjà en collection) ou priorité hors 1-3. `GET /api/series/{id}/sheet` → `personal.wish`.
- `PUT /api/wishlist/series/{id}/target {target_price: 0,01-10000 | null}` → `{series_id, used_target}` : seuil d'alerte occasion par tome. `GET /api/wishlist` donne par élément `best`, `used_target`, `target_hit` et, pour une série, `tomes[{id, number}]` (parus).
- **Démographie (C3)** — chaque édition de `/api/data` (`editions[]`, métadonnées de série) et `sheet.series` exposent `demographic` (`shonen|seinen|shojo|josei|kodomo|autre`, `null` = inconnue) et `demographic_source` (`correction|genre|anilist|type|null`) ; la fiche ajoute `demographic_label` (« Shōnen »…, « Inconnu »). Correction : `PUT /api/catalog/series/{id} {field:"demographic", value}` (variantes acceptées : « Shōnen », « Shounen »… ; valeur inconnue → 422 ; `value` vide ou `DELETE /api/catalog/series/{id}/corrections?field=demographic` → retour à la détection). `GET /api/stats?demographic=<code|inconnu>` filtre le périmètre (422 sinon) ; `by_demographic[]` a la forme de `by_kind` (`name` = code ou `inconnu`, `label`, owned, read, to_read, missing, upcoming, value, paid (période), pages_read, series_count, read_rate) + `estimated_value` (valeur estimée fictive du périmètre, pas de la période). `GET /api/valuation?group=demographie`.
- **Couverture de chaque tome (D5)** — `volumes[].image` est l'image **du tome** (source ou choisie) ; `image_custom: true` si elle a été choisie (si `image` est null, le front peut retomber sur `edition.cover`). Choix par adresse : `PUT /api/catalog/volume/{id} {field:"image", value:"https://…"}` (https avec hôte, sans espace, ≤ 2000 caractères, sinon 422) ; annulation `DELETE /api/catalog/volume/{id}/corrections?field=image`. Choix par fichier : `POST /api/volumes/{id}/cover`, **corps = le fichier brut** (`Content-Type: image/png|image/jpeg|image/webp` ou `application/octet-stream`, plus `X-Requested-With: fetch`) → `{volume_id, image:"/api/covers/<32 hex>.<ext>", size, media_type}` ; 413 au-delà de 2 Mo, 415 si la signature n'est pas PNG/JPEG/WebP (SVG, GIF, HTML refusés) ou si le type annoncé ne correspond pas, 404 tome inconnu. `GET /api/covers/{nom}` sert le fichier (session requise, même origine : couvert par `img-src 'self'`, cache privé immuable). `DELETE /api/volumes/{id}/cover` → `{volume_id, removed}` (tome de source : retour à la couverture de la source ; tome local : plus de couverture). Remplacer ou retirer supprime l'ancien fichier.
- **Fin d'une édition (0.16.0)** — `editions[].last_number` : dernier numéro prévu, null si l'édition n'est pas terminée ou s'il est inconnu. `volumes[].not_sold` :
  présent et `true` seulement pour un tome jamais vendu seul. L'XP, les pouvoirs et le parcours sont calculés par l'interface (`core/mana.js`,
  `core/journey.js`) ; aucune route ne les renvoie.
- **Date de sortie et ISBN par tome (D1)** — présents pour chaque tome (source et local) dans `/api/data` et `sheet.editions[].volumes[]` : `release_date` (null si paru à date inconnue ou annoncé sans date), `release_known`, `isbn` (corrigeables : `field:"release_date"`, `field:"isbn"`).

## Besoins 4.1 — sources externes, liens d'achat (app/api_sources.py)

- **Liens Amazon (D3)** — `GET /api/volumes/{id}/shops` : `links[].buy_url` Amazon = `/dp/{asin}` si `volumes.asin` est connu (y compris ASIN `B0…` des ISBN 979), sinon `/dp/{isbn10}` (ISBN 978 seulement), sinon `null` → le front utilise `url` (recherche par ISBN). Gabarit boutique : `{asin}` ajouté (`{isbn}`, `{isbn10}`, `{query}` inchangés) ; un gabarit Amazon enregistré en `/dp/{isbn10}` prend aussi l'ASIN en priorité.
- **Note de référence (D2)** — `GET /api/series/{id}/reference?refresh=0|1` → `{series_id, rating (sur 10, null si aucune), votes, scale:10, source:"mangaupdates"|"anilist"|null, credit ("Données : MangaUpdates" / "Données : AniList", **à afficher** avec la note), url (fiche de la source), status (en_cours|termine|pause|arrete|a_paraitre|null), status_label, status_detail (texte brut MangaUpdates, ex. « 15 Volumes (Hiatus) »), genres[], demographic_hint (shonen|seinen|shojo|josei|kodomo|null), title (titre trouvé à la source), available, reason?, errors[]}`. Ordre : MangaUpdates puis AniList ; connecteur inactif = non consulté. Cache 30 j (`refresh=1` force un appel). Jamais mélangée à la note personnelle. 404 série inconnue.
- **Casting (D4)** — `GET /api/series/{id}/casting?refresh=0|1` → `{series_id, authors[{name, role}] (local), staff[{name, native, role, image, url}], characters[{name, native, role: MAIN|SUPPORTING|BACKGROUND, image, url}] (≤ 25 chacun, AniList si actif), source, credit, url, errors[]}`. Images AniList : `https://s4.anilist.co/…` (autorisées par `img-src https:`).
- **Liens externes (D6/D7)** — `GET /api/series/{id}/external-links` → `{series_id, title, isbn, links[{id, name, kind: fiche|recherche, url, note?}]}` : `mangacollec` (fiche, si connecteur actif et série issue de MangaCollec), `mangaupdates` et `anilist` (fiche si correspondance connue, sinon recherche), `manga-sanctuary` (recherche, `note` : lien seulement), `bedetheque` (recherche par ISBN, sinon titre), `manga-news` (recherche). Aucune page tierce n'est lue.
- **Concordance MangaCollec (D6)** — `GET /api/series/{id}/concordance` → `{series_id, available:true, source:"mangacollec", identical, differences, fields[{field, label, entity: series|edition|volume, id, edition?, number?, local, remote, same}]}` ; champs : `title` (série), `edition_title`, `publisher`, `volumes_count` (par édition), `release_date`, `isbn` (par tome), `edition`/`volume` (ajout local, `remote:null`). Local = valeur affichée (corrections comprises), remote = donnée MangaCollec synchronisée (aucun appel réseau). Sinon `{available:false, source, reason}` (connecteur inactif, série créée dans ManaKura).
- **Capture de prix (B4) — retirée** (audit 2026-12, D2) : `POST /api/prices/capture`, `GET /api/capture/bookmarklet` et le `share_target` du manifeste n'existent plus ; `GET /capture` répond 303 vers `/` (anciens favoris), sans rien lire ni écrire. Les relevés `prices.source='capture'` existants restent pris en compte.

## Écarts entre sources (app/sources_diff.py, routes dans app/api_sources.py)

- `GET /api/sources/diff` → `{to_decide, sources[{id, name, available, reason, last_sync, counts{total, to_decide, push, ignore}, items[], outgoing[]}]}`. `items[]` : `{kind: volume|edition|box, ref_id, series_id, series_title, edition_id, edition_title, number? (tome), box_title? (coffret), manakura, source, manakura_label, source_label, side: manakura_only|source_only|different, pushable, series_removed, decision: null|push|ignore}`. Valeurs : booléen pour tome et coffret ; pour une édition `true` suivie, `false` abandonnée, `null` absente. ManaKura = **toutes les collections du propriétaire réunies**, archivées comprises (séries retirées exclues, `app/profile_view.py`) ; source = dernière copie lue, une par pseudo (aucun appel réseau). Même réponse depuis chacune de ses collections. Ajouts : `items[].collections` (noms), `sources[].profiles` (pseudos) et `readers` (collections à synchroniser), et à la racine `collections[{id, name, archived}]`, `unavailable[]` (illisibles : seuls les écarts certains sont rendus), `partial` (téléphone relié : il ne connaît que les collections reçues). Invité : `available:false`, rien d'autre. `outgoing[]` (décisions `push`) : `{series_id, series_title, url (page de la série sur la source), count, lines[] (ex. « Cocher t. 2-4 : Édition simple »)}`. Source indisponible : `available:false` et `reason` (connecteur inactif, pas de pseudo, jamais synchronisée).
- `POST /api/sources/diff/decisions {source, choice: push|source|ignore|reset, items[{kind, ref_id}] (1 à 5000)}` → `{applied, skipped (plus d'écart), not_pushable (élément local-… : push refusé), archived (gardé dans une collection archivée), unplaced (non rangé, dans le doute)}`. Propriétaire seulement (403). `source` ajoute là où vit la série (sinon dans la collection reliée), retire partout où l'élément se trouve ; plusieurs collections touchées : copie `avant-ecarts` de chacune. Elle réécrit la saisie locale (supprimée si elle redevient égale à MangaCollec) et réintègre une série retirée si besoin. 422 : source ou choix inconnu, source indisponible, entrée invalide.
- Après chaque synchronisation qui lit la collection, `sources_diff.reconcile` supprime les décisions dont l'écart a disparu (report constaté, compté dans `sync_log.detail`) ou devenues caduques (valeur ManaKura changée depuis le choix).

## Langue des résumés

- Réglage `content_language` : `"fr"` (défaut) | `"en"` (`PUT /api/settings`, 422 sinon). Sélection unique : `enrich.synopsis(wiki, anilist, langue)` → `{text, source: "Wikipédia"|"AniList"|null, url, lang, other}` ; français = Wikipédia FR, anglais = AniList ; **jamais de repli sur l'autre langue** (`text: null`, `other` = langue où un résumé existe).
- `GET /api/series/{id}/sheet` : `series.synopsis`, `synopsis_source`, `synopsis_url`, `synopsis_lang`, `synopsis_other`. `GET /api/series/{id}/info` : champ `synopsis` (objet ci-dessus ; `wiki` et `anilist` inchangés). `GET /api/discover/{id}` : `summary` (`""` si absent), `summary_source`, `summary_lang`, `summary_other`, recalculés à chaque appel (le cache garde les textes bruts).

## Mises à jour (app/updates.py, routes dans app/standalone.py)

- `GET /api/system/update` → `{enabled, repo, current, checked_at, error, latest:{version, name, url, notes, published_at}|null, update_available, releases_url}`.
  Connecteur `github` inactif : aucune requête, dernier résultat connu. Actif : GitHub relu si le résultat a plus de 24 h.
- `POST /api/system/update/check` → même réponse après lecture forcée ; 409 si le connecteur `github` est inactif.
  Source : `releases/latest` du dépôt `UPDATE_REPO` (défaut `Damsensei/ManaKura`), à défaut la plus haute étiquette numérotée. 404 (aucune version, dépôt privé) → `latest: null`.

## Versions de l'application Android (app/api_releases.py, app/releases.py)

- `GET /api/versions/application` → `{phone, admin, installed{version, code}, auto, download, wifi, install, checked_at, error, retry_at, latest|null, ready|null, progress, postponed, served|null, releases_url}`.
  `served` : fichier proposé par un serveur ; `ready` : fichier vérifié, prêt à installer ou à proposer.
- `PUT …` `{auto?, download?, wifi?, install?, postpone? (0-30 jours)}` ; `POST …/verifier` ; `POST …/telecharger {force}` → **202**, 409 si le téléchargement
  est refusé. Écrire demande l'administrateur.

## Sauvegardes (app/api_vault.py, app/vault.py)

Propriétaire de la collection ; ce qui touche tout le serveur demande l'administrateur (403). Erreurs : 404 dépôt oublié ou ouvert dans une autre
collection, 409 sauvegarde, restauration, synchronisation ou relevé en cours, 413 au-delà de 2 Go, 422 fichier ou phrase refusés, 507 stockage plein.

- `GET /api/coffre` → `{phone, admin, included[], excluded[], free, min_phrase, returns[], collections[], unreadable[], nightly, nightly_missing[], last_nightly, night}`.
  `night` (administrateur d'un serveur, sinon `null`) : `{since, broken, error: {at, message}|null, last: {name, at, current}|null, readable, readable_migrations}`.
- `POST /api/coffre/nuit/phrase {phrase}` (administrateur) → définit ou change la phrase de la sauvegarde de nuit ; elle n'est pas gardée. 422 si trop courte.
- `POST /api/coffre/nuit/verifier {phrase}` (administrateur) → `{name}` si elle ouvre la dernière archive chiffrée, lue en entier ; sinon 422.
- `POST /api/coffre/archive {whole, phrase?}` → le fichier (`.zip`, ou `.zip.chiffre` avec une phrase). En-têtes : `X-Backup-SHA256` et, si la copie est partielle,
  `X-Backup-Missing` : noms des collections illisibles, en JSON encodé pour une URL. **Un script doit lire cet en-tête** : la réponse reste 200.
- `POST /api/coffre/depot` (corps = le fichier) → **201** `{id, encrypted: true}`, ou l'aperçu `{id, encrypted: false, scope, created_at, app_version, collections[], missing[], accounts?}`.
  Chiffré : `POST /api/coffre/depot/{id}/ouvrir {phrase}` → aperçu. Rien n'est encore remplacé.
  `missing` : collections absentes d'une copie partielle. `accounts`, pour l'administrateur : `{disabled[], removed[]}`, comptes qui reviendront désactivés et
  comptes qui disparaîtront ; null sans objet.
- `POST /api/coffre/depot/{id}/restaurer {whole, source?}` : tout, ou la collection `source` de l'archive dans la collection affichée. `DELETE /api/coffre/depot/{id}` : abandon.
- `POST /api/coffre/retour/{name}` : revenir à un point de `returns`.
- **409 sur n'importe quelle route** quand les données ont été restaurées pendant la requête : rien n'est lu ni écrit dans les nouvelles. Relire, puis
  recommencer.
- Formats historiques : `GET /api/backup/personal.json`, `GET /api/backup/full.sqlite`, `POST /api/backup/restore`.

## Rapports de bug et idées (app/reports.py)

- `GET /api/reports` → `{items[{id, kind:"bug"|"idee", title, description, steps, expected, context|null, status:"ouvert"|"traite", created_at, updated_at, issue_url|null, issue_number|null}], repo, mail, mail_default_to, github}` (`github` : un jeton est enregistré) (ouverts d'abord, plus récents en tête).
- `GET /api/reports/context` → informations techniques côté serveur (version, schéma, Python, système, connecteurs actifs et dernière erreur, 5 dernières tâches en échec).
- `POST /api/reports {kind, title (3-160), description?, steps?, expected?, include_context=true, client?}` → 201, rapport créé. `client` : clés retenues `user_agent, viewport, mode, page, language, standalone, online, errors[≤10]`, valeurs tronquées ; le reste est ignoré.
- `PATCH /api/reports/{id} {status}` ; `DELETE /api/reports/{id}` (404 si absent).
- `GET /api/reports/export.md?ids=1,2` → fichier Markdown en pièce jointe (tous si `ids` absent ; 404 si aucun).
- Serveur d'envoi : `GET|PUT|DELETE /api/account/smtp {host, port, security: starttls|ssl|none, user, password?, sender, default_to}` → sans mot de passe (`password_set`, `locked`, `configured`) ; `password` absent = gardé, mais 422 si le serveur change ou si le chiffrement est retiré ; 409 si `SMTP_HOST` est défini par le déploiement. `POST /api/account/smtp/test {to}`.
- Liste cadeaux : `GET /api/gift/export.pdf|csv` (404 si vide) ; `POST /api/gift/mail {to[1-10], format: pdf|csv, message?}` (400 sans serveur d'envoi, 502 si l'envoi échoue).
- Panier en ligne : `POST /api/shops/basket {volume_ids[1-200]}` → `{shops[{id,name,cart_urls[],grouped[volume_id],pages[{volume_id,url}]}]}` ; adresses seulement, aucune requête vers les boutiques. `cart_urls` vide = pages à ouvrir une par une.
- `POST /api/reports/mail {to[1-5], ids?}` → SMTP, rapport joint en `text/markdown` ; 400 sans SMTP, 502 si l'envoi échoue.
- `POST /api/reports/{id}/github` → `{url, number, created}` : ticket créé sur `UPDATE_REPO` avec le jeton enregistré (corps expurgé) ; un seul par rapport (`created:false` ensuite). 404 rapport inconnu, 409 sans jeton, 502 refus ou GitHub injoignable (message lisible, jamais le jeton).
- `POST /api/diagnostics/preview {client?}` → `{files:{"LISEZMOI.txt","serveur.json","navigateur.json","journal.txt"}, filename}` ; `POST /api/diagnostics.zip {client?}` → `application/zip` du même contenu. `client` : mêmes clés retenues que pour un rapport.

## Secrets et clés (app/runtime.py)

- `GET /api/status` → `secrets: {discord_webhook|google_books_api_key|github_token: {label, set, locked}}` (jamais la valeur).
- `PUT /api/account/integrations {mangacollec_user?, discord_webhook?, google_books_api_key?, github_token?}` → `{status, secrets}` ; chaîne vide = retirer ; une valeur imposée par le déploiement (`locked`) n'est jamais remplacée ; champ inconnu ignoré. Pseudo MangaCollec : la saisie l'emporte sur `MANGACOLLEC_USER` ; un changement lance une synchronisation (`sync_started`), 409 pendant une synchronisation ou sur un téléphone associé à un serveur.

## Nouvelles éditions (app/new_editions.py)

- `GET /api/data` → `new_editions[{id, series_id, series, edition, publisher, volumes, release_date, image, found_at}]`.
- `POST /api/new-editions/{edition_id}/dismiss` : ne plus afficher ; 404 si inconnue.
- Réglages : `notify_new_editions`, `notify_target_price` (vrais par défaut, soumis à `notify_enabled`).

## Jeton d'API personnel (app/auth.py)

- `POST /api/account/api-token` → **201** `{token, created_at}` : seule réponse qui contient le jeton ; remplace le précédent.
  `DELETE /api/account/api-token` : révoque. `GET /api/status` → `account.api_token_created` (null = aucun).
- Usage : `Authorization: Bearer mt_…`, en GET, sur `/api/data`, `/api/todos`, `/api/stats`, `/api/wishlist`, `/api/ledger`,
  `/api/valuation`, `/api/budget/overview`, `/api/reading`, `/api/isbn/{isbn}` et `/api/volumes/{id}/prices` seulement (`auth.TOKEN_PATHS`).
  401 : jeton inconnu ou révoqué ; 403 : autre adresse ou écriture.
