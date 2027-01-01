# ManaKura — règles communes

Un seul nom partout : **ManaKura** à l'écran et dans les textes, `manakura` dans le code et les identifiants. Les anciens noms ne se trouvent que dans
`app/legacy.py`, qui relit les anciennes bases et sauvegardes ; un test l'impose.

Bibliothèque de mangas : FastAPI, SQLite, modules ES sans build, Python 3.13. Le même code tourne sur un serveur Docker, dans un navigateur (PWA)
et dans l'application Android (Chaquopy et WebView). Répondre et documenter en français.

## Ce que le produit garantit

- **Autonome d'abord** : tout fonctionne sans abonnement, sans serveur et sans compte Internet. Une installation neuve ne contacte aucun
  site, sauf les sources de base déclarées dans `app/connectors.py`.
- **Aucune perte** : fonction, route, donnée ou montant existants sont conservés. Possession, lecture, commande et précommande sont distinctes ;
  le registre `ledger` est la seule source du montant payé.
- **Aucune invention** : ni prix, ni résultat externe, ni compatibilité annoncée sans vérification réelle.
- **Connecteurs** : dans la documentation, écrire « connecteurs » ou « sources connectées ». Aucun service n'est mis en avant ; un nom propre
  n'apparaît que pour distinguer les services (`docs/CONNECTORS.md`, tableau de compatibilité) ou désigner un réglage qui le porte. Pages publiques et
  API officielles seulement, sans contourner de protection.

## Interface : identité ManaKura (validée, à reproduire et non à réinventer)

- Référence : `docs/DESIGN-SYSTEM.md`, charte de la marque : `docs/CHARTE-GRAPHIQUE.md` ; valeurs : `app/static/v4/css/tokens.css`. Une bibliothèque, pas un tableau de bord d'administration.
- Couleurs, rayons, espaces : jetons seulement. Orchidée = action ou sélection ; vert = lu. Un état se lit aussi sans la couleur.
- Réutiliser les composants de `core/ui.js`. Une seule interface pour le site, la PWA et Android : pas de deuxième front, pas d'écran Kotlin.
- **Mêmes fonctions partout** (site, téléphone, application) : seule la mise en page change. Une action masquée à une taille a son équivalent visible ; seules exceptions, celles qui
  exigent un serveur (partage, comptes, adresses publiées).
- Clair, sombre et système ; 390, 768, 1440 et 1920 px ; cibles tactiles de 44 px ; clavier et focus visibles.
- Polices et images locales, CSP stricte, aucun CDN. Logo : fichiers de `Charte graphique/` seulement (référence, à ne pas modifier), ni redessinés, ni recolorés, ni étirés ;
  le logo complet avec la maison partout, la maison dans l'onglet du navigateur, la fleur seulement dans l'en-tête du téléphone ; version sombre dédiée, jamais de cartouche blanc.

## Données et droits

- Une collection = un fichier SQLite. `db.session()` ouvre celle du contexte ; un fil d'arrière-plan se lance avec `db.spawn`. Chemins :
  `db.path()` et `db.directory()`. Comptes, droits et suivis de créateurs : `app/registry.py`. Contrats : `docs/CONTRATS.md`.
- Chaque lecture et chaque écriture est contrôlée côté serveur : exports, fichiers, liens de partage, recherche et synchronisation compris. État
  en mémoire et caches : par collection. Les secrets du déploiement ne servent que la collection par défaut.
- Migration : nouvelle entrée numérotée, jamais de modification d'une entrée publiée, sans perte, testée depuis une base ancienne. Une table
  personnelle ajoutée se déclare dans `records.TABLES` pour circuler entre téléphone et serveur.
- Exemplaires : `copies` = exemplaires en plus du premier. Le dernier exemplaire et un exemplaire prêté ne se vendent pas. Une opération
  rejouée n'a pas de second effet.
- Android utilise Pydantic 1 : modèles par `app/schemas.py`, pas de dépendance compilée sans vérification.

## Travailler

- Travailler sur la branche `dev` ; `main` ne porte que les versions publiées (version GitHub, APK, déploiement). Dépôt public : `dev` reste locale,
  ne pas l'envoyer sans demande ; passer `dev` dans `main` vaut publication, donc sur demande aussi. Examiner `git status --short --branch` et le diff avant de commencer ; ne jamais écraser, annuler ou remiser le travail
  d'un autre. **Commit, push, version GitHub, APK et déploiement : seulement sur demande de l'utilisateur.** Semaphore est une opération distincte.
- Ne jamais toucher à `data/`, aux secrets ni à la clé de signature (hors du dépôt, voir `android/README.md`). `DATA_DIR` temporaire, données fictives
  (`tools/devserver.py`), port local, connecteurs coupés.
- Un APK se publie avec `APP_VERSION`, `versionName` et `versionCode` alignés (`android/README.md`). Ne pas présenter un ancien APK comme portant les
  nouveautés du code.
- Code simple et localisé ; commentaire sur le pourquoi. Pas de nouvelle dépendance sans nécessité.

## Vérifier

- `python -m unittest discover -s tests -t .` · `python tools/check_css_classes.py` · `git diff --check`
- Navigateur : `E2E=1 python -m unittest discover -s tests/e2e -t .` (Chromium de Playwright installé). Lancer les modules de tests en parallèle quand
  c'est possible, chacun avec son `DATA_DIR`.
- Android : `gradlew assembleDebug` dans `android/` (`-Pabi=x86_64` pour un émulateur).

## Documenter

- Mettre à jour la page concernée avec le code. Distinguer livré, expérimental et prévu. Captures réelles, données fictives, texte alternatif ;
  préciser navigateur mobile ou APK. Ne pas réécrire l'historique (`CHANGELOG`).
- Fin de lot : demandes et critères dans `docs/BACKLOG.md` ; état, preuves réellement exécutées, limites et prochaine action dans `docs/SUIVI.md`,
  en remplaçant ce qui est périmé. Pas de rapport d'audit ni de brief versionné.
- Licence non choisie : voir `docs/LICENCE-ETUDE.md`, ne rien annoncer comme « open source ».
