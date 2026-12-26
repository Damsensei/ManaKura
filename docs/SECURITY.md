# Sécurité

## Socle (inchangé, vérifié)
- Session : cookie signé HMAC, `HttpOnly`, `Secure`, `SameSite=Strict` ; scrypt ; 5 échecs / 15 min → 429.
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
| SSRF | les adresses de boutiques saisies par l'utilisateur sont lues par le serveur : `https://` sans identifiants, hôte local/IP non publique refusés à l'enregistrement (`net.shop_url_problem`) ; à chaque lecture, toutes les adresses résolues doivent être publiques (`net.public_url`) et chaque redirection est revérifiée (pages : à la main ; robots.txt : 5 au plus, publiques). Limite connue : rebinding DNS entre la vérification et la connexion. Couvertures : `https://` seulement, affichées côté navigateur | ✅ (lot 2, 26/12/2026) |
| Imports / restauration | taille bornée (413), 50 000 lignes max, aperçu sans écriture | ✅ corrigé |
| Restauration personnelle | n'insère jamais de ligne de source externe ; colonnes filtrées | ✅ |
| Service worker | coquille seulement (`/`, `/assets/*`), jamais `/api/*` ; pas de réponse redirigée (login) mise en cache | ✅ |
| Données hors ligne | IndexedDB nommée par compte ; purge (bases, file, caches, service worker, clé locale) à la déconnexion — test E2E | ✅ |
| Dépendances | `pip-audit -r requirements.txt` le 2026-11-28 : aucune vulnérabilité connue | ✅ |
| Connecteurs | désactivés par défaut sans configuration ; erreurs stockées tronquées (300 car.), sans secret ; pseudo MangaCollec retiré des messages d'erreur (`/user/[pseudo]`) | ✅ |
| Secrets | table unique `runtime.SECRETS` : `/api/status` ne renvoie que « configuré / imposé par le déploiement », jamais la valeur ; saisie refusée si le déploiement impose la valeur ; tous retirés de la base téléchargée (`dbcopy.strip_secrets`) — tests `test_settings_lot4` | ✅ (lot 4) |
| Diagnostic (.zip) | liste blanche de champs ; texte libre expurgé (secrets connus, webhooks, jetons GitHub, paramètres d'URL `key`/`token`…, e-mails, pseudo, titres des séries, IP) ; erreurs de connecteurs réduites à un code ; aperçu identique au fichier | ✅ (lot 4) |
| Ticket GitHub | jeton fine-grained limité au dépôt (Issues : écriture), envoyé seulement à `api.github.com` ; corps expurgé ; jamais renvoyé ni journalisé ; un ticket par rapport | ✅ (lot 4) |
| Sauvegardes automatiques | nuit et avant migration : sans secrets ; sessions invalidées après restauration, y compris avec une clé montée ; 5 copies d'avant migration gardées — `test_backup_lot6` | ✅ (lot 6) |
| Version de la base | base plus récente que le code : démarrage refusé, aucune écriture | ✅ (lot 6) |
| Proxy | `X-Forwarded-For` cru seulement depuis une adresse privée (`FORWARDED_ALLOW_IPS`, Dockerfile). Port 8000 publié directement : le régler sur l'IP du proxy | ✅ (lot 6) |
| Redirections des API | `net.ApiRedirect` : autre hôte seulement en https et public, jamais si la requête porte un jeton (urllib le transmettrait) — `test_net_lot7` | ✅ (lot 7) |

## Jeton d'API personnel (2026-12-26)

- 256 bits aléatoires, affiché une fois ; la base ne garde que l'empreinte SHA-256, comparée en temps constant.
- Lecture seule sur une liste fermée d'adresses : ni exports, ni sauvegardes, ni diagnostic, ni adresses secrètes,
  ni réglages du compte, ni requête vers l'extérieur. Il ne peut ni se renouveler ni en créer un autre.
- Un seul jeton à la fois. Se déconnecter ou changer le mot de passe **ne le révoque pas** : bouton « Révoquer ».
- Retiré des copies sans secrets (`runtime.SECRETS`).

## Limites connues
- Les couvertures sont chargées par le navigateur depuis le CDN de la source (`img-src https:`) :
  requête externe côté navigateur pour les séries MangaCollec (aucune pour les séries locales sans couverture). Backlog B-07.
- La file hors ligne conserve le corps des requêtes en attente dans IndexedDB jusqu'à l'envoi ou la déconnexion.

## Application Android

- Moteur sur `127.0.0.1` dans l'application : toute requête sans le cookie remis à la WebView reçoit un 403, page d'accueil comprise.
- Synchronisation : un jeton par téléphone (empreinte seule sur le serveur), révocable, limité à `/api/appareils/echange/` ; code
  d'association à usage unique, 10 minutes, 5 essais. Compte, clés et jetons ne circulent pas. Le jeton est retiré des copies sans secrets.
- L'application embarque Starlette 0.50, dernière version compatible avec Pydantic 1 ; le serveur a la version corrigée. Cinq failles
  connues, sans effet ici : `StaticFiles`, `HTTPEndpoint`, `request.form()` et `request.url` ne sont pas utilisés. **Lire le chemin dans
  `request.scope["path"]`, jamais dans `request.url`.** La CI signale toute nouvelle faille.
- HTTPS obligatoire. Autorité privée : lue sur `/ca.crt` (certificat public seulement) par une connexion non vérifiée qui ne transporte
  aucune donnée, utilisée après confirmation de l'empreinte. Risque accepté : une première connexion faite sur un réseau hostile sans comparer l'empreinte.
- Le pont JavaScript n'existe que pour l'adresse du moteur ; tout autre site s'ouvre dans le navigateur.
- Collection exclue de la sauvegarde Google, sans chiffrement propre : elle dépend du verrouillage du téléphone.
- Mise à jour : empreinte SHA-256 vérifiée, puis signature contrôlée par Android.
- Routes publiques ajoutées : `/api/mobile` (version), `/telecharger/MangaTrack.apk` et `/api/appareils/associer`.
- Clé de signature hors du dépôt ; la CI refuse un APK signé par une autre clé.
