# Sécurité

## Socle (inchangé, vérifié)
- Session : cookie signé HMAC, `HttpOnly`, `Secure`, `SameSite=Strict` ; scrypt ; 5 échecs / 15 min par adresse → 429.
- Limite par compte, contre un attaquant qui change d'adresse : 10 essais, puis 1, 2, 4… 60 s au plus entre deux, oubliée après
  15 min sans essai examiné. Même réponse pour un nom inconnu. Jamais de verrou : les sessions ouvertes continuent, et un navigateur déjà connecté une
  fois à ce compte (cookie signé `mca_connu`, un an, n'ouvre rien) est compté à part, 5 échecs / 15 min. Reste : pendant une
  attaque, le propriétaire sur un nouvel appareil peut devoir réessayer plusieurs fois.
- CSRF : toute requête `/api/*` non GET exige `X-Requested-With: fetch` (middleware `main.security`).
- CSP stricte : `script-src 'self'`, `style-src 'self'`, pas d'inline, `frame-ancestors 'none'`.
  Les tests navigateur confirment qu'aucun `eval` n'est possible (même Playwright est refusé).
- Exports Excel/CSV : cellules `= + - @` neutralisées.
- Conteneur : lecture seule, `cap_drop: ALL`, `no-new-privileges`, utilisateur 10001.

## Revue v3 (2026-11-28)
| Point | Constat | Statut |
| --- | --- | --- |
| Routes v3 (`app/standalone.py`) | toutes avec `Depends(auth.require_user)` | ✅ |
| SQL dynamique | noms de colonnes uniquement depuis listes blanches (`overrides.FIELDS`, `COPY_FIELDS`, `PRAGMA table_info`) ; valeurs paramétrées | ✅ |
| XSS | interface v4 : éléments créés par `h()` (texte jamais interprété comme HTML) ; ancienne interface à `innerHTML` retirée | ✅ (lot 7) |
| SSRF | les adresses de boutiques saisies par l'utilisateur sont lues par le serveur : `https://` sans identifiants, hôte local/IP non publique refusés à l'enregistrement (`net.shop_url_problem`) ; à chaque lecture, toutes les adresses résolues doivent être publiques (`net.public_url`) et chaque redirection est revérifiée (pages : à la main ; robots.txt : 5 au plus, publiques). La connexion se fait vers une adresse vérifiée, jamais vers une seconde résolution du nom (`net.public_connect`, partagé avec l'envoi d'e-mails et avec les redirections des API vers un autre hôte). Refusées aussi : IPv4 compatible, SIIT, 6to4, Teredo, site local, NAT64 menant à une adresse privée. Après une redirection : jamais de `https` vers `http`, port standard seulement (`net.redirect_problem`). Un autre port n'est lu que s'il figure dans une boutique réglée par un administrateur (ou sur le téléphone). Derrière un proxy choisi par l'administrateur, c'est lui qui résout les noms. Couvertures : `https://` seulement, affichées côté navigateur | ✅ (lot 2, 26/12/2026) |
| Imports / restauration | taille bornée (413), 50 000 lignes max, aperçu sans écriture | ✅ corrigé |
| Restauration personnelle | n'insère jamais de ligne de source externe ; colonnes filtrées | ✅ |
| Service worker | coquille seulement (`/`, `/assets/*`), jamais `/api/*` ; pas de réponse redirigée (login) mise en cache | ✅ |
| Données hors ligne | IndexedDB par compte ; purge (base, caches, service worker, clé locale) à la déconnexion ; écritures non envoyées : gardées ou effacées, au choix de la personne — tests E2E | ✅ |
| Dépendances | `pip-audit -r requirements.txt` le 2026-11-28 : aucune vulnérabilité connue | ✅ |
| Connecteurs | désactivés par défaut sans configuration ; erreurs stockées tronquées (300 car.), sans secret ; pseudo MangaCollec retiré des messages d'erreur (`/user/[pseudo]`) | ✅ |
| Secrets | table unique `runtime.SECRETS` : `/api/status` ne renvoie que « configuré / imposé par le déploiement », jamais la valeur ; saisie refusée si le déploiement impose la valeur ; tous retirés de la base téléchargée (`dbcopy.strip_secrets`) — tests `test_settings_lot4` | ✅ (lot 4) |
| Diagnostic (.zip) | liste blanche de champs ; texte libre expurgé (secrets connus, webhooks, jetons GitHub, paramètres d'URL `key`/`token`…, e-mails, pseudo, titres des séries, IP) ; erreurs de connecteurs réduites à un code ; aperçu identique au fichier | ✅ (lot 4) |
| Ticket GitHub | jeton fine-grained limité au dépôt (Issues : écriture), envoyé seulement à `api.github.com` ; corps expurgé ; jamais renvoyé ni journalisé ; un ticket par rapport | ✅ (lot 4) |
| Sauvegardes automatiques | nuit et avant migration : sans secrets ; sessions invalidées après restauration, y compris avec une clé montée ; 5 copies d'avant migration gardées — `test_backup_lot6` | ✅ (lot 6) |
| Version de la base | base plus récente que le code : démarrage refusé, aucune écriture | ✅ (lot 6) |
| Proxy | `X-Forwarded-For` cru seulement depuis une adresse privée (`FORWARDED_ALLOW_IPS`, Dockerfile). Port 8000 publié directement : le régler sur l'IP du proxy. nginx : écrire `proxy_set_header X-Forwarded-For $remote_addr;`, car `$proxy_add_x_forwarded_for` garde l'en-tête du client, qui choisit alors son adresse depuis le réseau local et échappe à la limite par adresse (la limite par compte tient). Caddy remplace l'en-tête par défaut | ✅ (lot 6) |
| Redirections des API | `net.ApiRedirect` : autre hôte seulement en https et public, jamais si la requête porte un jeton (urllib le transmettrait) — `test_net_lot7` | ✅ (lot 7) |

## Comptes, collections et droits (2026-12-27)

**Contrôle central** (`app/access.py`), avant toute route : personne, collection, rôle. Chaque route est classée dans une table ; une route
absente est refusée (403) et `tests/test_access.py` échoue. Le classement suit l'effet, pas le verbe.

| Niveau | Qui | Exemples |
| --- | --- | --- |
| public | sans session | connexion, page, adresses secrètes (calendrier, cadeaux : elles vérifient leur secret), association d'un téléphone |
| appareil | jeton d'un téléphone associé | échange avec la collection de ce jeton |
| session | personne connectée, hors collection | ses collections, leur partage, son mot de passe |
| admin | administrateur du serveur | comptes, version de l'application |
| vitrine | Viewer (`lecteur`) et au-dessus | séries, éditions, descriptif, tomes possédés et manquants (`app/vitrine.py`), ses préférences |
| lecture | Utilisateur (`contributeur`) et au-dessus | consulter, chercher, exporter la collection en CSV ou Excel |
| écriture | Utilisateur (`contributeur`) et au-dessus | tomes, achats, ventes, prêts, imports, réglages de la collection |
| propriétaire | propriétaire seulement | clés, envois, lien public, sauvegardes, appareils, jetons |

- **Collection** : en-tête `X-ManaKura-Collection`, sinon `?collection=`, sinon la dernière choisie. L'en-tête ne donne aucun droit :
  collection inconnue ou fermée → 404 identique ; rôle insuffisant → 403 ; archivée → 423 en écriture.
- **Isolation** : un fichier SQLite par collection. Une route qui oublie un filtre ne peut pas lire celle d'un autre.
- **Second verrou** : pour un Viewer ou une collection archivée, SQLite refuse les écritures et les connecteurs restent muets.
- **Secrets du déploiement** (Discord, clés, jeton GitHub…) : collection par défaut seulement (`runtime.deployed`).
- **Administrateur** : gère les comptes, n'ouvre pas les collections d'autrui. Il a toutefois accès aux fichiers du serveur.
- **Changer un rôle** : Viewer retire partout le droit d'écrire ; Utilisateur ne le donne que dans les collections de l'administrateur qui
  fait le changement, jamais dans celles d'un autre (`registry.set_role`).
- **Invitation en attente** : annulée par un nouveau mot de passe, un changement de rôle, une désactivation. Elle ne sert jamais à un Admin.
- **Collection retirée à un compte** : ses téléphones la perdent pour de bon. Si elle lui est rendue, il faut une nouvelle invitation.
- **Collection seulement consultée** : ni son cache de descriptifs, ni les fiches de créateurs ne montrent une série absente de la vitrine.
- **Sessions** : révoquées par compte (déconnexion, mot de passe changé, compte désactivé). Désactiver un compte ferme aussi les jetons,
  téléphones et adresses secrètes de ses collections. Les anciens cookies du compte historique restent valides.
- **Nouveau mot de passe** : ferme les sessions, pas les accès sans mot de passe (jeton d'API, calendrier, liste cadeaux, lien public, téléphones associés).
  La case « Révoquer aussi ces accès » les coupe dans toutes les collections du compte ; l'écran dit ce qui reste ouvert sans elle.
- **Collection illisible** : ignorée par les recherches de jeton et les tâches, journalisée une fois (identifiant et type d'erreur), signalée
  dans la liste ; 503 si on l'ouvre. Son fichier n'est ni modifié ni recréé vide. Les autres comptes ne sont pas touchés.
- **Compte désactivé** : ses tâches de fond s'arrêtent, et reprennent à la réactivation.
- **Viewer et lien public** : la réponse est une liste fermée de champs, construite côté serveur ; jamais de prix, d'achat, de budget, de prêt, de lecture,
  de note ni de date d'ajout. Toute autre lecture répond 403. Le test parcourt toutes les routes déclarées (`tests/test_vitrine.py`).
- **Lien public** : 192 bits aléatoires, `noindex`, sans cookie ni script, `Referrer-Policy: no-referrer`. Fermé si on le coupe, le remplace, archive la collection,
  désactive le propriétaire ou révoque ses accès. Qui a l'adresse voit la vitrine : c'est son but.
- **Invitation** : 16 caractères parmi 31, 7 jours, un seul usage, une par compte ; seule son empreinte est gardée. Le code est dans le fragment de l'adresse, que le
  serveur ne reçoit pas. Mêmes limites d'essais que l'association. Elle meurt avec un nouveau mot de passe ou la désactivation du compte.
- **Téléphone invité** : son droit est celui du compte, relu à chaque échange ; rôle changé, collection retirée ou compte désactivé comptent aussitôt.
- **Boutiques** : leurs adresses sont visitées par le serveur ; dans la collection d'un Admin, un Utilisateur ne les change pas, ni à l'écran ni par son téléphone.
- **Navigateur** : base hors ligne par compte, instantané par collection. Au changement de compte, les lectures sont effacées ; les écritures en
  attente restent sur l'appareil, rangées par compte et par collection, et ne partent qu'au retour de leur auteur. Chaque page annonce
  son compte (`X-ManaKura-Account`) : 412 si la session est celle d'un autre. À la déconnexion, l'écran propose de les envoyer, garder ou effacer.
- **Téléphone** : les profils sont un choix d'affichage, **pas une protection**. Qui tient le téléphone déverrouillé les ouvre tous.
- **Ventes** : dernier exemplaire, exemplaire prêté et double vente refusés par le serveur (409), anciennes routes comprises ; index unique en base.
- **Serveur d'envoi (SMTP)** : celui d'un compte non administrateur doit être sur Internet. Adresses locales, privées et réservées
  refusées après résolution du nom, à la saisie et à chaque connexion. Un administrateur peut utiliser un relais local.
- **Essais de mot de passe** : changer son mot de passe est limité comme la connexion (5 essais par 15 minutes), par compte.
- **Code d'association** : annulé quand le compte est désactivé ou reçoit un nouveau mot de passe, même s'il est réactivé ensuite.
  Dix caractères parmi 31, 10 minutes, un seul usage. Essais erronés sur 10 minutes : 5 par adresse (un /64 en IPv6), 300 pour tout le
  serveur ; au-delà, 429 et plus aucun code n'est examiné, mais aucun n'est annulé. Au pire 300 essais pendant la vie d'un code sur
  31¹⁰ ≈ 8,2 × 10¹⁴ valeurs : 3,7 × 10⁻¹³ par code, contre 5,9 × 10⁻¹² avant (8 caractères, 5 essais). Risque accepté : une soixantaine
  d'adresses peuvent bloquer les associations tant qu'elles insistent, sans rien obtenir.

Risque accepté : une écriture gardée après déconnexion reste lisible dans le navigateur par qui a accès à l'appareil.

### Suppression d'un compte (2026-12-31)

- `GET /api/comptes/{id}/suppression` et `DELETE /api/comptes/{id}` : administrateur seulement (`access.ADMIN`), `X-Requested-With` exigé, nom borné par Pydantic.
- Refusés côté serveur : premier compte, son propre compte, compte encore actif (serveur), nom inexact. Un profil du téléphone doit être fermé.
- L'aperçu ne rend que des quantités : ni nom ni contenu des collections d'autrui.
- Dossiers mis de côté, puis une seule transaction dans `comptes.db` ; au moindre refus, tout est remis en place. Partages, jetons, calendriers, listes cadeaux et
  téléphones associés sont fermés. Journal : identifiant et nombre de collections, sans nom — `test_erase`, `test_access`.
- SQL : valeurs paramétrées, noms de tables fixes. Interface : texte par `h()`, jamais interprété.

## Jeton d'API personnel (2026-12-26)

- 256 bits aléatoires, affiché une fois ; la base ne garde que l'empreinte SHA-256, comparée en temps constant.
- Lecture seule sur une liste fermée d'adresses : ni exports, ni sauvegardes, ni diagnostic, ni adresses secrètes,
  ni réglages du compte, ni requête vers l'extérieur. Il ne peut ni se renouveler ni en créer un autre.
- Il ouvre une seule collection, celle où il a été créé. Un seul jeton à la fois par collection. Se déconnecter ou changer le mot de passe **ne le révoque pas** : bouton « Révoquer ».
- Retiré des copies sans secrets (`runtime.SECRETS`).

## Sauvegardes et restauration (2026-12-27)

Guide : [SAUVEGARDES.md](SAUVEGARDES.md).

- **Contenu** : jamais de mot de passe, session, clé, jeton, adresse secrète ni association de téléphone.
- **Chiffrement facultatif** : Argon2id, puis XChaCha20-Poly1305 par blocs. Fichier tronqué, réordonné ou modifié : refusé. Phrase perdue : copie
  illisible, sans recours. Un serveur ne garde jamais la phrase ; le téléphone la garde chiffrée par le Keystore d'Android.
- **Sauvegarde de nuit du serveur** : chiffrée dès que l'administrateur définit une phrase, dont le serveur ne garde qu'une clé publique. Un échec est signalé, sans
  repli en clair. **Sans phrase, elle est lisible** : qui ouvre le dossier lit les collections, dépenses et prêts. Le chiffrement ne protège pas d'un serveur compromis.
- **Fichier reçu** : 2 Go au plus, contrôlé dans une zone à part ; seuls les noms prévus sont extraits, aux tailles annoncées ; base avec déclencheur
  ou vue inconnus refusée. Un dépôt ne sert qu'à son auteur, dans la collection où il l'a ouvert.
- **Droits après restauration** : ceux d'aujourd'hui l'emportent. Un compte absent aujourd'hui revient désactivé et sans mot de passe ; un accès retiré
  n'est pas rendu. Les autres personnes doivent se reconnecter.
- **Requête en cours pendant une restauration** : refusée (409), pour ne rien écrire dans les nouvelles données.
- **PyNaCl 1.5.0 dans l'application Android** : concernée par CVE-2025-69277. La faille touche `crypto_core_ed25519_is_valid_point`, que ManaKura
  n'appelle pas. Chaquopy ne propose pas de version plus récente ; le serveur utilise une version corrigée (1.6.2 au moins).

## Limites connues
- Les couvertures sont chargées par le navigateur depuis le CDN de la source (`img-src https:`) :
  requête externe côté navigateur pour les séries venues d'une source (aucune pour une série locale sans couverture). Backlog B-07.
- La file hors ligne conserve le corps des requêtes en attente dans IndexedDB, sans chiffrement, jusqu'à l'envoi ou à l'effacement par leur auteur :
  une personne qui ouvre les outils du navigateur sur cet appareil peut les lire.

## Application Android

- Moteur sur `127.0.0.1` dans l'application : toute requête sans le cookie remis à la WebView reçoit un 403, page d'accueil comprise.
- Synchronisation : un jeton par téléphone (empreinte seule sur le serveur), révocable, limité à `/api/appareils/echange/` ; code
  d'association à usage unique, 10 minutes, essais limités. Avec un compte : mêmes limites que la page de connexion ; le mot de passe n'est ni gardé, ni journalisé, ni mis en file hors ligne, et donne un
  ticket de 10 minutes à usage unique. `app.manakura.fr` n'est accepté qu'avec un certificat public. Relier un serveur à un autre lui fait appeler une adresse choisie : Admin seulement. Compte, clés et jetons ne circulent pas. Le jeton est retiré des copies sans secrets.
- L'application embarque Starlette 0.50, dernière version compatible avec Pydantic 1 ; le serveur a la version corrigée. Cinq failles
  connues, sans effet ici : `StaticFiles`, `HTTPEndpoint`, `request.form()` et `request.url` ne sont pas utilisés. **Lire le chemin dans
  `request.scope["path"]`, jamais dans `request.url`.** La CI signale toute nouvelle faille.
- HTTPS obligatoire. Autorité privée : lue sur `/ca.crt` (certificat public seulement) par une connexion non vérifiée qui ne transporte
  aucune donnée, utilisée après confirmation de l'empreinte. Risque accepté : une première connexion faite sur un réseau hostile sans comparer l'empreinte.
- Le pont JavaScript n'existe que pour l'adresse du moteur ; tout autre site s'ouvre dans le navigateur.
- Collection exclue de la sauvegarde Google, sans chiffrement propre : elle dépend du verrouillage du téléphone.
- Mise à jour ([détails](MISES-A-JOUR.md#ce-qui-est-vérifié-avant-toute-installation)) : empreinte SHA-256, nom du paquet, `versionCode` supérieur et certificat de signature
  vérifiés avant de proposer le fichier ; Android contrôle de nouveau la signature. Un serveur compare le certificat à celui inscrit dans son code, avant de
  servir l'APK. Une empreinte publiée à côté du fichier ne suffirait pas : elle ne dit rien de son auteur.
- Autorisations ajoutées : installer des applications (`REQUEST_INSTALL_PACKAGES`), mettre à jour sans confirmation si le réglage est actif
  (`UPDATE_PACKAGES_WITHOUT_USER_ACTION`), état du réseau et démarrage du téléphone pour les tâches programmées. Aucun accès général aux fichiers :
  une sauvegarde passe par le sélecteur d'Android.
- Routes publiques ajoutées : `/api/mobile` (version), `/telecharger/ManaKura.apk` et `/api/appareils/associer`.
- Clé de signature hors du dépôt ; la CI refuse un APK signé par une autre clé.
