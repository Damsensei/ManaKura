# Installation et exploitation

Cible de référence : **PROX-DOCKER** (`192.168.1.162`, groupe Ansible `docker_media`),
port HTTPS **10020**. Toute autre machine Docker convient.

## Prérequis

- Docker Engine avec le plugin Compose ;
- accès sortant HTTPS vers les services que vous activerez ([connecteurs](CONNECTORS.md)). Aucun compte externe n'est nécessaire.

## Emplacements

| Élément | Chemin |
| --- | --- |
| Fichiers de déploiement | `/opt/apps/manakura` |
| Variables non secrètes | `/opt/apps/manakura/.env` |
| Secrets | `/etc/manakura` (hors Git, mode 700) |
| Données (SQLite) | volume Docker `manakura_manga_data` |
| CA locale Caddy | volume `manakura_caddy_data` |

## Option A — Ansible / Semaphore (homelab DMS-PROD)

**Aucune intervention sur le serveur.** Le projet est déclaré dans le catalogue sous
l'identifiant `manakura` (type *project*, cible `docker_media`). La tâche
Semaphore des projets :

1. crée `/etc/manakura` (fichiers de secrets facultatifs, vides par défaut :
   aucun mot de passe n'est généré, c'est l'assistant qui crée le compte) ;
2. écrit `/opt/apps/manakura/settings.env` (réglages non secrets, réécrit à
   chaque déploiement depuis l'inventaire) — il remplace le `.env` du mode manuel ;
3. clone ce dépôt dans `/opt/apps/manakura/src` (branche `main` par défaut,
   variables `manakura_git_repo` / `manakura_git_version`), construit l'image et
   lance `docker compose up` (le `compose.yml` de déploiement est maintenu dans DMS-PROD,
   `ANSIBLE/playbooks/docker/projects/manakura`) ;
4. reconstruit l'image après un nouveau commit, redémarre l'application si un secret a changé, vérifie `https://<hôte>:10020/health`
   et affiche l'adresse d'accès dans le log (jamais de secret).

### Première installation (assistant)

Au premier déploiement, aucun compte n'existe : la première visite de
`https://192.168.1.162:10020` ouvre l'assistant **Première installation** (utilisateur et
mot de passe ; webhook Discord facultatif). Aucune source n'est demandée. Le compte et la clé de
session sont enregistrés dans le volume de données ; l'assistant **disparaît
définitivement** et ne revient pas aux déploiements suivants (le volume est conservé).
L'accueil propose ensuite d'ajouter une série à la main, de scanner un code-barres ou d'importer un fichier
([Démarrer](utilisation.md#démarrer)). Une source se connecte plus tard, si vous le voulez, dans
**Paramètres › Connecteurs** : sa lecture dépend du site et peut s'arrêter s'il change
([sources et limites](sources-et-limites.md)). Sans source, aucun site de collection n'est contacté.

Garde-fous : l'assistant n'accepte que les adresses du réseau local (privées), et ne crée
qu'un compte (le second essai reçoit 409) ; les suivants s'ajoutent dans
**Profil** ([guide](COLLECTIONS.md#donner-un-compte-à-quelquun)). Faire la première visite juste après
le déploiement. Ensuite, le mot de passe se change dans
**Profil › Mon compte**, la source dans **Paramètres › Connecteurs**, le webhook aussi.

Pour réinstaller de zéro (rare) : supprimer le volume `manakura_manga_data`, ce
qui efface aussi la liste d'achats et les réglages.

### Secrets dans l'environnement Semaphore (facultatif)

Utiles seulement pour imposer une valeur depuis Semaphore ; ils **priment** sur
l'assistant et les Paramètres, et y apparaissent comme « défini par le déploiement ».

| Variable (secret) | Effet |
| --- | --- |
| `MANAKURA_ADMIN_PASSWORD` | mot de passe imposé (l'assistant ne s'affiche pas ; utilisateur `manakura_admin_user`) |
| `MANAKURA_DISCORD_WEBHOOK` | webhook Discord imposé |
| `MANAKURA_SMTP_PASSWORD` | mot de passe SMTP, avec `manakura_smtp_host` (sinon : à saisir dans l'interface) |
| `MANAKURA_GOOGLE_BOOKS_API_KEY` | clé Google Books (gratuite, console Google Cloud) : quota propre au lieu du quota anonyme souvent épuisé |

Une valeur définie est réécrite à chaque déploiement et l'application redémarre. Retirer
une variable de Semaphore ne vide pas le fichier déjà écrit sur l'hôte.

### Réglages par VM (`inventories/host_vars/<VM>.yml`, optionnel)

| Variable | Défaut |
| --- | --- |
| `manakura_mangacollec_user` | vide : aucune source. Valeur de départ facultative, modifiable dans l'interface |
| `manakura_https_port` | `10020` |
| `manakura_admin_user` | `admin` |
| `manakura_sync_hour` / `manakura_notify_hour` | `4` / `9` |
| `manakura_smtp_host`, `manakura_smtp_port`, `manakura_smtp_user`, `manakura_smtp_from` | vide, `587`, vide, vide |
| `manakura_mail_default_to` | vide |

`SITE_ADDRESS` (adresse du certificat) prend automatiquement l'`ansible_host` de la VM.
Le déploiement s'arrête si le port HTTPS est déjà pris par un autre service.

En ligne de commande depuis `ANSIBLE/` :

```sh
ansible-playbook playbooks/docker/projects/manakura/install.yml
```

## Option B — Docker Compose manuel (hors homelab, ou publication GitHub)

```sh
sudo -i
cd /opt/apps/manakura          # copie de ce dossier (sans .venv, data, secrets)

# 1. Variables non secrètes
cp .env.example .env
vi .env                                  # SITE_ADDRESS, HTTPS_PORT… (MANGACOLLEC_USER peut rester vide)

# 2. Image
docker compose build

# 3. Démarrage, puis première visite = assistant de première installation
docker compose up -d
docker compose ps
```

Facultatif, pour imposer un mot de passe sans assistant : `init_secrets.py` crée
`admin_password`, `admin_hash`, `session_secret` et deux fichiers vides
(`discord_webhook`, `smtp_password`), sans rien afficher :

```sh
install -d -m 700 /etc/manakura
docker run --rm --user root -v /etc/manakura:/bootstrap manakura:local \
  python init_secrets.py --directory /bootstrap --owner 10001
```

## Premier accès

1. Ouvrir `https://192.168.1.162:10020` depuis le réseau local → assistant de première
   installation (ou page de connexion si un mot de passe a été imposé).
2. Ajoutez une première série à la main, scannez un tome ou importez un fichier ([Démarrer](utilisation.md#démarrer)).

### Certificat HTTPS

Caddy utilise une CA locale. Pour supprimer l'avertissement du navigateur, importer sa
racine sur les postes et téléphones :

```sh
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./manakura-root.crt
```

Le certificat public est aussi servi sur `https://<adresse>:10020/ca.crt` ; l'application Android le lit et fait confirmer
son empreinte (voir [MOBILE.md](MOBILE.md)). Ne jamais exporter la clé privée de cette CA.

### Relier ce serveur à un autre

Un serveur peut se synchroniser avec un autre, ManaKura.fr par exemple : **Paramètres › Synchronisation › Synchroniser avec**, avec le compte qu'on a là-bas. Réservé à l'Admin, collection par
collection. Les modifications passent dans les deux sens : dans la minute depuis ce serveur, toutes les cinq minutes depuis l'autre. Les deux serveurs doivent avoir la même version de données. Chacun
garde ses connecteurs, ses relevés de prix, ses alertes, ses comptes et ses liens publics.

### Serveur public

Pour ouvrir ManaKura sur Internet, sous un nom de domaine. Il faut une machine où Docker tourne en permanence (un VPS) : un hébergement web mutualisé ne convient pas.

1. Chez le gestionnaire du domaine, faites pointer le nom (par exemple `app.exemple.fr`) vers l'adresse IP de la machine. Ouvrez ses ports 80 et 443.
2. Dans `.env` : `PUBLIC_DOMAIN=app.exemple.fr` et `HTTPS_PORT=443`.
3. Créez le mot de passe de l'Admin **avant** le premier démarrage, avec `init_secrets.py` ([ci-dessus](#option-b--docker-compose-manuel-hors-homelab-ou-publication-github)) : l'assistant de
   première installation ne s'ouvre que depuis un réseau local.
4. Démarrez avec les deux fichiers ; Caddy demande et renouvelle seul un certificat reconnu :

```sh
docker compose -f compose.yml -f compose.public.yml up -d
```

Gardez une copie des sauvegardes hors de la machine (`BACKUP_HOST_DIR`). Les comptes sont créés par l'Admin : il n'y a pas d'inscription libre. Pour que chacun y dépose ses collections :
**Profil et collections › Collections des utilisateurs**. Cette installation publique n'a pas encore été essayée en conditions réelles.

### Changer le mot de passe

Compte créé par l'assistant : **Profil › Mon compte**. Mot de passe imposé
par Semaphore : modifier `MANAKURA_ADMIN_PASSWORD` et redéployer. Mode manuel :

```sh
docker run --rm --user root -v /etc/manakura:/bootstrap manakura:local \
  python init_secrets.py --directory /bootstrap --owner 10001 --reset-password
docker compose restart app
```

Les sessions ouvertes restent valides jusqu'à expiration ; pour les révoquer toutes,
remplacer aussi `session_secret` par une nouvelle valeur aléatoire.

## Alertes Discord

1. Discord → salon → *Modifier le salon* → *Intégrations* → *Webhooks* → *Nouveau webhook* → copier l'URL.
2. La coller dans l'assistant, ou plus tard dans **Paramètres › Notifications › Discord**
   (ou la définir dans Semaphore : `MANAKURA_DISCORD_WEBHOOK`).
3. Choisir les alertes à envoyer dans **Paramètres › Notifications**.

Envois automatiques, chaque jour à partir de `NOTIFY_HOUR` (9 h par défaut) :

- un rappel *N* jours avant la sortie (par défaut 7 jours, puis le jour J) pour chaque tome
  **non possédé** d'une édition **suivie**, avec des liens vers les boutiques ;
- un message dès qu'une synchronisation découvre un **nouveau tome annoncé** dans une
  édition suivie.

Chaque alerte n'est envoyée qu'une fois.

## E-mail (optionnel)

Le plus simple : **Paramètres › Notifications › E-mail (SMTP)**, puis « Tester ». Sinon, par le
déploiement (prioritaire, la saisie est alors verrouillée) :

Renseigner dans `.env` : `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_FROM`,
`MAIL_DEFAULT_TO` (destinataire proposé par défaut) ; mettre le mot de passe SMTP dans
`/etc/manakura/smtp_password`, puis `docker compose up -d`.

Pour Gmail : mot de passe d'application, `smtp.gmail.com`, port 587, STARTTLS.
Sans serveur d'envoi, téléchargez le fichier (Excel, PDF ou CSV) et joignez-le vous-même.

## Mise à jour

```sh
git pull && docker compose up -d --build && docker compose restart proxy
```

(ou relancer la tâche Semaphore en mode *Mettre à jour*). Les données sont conservées : les
migrations du schéma s'appliquent au démarrage, après une sauvegarde automatique.

**Avec l'application Android, mettez les deux à jour ensemble.** Une version de données différente suspend la synchronisation, sans rien perdre
([Mises à jour Android](MISES-A-JOUR.md)). L'image Docker contient un APK.

Pour être prévenu d'une nouvelle version : **Paramètres › Mises à jour**, activer
« Vérifier automatiquement » (connecteur `github`, une requête par jour au plus vers l'API publique
de GitHub). ManaKura affiche alors un message au démarrage (« Me prévenir sur cet appareil » le coupe) et les notes de version ; il
n'installe rien lui-même.

### Passer à la 0.17.0

Le projet Docker, ses volumes et ses dossiers s'appellent maintenant `manakura`. Sans copie, le nouveau projet démarrerait **vide** ; vos anciens volumes, eux, restent intacts.

Avec `ANCIEN` = le nom affiché par `docker compose ls` :

```sh
ANCIEN=…                                          # nom de l'ancien projet
docker compose -p "$ANCIEN" down                  # sans -v : les volumes restent
for v in manga_data caddy_data caddy_config; do
  docker volume create --label com.docker.compose.project=manakura --label com.docker.compose.volume=$v manakura_$v
  docker run --rm -v "${ANCIEN}_$v":/from:ro -v manakura_$v:/to caddy:2-alpine sh -c "cp -a /from/. /to/"
done
git pull && docker compose up -d --build
```

Dans `.env`, la variable du dossier des secrets devient `MANAKURA_SECRETS_DIR`. Au premier démarrage, l'application renomme sa base. L'adresse et le port ne changent pas ; reconnectez-vous
et vérifiez votre collection avant de supprimer les anciens volumes. **Retour arrière** : `docker compose down`, puis relancez l'ancienne version ; elle retrouve ses volumes tels
qu'ils étaient à l'arrêt.

## Sauvegarde et restauration

**Depuis l'interface** : Paramètres › Sauvegardes › « Tout le serveur » télécharge une archive vérifiée de toutes les collections, que vous pouvez
chiffrer. Une phrase secrète perdue rend la copie illisible. Restauration, comptes et changement de serveur :
[Sauvegarder, restaurer, synchroniser](SAUVEGARDES.md).

**Chaque nuit**, le serveur écrit la même archive dans `BACKUP_HOST_DIR` ([réglage](configuration.md)). **Elle n'est
chiffrée qu'une fois une phrase secrète définie** dans Paramètres › Sauvegardes › [Sauvegarde de nuit](SAUVEGARDES.md#chiffrer-la-sauvegarde-de-nuit) : faites-le dès
l'installation, et recopiez ce dossier sur une autre machine. Elle ne contient ni mots de passe ni clés.

**Tout le volume, secrets compris**, pour remettre en place exactement la même installation. À sauvegarder ensemble : le volume `manakura_manga_data` (compte, clé de
session, webhook, liste d'achats, prix relevés, réglages, historique des alertes) et
`/etc/manakura`. Ne comptez pas sur une source connectée pour reconstruire votre collection : si le site change,
ses données ne peuvent plus être relues.

```sh
docker run --rm -v manakura_manga_data:/data -v "$PWD":/backup alpine \
  tar czf /backup/manakura-data.tgz -C /data .
```

Les scripts `DOCKER/backup_docker_volumes.sh` / `restore_docker_volumes.sh` du dépôt
DMS-PROD s'appliquent aussi à ce volume.

## Supervision

- `GET /health` (sans authentification) renvoie `{"status": "ok"}` ; le conteneur
  `app` a un healthcheck Docker.
- Le journal des 10 dernières synchronisations est visible dans **Paramètres › Aide et diagnostic**, « Informations techniques ».
- Logs : `docker compose logs -f app`.

## Dépannage

| Symptôme | Cause probable |
| --- | --- |
| Synchronisation « erreur : Collection publique introuvable » | pseudo erroné ou profil privé : la source doit afficher votre collection sans connexion |
| « MangaCollec a changé ses pages » (avant : « Structure de page inattendue ») | rien à réparer chez vous : la collection est intacte. Continuez à la main, par ISBN ou par fichier ; voir [sources et limites](sources-et-limites.md) |
| Éditeur « ? » | avec une source connectée, page de la série pas encore lue. Sinon, corrigez l'éditeur sur la fiche |
| Aucune idée proposée | activez AniList dans Connecteurs ; les suggestions du catalogue viennent, elles, d'une source connectée |
| Prix « bloqué (anti-robot) » | normal pour certaines boutiques : utiliser le lien |
| Connexion refusée 429 | 5 échecs en 15 min depuis la même IP : patienter |
