# Suivi

État du projet pour reprendre le travail. Remplacer ce qui est périmé : l'historique est dans Git et dans le [journal des versions](../CHANGELOG.md).

## État

- 0.26.0 : pouvoirs (ex-invocations) et lexique illustrés, dessins choisis par `tools/illustrations.py` et auteurs cités dans Paramètres › Crédits ; caractéristiques expliquées sur la fiche ; MangaCollec comparé à tout le profil (`app/profile_view.py`), plus à une seule collection.
- 0.25.0 : lexique dans Paramètres (`pages/parametres-lexique.js`), à relire quand une règle ou un mot change ; déplacement de séries entre collections (`app/moves.py`, [guide](COLLECTIONS.md#déplacer-des-séries)) ; recevoir d'autres collections sur un téléphone déjà relié.
- 0.24.0 : personnage préparé avec ChatGPT, sept matrices, niveau 100 et Ascendance, voie consacrée, hauts faits, vingt portraits ([règles](personnage/README.md)). Vingt scénarios dans `tests/fixtures/progression.json`.
- Version du code : **0.26.0**, bêta. APK `versionCode` 2600, schéma **v22**. Branche `main`.
- 0.17.0 : nouvelle charte, un seul nom (application Android, projet Docker, base, fichiers, variables), documents de travail périmés supprimés.
- 0.17.1 : logo complet avec la maison, version sombre du logo (`tools/logo_sombre.py`), Paramètres ouverts par la roue seule sur ordinateur.
- 0.18.0 : Profil et comptes, suppression d'un compte ou d'un profil, prix payé jamais estimé, lecture sans réseau, correctifs de l'audit, maison dans l'onglet.
- 0.18.1 : mêmes fonctions sur téléphone et ordinateur (menu de profil, thème, aide de la recherche, Mon parcours).
- 0.19.0 : changement de collection en un geste, « Toutes les collections » modifiable, « À vérifier », classes, enregistrement d'abord sur l'appareil ([guide](COLLECTIONS.md), [contrats](CONTRATS.md)).
- 0.20.0 : Admin, Utilisateur, Viewer, vitrine et lien public sans dépenses, invitation Android, Profil à gauche, maison sur téléphone ([guide](COLLECTIONS.md), [sécurité](SECURITY.md)).
- 0.23.0 : synchronisation avec ManaKura.fr (pas encore ouvert) ou un serveur, par compte ; serveur relié à un serveur ; installation publique préparée ([téléphone](MOBILE.md#synchroniser-avec-votre-serveur-facultatif), [serveur](installation.md#relier-ce-serveur-à-un-autre)).
- 0.22.0 : tous les connecteurs sur une page, MangaCollec simple import, format de fichier décrit, Profil et Écarts dans Paramètres, accueil compact ([connecteurs](CONNECTORS.md), [formats](ECHANGES.md#décrire-un-format)).
- 0.21.1 : fiche sans argent, mana en réserve et potions, invocations à la place des compétences ([dossier du personnage](personnage/README.md)).
- 0.21.0 : page Personnage (niveau, mana, caractéristiques, quêtes, parcours), nom du personnage, Profil présenté comme les Paramètres, thème en un clic ([contrat](CONTRATS.md#personnage-appcharacterspy)).
- Passage depuis une version antérieure : [serveur](installation.md#passer-à-la-0170), [téléphone](MOBILE.md#passer-à-la-0170).

## Preuves de la 0.17.0 (30 décembre 2026)

- 770 tests serveur et 179 parcours navigateur, aucun échec sur le dernier passage de chaque module ; captures regardées en 390, 820 et 1440 px, clair et sombre.
- Base, CSV, JSON, zip et sauvegarde chiffrée d'une version antérieure relus à l'identique (532 tomes fictifs).
- Émulateur Android 15 (version x86_64, clé d'essai) : ancienne et nouvelle application côte à côte, sauvegarde chiffrée de la 0.16.0 restaurée à l'identique dans la
  0.17.0. Le choix du fichier dans le sélecteur d'Android n'a pas été rejoué. APK publié : paquet, version et signataire contrôlés.
- Déploiement réel par Ansible, de la 0.15.0 à la 0.17.0 : volumes, secrets et sauvegardes copiés, nombre de lignes de chaque table identique avant et après.

## Preuves de la 0.17.1 (30 décembre 2026)

- 770 tests serveur et 180 parcours navigateur, aucun échec ; captures regardées en clair et en sombre. APK : paquet, version et signataire contrôlés, sans essai sur
  émulateur.

## Preuves de la 0.18.0 (31 décembre 2026)

- Tests serveur et parcours navigateur au complet, aucun échec sur le dernier passage de chaque module ; captures du profil, des suppressions et de la lecture hors ligne regardées.
- Écran des profils du téléphone : réponses simulées dans un navigateur, sans essai sur émulateur ni sur téléphone. APK : paquet, version et signataire contrôlés.

## Preuves de la 0.19.0 (31 décembre 2026)

- 806 tests serveur (aussi avec les versions de l'application Android) et 274 parcours navigateur ; relecture indépendante de la file d'écritures, dix constats corrigés et testés.
- Émulateur Android 15 (version x86_64, clé de débogage) : mise à jour depuis la 0.18.1 sans perte, séries réunies, possession et annulation dans la collection nommée.
- Un contrôle échoue sur le poste Windows de développement seulement (type `image/webp` absent du système) ; la CI fait foi.

## Preuves de la 0.20.0 (1er janvier 2027)

- 830 tests serveur (aussi avec les versions de l'application Android) et 241 parcours navigateur ; relecture de sécurité indépendante, six constats corrigés et testés.
- Émulateur Android 15 (version x86_64, clé de débogage), serveur https local : mise à jour depuis la 0.19.0 sans perte, invitation d'un Viewer (prix refusés par
  le serveur et par le téléphone) et d'un Utilisateur (collection reçue et affichée aussitôt).
- Base fictive créée par la 0.18.0 puis ouverte par la 0.20.0 : tomes, comptes, partages et téléphone associé conservés ; l'ancien « lecteur » ne voit plus que la vitrine.
- Même exception que pour la 0.19.0 sur le poste Windows (`image/webp`) ; la CI fait foi.

## Preuves de la 0.21.0 (1er janvier 2027)

- Tests serveur, aussi avec les versions de l'application Android, et 250 parcours navigateur, aucun échec ; captures regardées de 390 à 1440 px, clair et sombre.
- Échange avec le code de la 0.20.0 : il garde, transmet et sauvegarde le nom du personnage sans l'afficher.
- Émulateur Android 15 (version x86_64, clé de débogage) : mise à jour depuis la 0.20.0 sans perte, nom donné au personnage, ancienne adresse du parcours, thème en un geste.

## Preuves de la 0.21.1 (1er janvier 2027)

- Tests serveur, aussi avec les versions de l'application Android, et parcours navigateur au complet ; captures regardées à 390 et 1440 px, clair et sombre.
- Aucun montant ni mot d'argent dans la fiche ni dans la réponse du serveur : vérifié par les tests.

## Preuves de la 0.22.0 (1er janvier 2027)

- 870 tests serveur, aussi avec les versions de l'application Android, et 254 parcours navigateur, aucun échec ; captures regardées à 390 et 1440 px, clair et sombre. Une retouche de style de la page Connecteurs a suivi : ses parcours et ceux de Paramètres ont été relancés.
- Émulateur Android 15 (version x86_64, clé de débogage) : mise à jour depuis la 0.21.1, collection identique, ancienne adresse du Profil redirigée, aucune erreur.
- Format décrit et import Bubble essayés avec des fichiers fictifs seulement.

## Preuves de la 0.23.0 (1er janvier 2027)

- 884 tests serveur, sous Pydantic 2 et sous Pydantic 1 (celui du téléphone), et 257 tests navigateur. `test_mobile` a relevé une lecture de l'adresse reconstruite par Starlette dans `app/link.py` : corrigée, puis les modules concernés repassés et l'APK reconstruit.
- Deux vrais serveurs HTTPS locaux à certificat privé : empreinte à confirmer, mauvais mot de passe refusé, serveur relié à lui-même refusé, échange dans les deux sens, dissociation.
- Émulateur Android : mise à jour de la 0.22.0 avec les données intactes, connexion à un serveur HTTPS local avec nom et mot de passe, collection du téléphone déposée, collection du serveur reçue, appareil listé. ManaKura.fr absent : aucun mot de passe demandé.
- `compose.public.yml` et `Caddyfile.public` : syntaxe validée par Docker Compose et Caddy. L'installation publique n'a jamais été faite.

## Preuves de la 0.24.0 (1er janvier 2027)

- 890 tests serveur, sous Pydantic 2 et sous Pydantic 1, et 258 tests navigateur.
- Profils fictifs de 642 et 4 401 tomes, 390 et 1 440 px, clair et sombre : fiche, grimoire, hauts faits, consécration, sans débordement ni erreur.
- Émulateur Android : mise à jour de la 0.23.0 avec les données intactes, portraits affichés, style changé et conservé.

## Preuves de la 0.25.0 (1er janvier 2027)

- 904 tests serveur, sous Pydantic 2 et sous Pydantic 1, et 265 tests navigateur. Déplacement aller et retour : fiches identiques à l'état de départ ; dépenses des deux collections égales avant et après, y compris avec les mêmes tomes des deux côtés.
- Émulateur Android : téléphone en 0.24.0 associé par code, donc avec une seule des deux collections du serveur ; mis à jour, données intactes ; l'autre collection reçue sans doublon, changement en un geste, série déplacée puis retrouvée dans la bonne collection du serveur. Serveur HTTPS local, données fictives. Pas d'essai sur un vrai téléphone.

## Preuves de la 0.26.0 (1er janvier 2027)

- 925 tests serveur sous Pydantic 2, 916 sous Pydantic 1 (sans `test_mobile`), 267 tests navigateur. Fiche, pouvoirs, lexique et crédits regardés en 390, 768, 1440 et 1920 px, clair et sombre : ni débordement ni erreur.
- Émulateur Android : mise à jour de la 0.25.0 avec les données intactes, pouvoirs, lexique et crédits affichés.
- Comparaison avec MangaCollec vérifiée sur données fictives seulement : la lecture du site est interrompue depuis le 27/12/2026. Pas d'essai sur un vrai téléphone.

## Prochaine action

Essai de la 0.26.0 sur un vrai téléphone, invitation comprise, puis retrait des anciens volumes du serveur quand l'utilisateur le décide.

## Non vérifié

- Vrai téléphone ; Google Drive, OneDrive, Dropbox, carte SD, clé USB ; vrai fichier d'un autre service.
- Relevé des prix sous le nom « ManaKura » : certaines boutiques n'ont pas été réessayées.
- Disponibilité du nom (INPI, EUIPO, domaine, magasins d'applications).

## En attente d'une décision

Licence ([étude](LICENCE-ETUDE.md)), notification Android quand une sauvegarde échoue, accès officiel à une source qui a fermé ses données publiques, essai d'un export
Bubble. Critères dans le [backlog](BACKLOG.md).

## Travailler

1. Reprise : skill `reprise`. Schéma : skill `migration`. Connecteur : skill `connecteurs`. Fin de lot : skill `revue-securite`.
2. `python -m venv .venv`, `pip install -r requirements-dev.txt`, `python -m playwright install chromium`.
3. Interface : modules ES de `app/static/v4/`, sans script ni style en ligne. `node --check` ne voit pas un import manquant : ouvrir la page.
4. Vérifier : commandes d'[AGENTS.md](../AGENTS.md), plus `ruff check app tests` et `pip-audit -r requirements.txt`. Regarder les captures.
5. Images de la documentation : `python tools/captures.py <dossier>`, relire, puis copier dans `docs/images/`.
6. Publier, sur accord : `APP_VERSION`, `versionName`, `versionCode`, CHANGELOG ; `pwsh android/publier.ps1` ; essai par-dessus la version précédente ; code et APK
   dans le même push. La CI crée la version GitHub. Le déploiement Semaphore est séparé.
