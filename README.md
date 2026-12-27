<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/branding/logo-readme-dark.png">
    <img alt="MangaTrack, bibliothèque de mangas" src="docs/branding/logo-readme-light.png" width="440">
  </picture>
</p>

**Votre collection de mangas, chez vous.** Ce que vous possédez, ce qu'il vous reste à lire,
ce qui vous manque, ce qui sort et ce que vous pouvez encore dépenser ce mois-ci, sur une seule
application auto-hébergée, gratuite et sans publicité.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/accueil-ordinateur-sombre.png">
  <img alt="Accueil de MangaTrack sur ordinateur : chiffres clés et prochaines lectures" src="docs/images/accueil-ordinateur.png">
</picture>

> Projet personnel, **non affilié** aux sites et services auxquels il peut se connecter.
> Captures réalisées avec des données fictives.

---

## En bref

- 📚 **Votre collection vous appartient** : MangaTrack est la référence. Les sites externes
  sont des connecteurs facultatifs, jamais obligatoires.
- ✍️ **Commencez comme vous voulez** : ajoutez une série à la main, scannez un code-barres, saisissez un ISBN ou importez un
  fichier CSV ou Excel.
- 🔎 **Recherche naturelle** : tapez « Boruto tome 4 », un ISBN ou `editeur:kana lu:non`.
- 💶 **Budget réel** : ce que vous avez payé, ce qui est engagé, ce qu'il reste ce mois-ci et
  quoi acheter en priorité.
- 🏪 **Mode magasin** : scannez un code-barres en librairie, MangaTrack vous dit si vous l'avez déjà.
- 📱 **Ordinateur et téléphone** : barre latérale complète et pleine largeur sur grand écran,
  application installable sur le téléphone.
- 🔒 **Vous choisissez ce qui se connecte** : chaque service s'active un par un. Un seul est actif d'office, le catalogue
  public de la Bibliothèque nationale de France, pour les prix éditeur.

## Ce que vous pouvez faire

| Je veux… | Où |
| --- | --- |
| Voir l'essentiel d'un coup d'œil | **Accueil** : chiffres clés, puis À lire, Budget et achats, Compléter ma collection, Suivi |
| Parcourir mes séries | **Collection** : mur de couvertures ou liste, fiche détaillée par série, détail d'un tome affiché sous sa grille |
| Savoir quoi lire ensuite | **Collection › Lecture** et « Continuer ma lecture » sur l'accueil |
| Gérer mes achats | **Achats** : liste d'achats, envies, budget du mois, plan d'achat, calendrier des sorties (.ics) |
| Ne pas racheter un tome en boutique | **Mode magasin** : scan ou « titre tome N » |
| Suivre mes prêts, vendre mes doubles | **Collection › Prêts / Doublons / À vendre** ([guide](docs/VENTES.md)) |
| Séparer ou partager des collections | **Paramètres › Collections et comptes** ([guide](docs/COLLECTIONS.md)) |
| Comprendre ma collection | **Statistiques** : valeur, complétion, rythme de lecture et d'achat, éditeurs, auteurs… |
| Suivre un auteur | **Collection › Créateurs suivis** : ses nouvelles œuvres citées par vos sources connectées |
| Importer ou exporter ma collection | **Paramètres › Importer / Exporter** : CSV, Excel ou liste d'ISBN, avec aperçu et annulation ([guide](docs/ECHANGES.md)) |
| Sauvegarder | **Paramètres › Collection et données** : sauvegarde personnelle ou base complète |
| Comparer avec une source connectée, si j'en ai une | **Écarts entre sources** : choisir qui a raison, puis suivre le guide |
| Savoir s'il existe une nouvelle version | **Paramètres › Aide et diagnostic** |
| Signaler un bug ou proposer une idée | **Paramètres › Aide et diagnostic** : rapport à télécharger, envoyer par e-mail ou ouvrir en ticket GitHub |

Le guide complet des écrans est dans [docs/utilisation.md](docs/utilisation.md).

### Sur ordinateur

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/collection-ordinateur-sombre.png">
  <img alt="Collection sur ordinateur : mur de couvertures, filtres et progression de chaque série" src="docs/images/collection-ordinateur-clair.png">
</picture>

### Sur téléphone

<p align="center">
  <img alt="Accueil sur téléphone, thème clair" src="docs/images/accueil-telephone.png" width="24%">
  <img alt="Collection sur téléphone, thème clair" src="docs/images/collection-telephone-clair.png" width="24%">
  <img alt="Accueil sur téléphone, thème sombre" src="docs/images/accueil-telephone-sombre.png" width="24%">
  <img alt="Collection sur téléphone, thème sombre" src="docs/images/collection-telephone-sombre.png" width="24%">
</p>

L'application Android et le site partagent cette interface (captures : navigateur mobile, 390 px). Le nouveau design arrivera dans
le prochain APK : la version 0.11.0 à télécharger affiche encore l'ancien.

## Démarrer

| Vous voulez… | Il vous faut |
| --- | --- |
| MangaTrack sur votre téléphone, sans rien installer d'autre | l'[application Android](docs/MOBILE.md#installer-lapplication-android) seule, sans compte |
| La même collection sur le téléphone et l'ordinateur | l'application Android et un [serveur](#installation-du-serveur), puis un [code d'association](docs/MOBILE.md#synchroniser-avec-votre-serveur-facultatif) |
| MangaTrack dans un navigateur (ordinateur, iPhone) | un [serveur](#installation-du-serveur) |

## Installation du serveur

Il faut une machine avec **Docker** (NAS, mini-PC, serveur domestique).

```sh
git clone https://github.com/Damsensei/MangaTrack.git && cd MangaTrack
cp .env.example .env          # facultatif : adresse du site, port…
docker compose up -d --build
```

Ouvrez ensuite `https://<adresse-de-la-machine>:10020` : l'assistant de **première installation**
crée votre compte (aucun mot de passe à préparer), puis vous propose d'ajouter vos premières séries à la main, de scanner vos tomes
ou d'importer un fichier. Aucune source à connecter.

Détails (certificat HTTPS, notifications Discord ou e-mail, sauvegardes, Ansible/Semaphore) :
[docs/installation.md](docs/installation.md).

### Mettre à jour

```sh
git pull && docker compose up -d --build && docker compose restart proxy
```

Les données sont conservées et le schéma est migré automatiquement (sauvegarde faite juste avant).
Pour être prévenu des nouvelles versions, activez la vérification dans
**Paramètres › Aide et diagnostic** (une requête par jour au plus vers GitHub, rien n'est
installé à votre place).

## Sur téléphone

**Android** : téléchargez [MangaTrack.apk](https://github.com/Damsensei/MangaTrack/releases/latest) ou prenez-le sur votre serveur
(page de connexion, ou Paramètres › Synchronisation). L'application est complète **sans serveur** ; si vous en avez un, associez-la
avec un code pour garder la même collection des deux côtés, même après des modifications hors ligne.
**iPhone** : ouvrez votre serveur dans Safari, puis « Sur l'écran d'accueil ».

Guide : [docs/MOBILE.md](docs/MOBILE.md).

## Respect des sites

MangaTrack lit uniquement des pages et API publiques, lentement, avec les connecteurs que vous
avez activés. Il n'utilise aucune API privée et ne contourne aucune protection anti-robot. C'est
pourquoi il **n'écrit jamais lui-même sur une source connectée** : il vous ouvre les bonnes pages, vous
validez, puis la synchronisation suivante vérifie. Détails : [docs/sources-et-limites.md](docs/sources-et-limites.md).

## Documentation

| Pour… | Lire |
| --- | --- |
| Utiliser l'application | [Utilisation](docs/utilisation.md) · [Importer et exporter](docs/ECHANGES.md) · [Créateurs suivis](docs/CREATEURS.md) · [Collections et partage](docs/COLLECTIONS.md) · [Ventes](docs/VENTES.md) · [Sources et limites](docs/sources-et-limites.md) · [Comparatif](docs/comparatif.md) |
| L'installer et l'exploiter | [Installation](docs/installation.md) · [Configuration](docs/configuration.md) · [Sécurité](docs/SECURITY.md) |
| Suivre son évolution | [Journal des versions](CHANGELOG.md) · [Feuille de route](docs/ROADMAP.md) · [Mobile](docs/MOBILE.md) |
| Contribuer | [Architecture](docs/architecture.md) · [API](docs/API-V4.md) · [Modèle de données](docs/DATA-MODEL.md) · [Connecteurs](docs/CONNECTORS.md) · [Design system](docs/DESIGN-SYSTEM.md) |

L'index de tous les documents est dans [docs/README.md](docs/README.md).

## Développement

```sh
python -m venv .venv && . .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -t .          # aucun accès réseau
python tools/devserver.py --profile complexe --port 8801   # données fictives
```

Stack : Python 3.13, FastAPI, SQLite ; interface en JavaScript sans build ni dépendance externe,
CSP stricte. Méthode de travail : [docs/DEVELOPMENT-WORKFLOW.md](docs/DEVELOPMENT-WORKFLOW.md).

## Licence

À définir : aucune licence n'est encore accordée ([étude](docs/LICENCE-ETUDE.md)).
