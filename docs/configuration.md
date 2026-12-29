# Configuration

## Variables d'environnement (`.env`)

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `MANGACOLLEC_USER` | vide | **à laisser vide** sauf si vous utilisez ce connecteur : pseudo de départ, que la saisie dans Paramètres › Services connectés remplace toujours. Vide, la source n'est jamais lue et le reste fonctionne ([limites actuelles](sources-et-limites.md)) |
| `MANGATRACK_SECRETS_DIR` | `./secrets` | répertoire des secrets facultatifs, monté en lecture seule |
| `SITE_ADDRESS` | `192.168.1.162` | adresse servie par Caddy (certificat interne) |
| `HTTPS_PORT` | `10020` | port publié |
| `BIND_ADDRESS` | `0.0.0.0` | interface d'écoute |
| `ADMIN_USER` | `admin` | identifiant de connexion |
| `TZ` | `Europe/Paris` | fuseau des dates et des tâches planifiées |
| `SYNC_HOUR` | `4` | heure de la lecture quotidienne d'une source connectée, s'il y en a une |
| `NOTIFY_HOUR` | `9` | heure des alertes de sortie |
| `SYNC_DELAY_SECONDS` | `2` | pause entre deux pages d'une source synchronisée |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_FROM`, `SMTP_STARTTLS` | vide, `587`, vide, vide, `true` | envoi d'e-mails ; facultatif, se règle aussi dans l'interface. `SMTP_HOST` défini : le déploiement l'emporte en bloc et verrouille la saisie. Port 465 : SSL direct |
| `MAIL_DEFAULT_TO` | vide | destinataire(s) proposé(s) par défaut |
| `BACKUP_HOST_DIR` | `./backups` | dossier de l'hôte recevant la sauvegarde nocturne (monté sur `/backups`, inscriptible par l'UID 10001). **En clair tant qu'aucune phrase secrète n'est définie** ([comment faire](SAUVEGARDES.md#chiffrer-la-sauvegarde-de-nuit)) ; Ansible : `mangatrack_backup_dir` |
| `BACKUP_KEEP` | `14` | nombre de sauvegardes conservées, pour chaque format ; Ansible : `mangatrack_backup_keep` |

Variables avancées (lues par l'application, non exposées dans `compose.yml`) :
`SERIES_REFRESH_HOURS` (20 : séries suivies en cours), `FINISHED_REFRESH_DAYS` (7),
`AUTHOR_REFRESH_DAYS` (14), `SESSION_HOURS` (336), `COOKIE_SECURE` (`true`),
`SCHEDULER_ENABLED` (`true`), `HTTP_USER_AGENT`.

Mises à jour : `UPDATE_REPO` (défaut `Damsensei/MangaTrack`) = dépôt GitHub dont les versions publiées sont annoncées dans Paramètres › Aide et diagnostic (connecteur `github`).

## Secrets (`MANGATRACK_SECRETS_DIR`) — tous facultatifs

Sans aucun secret, l'assistant de première installation crée le compte ; la clé de
session est alors générée et conservée dans la base (volume de données). Un secret
présent **prime** sur l'assistant et les Paramètres. L'assistant ne demande aucune source : elle se relie dans
Paramètres › Services connectés, ou par `MANGACOLLEC_USER`, simple valeur de départ.

| Fichier | Contenu |
| --- | --- |
| `admin_hash` | hachage scrypt du mot de passe (`sel:empreinte` en base64), prioritaire |
| `admin_password` | mot de passe en clair, haché en mémoire au démarrage (mode Ansible) |
| `session_secret` | clé HMAC des cookies de session |
| `discord_webhook` | URL du webhook Discord (sinon celle saisie dans l'application) |
| `google_books_api_key` | clé facultative de l'API Google Books (résumé et prix catalogue) ; sans clé, le quota anonyme peut être épuisé (429). Monté par `compose.yml` (`GOOGLE_BOOKS_API_KEY_FILE`) ; une clé fournie active le connecteur `googlebooks` |
| `ebay_client_id`, `ebay_client_secret` | facultatif : clés de production de l'API eBay (occasions). À saisir de préférence dans Paramètres › Prix et boutiques ; `EBAY_CLIENT_ID` / `EBAY_CLIENT_SECRET` (ou `…_FILE`) les imposent et les verrouillent dans l'interface |
| `github_token` | jeton GitHub « fine-grained » (dépôt MangaTrack, permission Issues : écriture) pour créer directement les tickets depuis Aide et diagnostic ; variable `GITHUB_TOKEN` / `GITHUB_TOKEN_FILE`. Facultatif : il peut aussi être saisi dans l'interface |
| `smtp_password` | mot de passe SMTP, utilisé seulement avec `SMTP_HOST` |

Propriétaire UID `10001` (utilisateur du conteneur), mode `600`. Chaque `*_FILE` a un
équivalent en variable directe (`DISCORD_WEBHOOK_URL`, `SMTP_PASSWORD`…) pour un usage
hors Docker ; le fichier est prioritaire.

Webhook Discord, clé Google Books, jeton GitHub et serveur d'envoi (SMTP) peuvent aussi être saisis dans l'interface
(Paramètres, dans la rubrique du service) : gardés dans la base, jamais
réaffichés. Une valeur fournie par le déploiement prime et verrouille la saisie. Liste unique des
secrets : `app/runtime.py` (`SECRETS`) ; tous sont retirés de la base téléchargée.

## Réglages dans l'interface

Stockés en base (table `settings`), modifiables dans **Paramètres** :

| Réglage | Défaut |
| --- | --- |
| Coefficient occasion | 0,55 × prix neuf, si aucun prix d'occasion relevé |
| Rappels de sortie | 7 et 0 jours avant |
| Alertes nouveaux tomes | activées |
| Horizon du planning | 90 jours |
| Boutiques | comparées : BDfugue, FNAC, AbeBooks, Vinted ; liens seulement : Amazon, Cultura, Leboncoin, Bazar du Manga |

### Boutiques

Chaque boutique : identifiant, nom, condition (`neuf` / `occasion`), modèle d'URL,
**lecture de la page** (automatique, données produit schema.org, FNAC, AbeBooks ou Vinted), case
« Comparer les prix dans cette boutique » et, en mode expert, case « navigateur » pour les tâches
automatiques (voir [sources-et-limites](sources-et-limites.md#identité-envoyée-aux-boutiques)). Dans l'URL, `{isbn}` est remplacé par l'ISBN du tome et `{query}` par
« série tome N » (utile pour les sites d'occasion où l'ISBN est rarement saisi). Sans
ISBN, `{isbn}` est remplacé par la requête texte.

Pour ajouter une boutique, faire une recherche sur son site, copier l'URL de la page de
résultats et remplacer le terme cherché par `{isbn}` ou `{query}`. Le lien Bazar du Manga
passe par une recherche Google `site:` car l'URL de recherche du site n'a pas pu être
vérifiée (site protégé) ; la remplacer par l'URL directe si vous la connaissez.

Une adresse avec un port inhabituel (`https://boutique.example:8443/`) n'est acceptée que dans la collection d'un administrateur.
