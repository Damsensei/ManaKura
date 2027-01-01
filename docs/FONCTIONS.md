# Ce que fait ManaKura, selon votre installation

Trois façons de l'utiliser, ce qui marche dans chacune, et ce qui a vraiment été essayé. État du code au 01/01/2027.

| État | Sens |
| --- | --- |
| **Livré** | dans la version 0.26.0, à télécharger aujourd'hui (l'ensemble reste en bêta) |
| **Prévu** | pas commencé ou pas utilisable |

| Preuve | Sens |
| --- | --- |
| **Vérifié** | essayé dans un vrai navigateur (Chromium) ou dans l'émulateur Android 15, avec des données fictives |
| **Simulé** | tests automatiques, avec de fausses réponses ou de faux fichiers à la place du service |
| **Non vérifié** | jamais essayé |

Aucun essai n'a encore été noté sur un téléphone réel.

## Démarrer en quelques minutes

### 1. Application Android seule

1. Téléchargez [ManaKura.apk](https://github.com/Damsensei/ManaKura/releases/latest) et ouvrez-le (Android 10 ou plus récent, 64 bits).
2. Touchez ＋ : ajoutez une série, scannez un tome ou importez un fichier.
3. Gardez une copie ailleurs que sur le téléphone ([sauvegarder](SAUVEGARDES.md#sur-le-téléphone)).

**Hors ligne** : tout, sauf ce qui interroge un site (recherche en ligne, prix, alertes, mises à jour).

### 2. Application Android et serveur

1. Installez le serveur (ci-dessous), puis l'application (ci-dessus), à la même version.
2. Dans l'application : **Paramètres › Synchronisation › Mon serveur**, son adresse, votre nom et votre mot de passe.
3. Choisissez les collections à synchroniser ([détail](MOBILE.md#synchroniser-avec-votre-serveur-facultatif)).

**Hors ligne** : l'application garde tout ce qu'elle fait seule. Vos modifications partent quand le serveur est de nouveau joignable et
l'application ouverte.

### 3. Navigateur, avec Docker

```sh
git clone https://github.com/Damsensei/ManaKura.git && cd ManaKura
cp .env.example .env          # facultatif : adresse du site, port…
docker compose up -d --build
```

Ouvrez `https://<adresse-de-la-machine>:10020` et créez votre compte ([détail](installation.md)).

**Hors ligne** : la dernière copie de la collection se consulte. Lecture, possession, suivi et liste d'achats se modifient et partent au retour
du réseau. Avec un réseau lent, l'écran n'attend pas l'envoi. Budget, plan, prix, ventes et réglages attendent le serveur. Le navigateur doit faire confiance au
[certificat](installation.md#certificat-https).

## Fonctions par mode

| Fonction | Android seule | Android et serveur | Navigateur et Docker | État |
| --- | --- | --- | --- | --- |
| Collection, lecture, exemplaires, prêts | oui | oui | oui | Livré |
| Personnage : portrait, niveau, Ascendance, voie, mana, caractéristiques, pouvoirs et grimoire, hauts faits, quêtes, parcours | oui | oui | oui | Livré |
| Achats, envies, budget, statistiques | oui | oui | oui | Livré |
| Scan d'un code-barres | oui | oui | selon le navigateur, sinon ISBN à saisir | Livré |
| Sources, prix, alertes Discord | application ouverte | par le serveur | oui | Livré |
| Synchronisation téléphone et serveur | sans objet | application ouverte | sans objet | Livré |
| Liste cadeaux et agenda publiés en ligne | non | depuis le serveur | oui | Livré |
| Jeton d'API en lecture seule | non | depuis le serveur | oui | Livré |
| Identité visuelle ManaKura | oui | oui | oui | Livré |
| Import avec colonnes à associer, annulation | oui | oui | oui | Livré |
| Ventes des doubles | oui | oui, écarts tranchés sur le téléphone | oui | Livré |
| Créateurs suivis | application ouverte | par le serveur | oui | Livré |
| Plusieurs collections | oui, par profils sans mot de passe | oui | oui, par comptes | Livré |
| Déplacer des séries d'une collection à l'autre | oui | oui | oui | Livré |
| Comptes Utilisateur et Viewer | non | oui, sur invitation | oui | Livré |
| Lien public d'une collection, sans compte | non | depuis le serveur | oui | Livré |
| Sauvegarde complète, chiffrée au choix | oui | oui | oui | Livré |
| Sauvegarde programmée | oui, dossier au choix | oui | chaque nuit, chiffrée si une phrase est définie | Livré |
| Mise à jour | proposée, puis confirmée | l'application et le serveur, ensemble | par vous, avec Docker | Livré |
| Application iPhone, magasins d'applications | — | — | site sur l'écran d'accueil | Prévu |
| Synchronisation entre deux serveurs | sans objet | sans objet | serveurs allumés | Livré |
| Serveur public ManaKura.fr | non | non | non | Prévu |

**Preuves.** Navigateur : tests automatiques sur les écrans ci-dessus, à 390, 768, 1440 et 1920 px, en clair et en sombre. Émulateur : installation,
scan, synchronisation, sauvegarde et mise à jour ; les autres écrans sont ceux du navigateur et n'y ont pas tous été rejoués. Sites externes, prix et alertes : simulés dans les tests.

## Fichiers et autres services

| Échange | Preuve | État |
| --- | --- | --- |
| CSV ManaKura, export puis réimport | vérifié | Livré |
| Tableur, autre logiciel (CSV, Excel) avec colonnes à associer | vérifié avec des fichiers fictifs | Livré |
| Liste d'ISBN, import et export | vérifié dans ManaKura ; non vérifié chez un autre service | Livré |
| Bubble → ManaKura | **non vérifié** : aucun vrai fichier disponible | Livré |
| ManaKura → Bubble | **non vérifié** : demande un compte | Livré |
| MangaCollec → ManaKura | lecture **interrompue** depuis le 27/12/2026, aucun fichier documenté | À l'arrêt |
| ManaKura → MangaCollec | report à la main, guidé ; aucun fichier documenté | Livré |

Détail et sources : [Interopérabilité](INTEROPERABILITE.md).

## Où ranger une sauvegarde

| Emplacement | Preuve |
| --- | --- |
| Stockage du téléphone (Documents, Téléchargements) | vérifié dans l'émulateur |
| Téléchargement depuis le navigateur | vérifié |
| Dossier de nuit du serveur (`BACKUP_DIR`) | simulé |
| Carte SD, clé USB | **non vérifié** |
| Google Drive, OneDrive, Dropbox | **non vérifié** ; ManaKura ne s'y connecte pas lui-même |

Détail : [Sauvegarder, restaurer, synchroniser](SAUVEGARDES.md#où-ranger-la-copie).
