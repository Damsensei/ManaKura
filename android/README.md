# Application Android

Le serveur MangaTrack tourne dans l'application : Python 3.13 ([Chaquopy](https://chaquo.com/chaquopy/)) exécute `../app` sur
`127.0.0.1`, et une WebView affiche la même interface. Guides : [utilisation](../docs/MOBILE.md),
[sauvegardes](../docs/SAUVEGARDES.md), [mises à jour](../docs/MISES-A-JOUR.md).

| Fichier | Rôle |
| --- | --- |
| `Engine.kt` | démarre `app/phone.py`, une fois par processus |
| `MainActivity.kt` | WebView, caméra, choix de fichier, liens externes, lien d'association `mangatrack://synchro` |
| `Bridge.kt` | pont avec `app/static/v4/core/android.js` : scan (ZXing), enregistrement de fichiers, sauvegardes, mise à jour |
| `Vault.kt` | copie des sauvegardes vers le dossier choisi (Storage Access Framework), relecture, phrase gardée par le Keystore |
| `Updates.kt` | contrôle du paquet, de la version et du signataire d'un APK, installation par `PackageInstaller` |
| `Jobs.kt` | sauvegarde programmée et recherche de version, application fermée |
| `requirements.txt` | dépendances Python embarquées, versions exactes |
| `../app/link.py`, `../app/records.py` | synchronisation, côté téléphone et contenu échangé |

Pydantic 2 contient du code compilé indisponible pour Android : l'application embarque Pydantic 1. Le code partagé passe donc par
`app/schemas.py`, jamais par `pydantic` directement ; la CI lance la suite de tests avec les deux.

PyNaCl et cffi (sauvegardes chiffrées) contiennent aussi du code compilé : Chaquopy les fournit pour Android, dans des versions plus
anciennes que celles du serveur.

Les tâches programmées utilisent `JobScheduler`, fourni par Android : persistance après redémarrage, batterie et Wi-Fi sans la dépendance
WorkManager.

`build.gradle.kts` lit la version de données dans `../app/migrations.py` et l'inscrit dans le manifeste (`fr.mangatrack.schema`). Le serveur
et le téléphone savent ainsi, avant d'installer, si un APK pourra échanger.

Sécurité : une autre application du téléphone peut atteindre `127.0.0.1`, mais sans le cookie remis à la WebView elle reçoit un 403.

## Publier une version

L'APK contient le code de `app/` : **toute nouvelle version de MangaTrack demande un nouvel APK**. Si le schéma de la base a changé, l'ancien APK
ne peut plus échanger avec le serveur.

1. Même numéro dans `APP_VERSION` (`app/config.py`) et `versionName` (`app/build.gradle.kts`) ; augmenter `versionCode`.
2. `pwsh android/publier.ps1` : compile, signe et dépose `app/apk/MangaTrack.apk` avec sa fiche.
3. Commit, push sur `main`. L'image Docker embarque l'APK ; si les tests passent, GitHub crée la version `v<APP_VERSION>` avec le
   même fichier.

Outils : JDK 17, SDK Android 36 et Python 3.13 (`JAVA_HOME`, `ANDROID_HOME`, `MANGATRACK_PYTHON` ; le script trouve seul un Python
installé par `uv`).

## Essayer

`./gradlew assembleDebug lintDebug` ne demande pas de clé. Pour un émulateur de PC, ajouter `-Pabi=x86_64`.

Une mise à jour ne s'installe que si les deux APK ont la même signature : pour l'essayer, compiler deux versions avec la même clé (celle de
débogage suffit) et un `versionCode` différent. Une version `release` d'essai se signe avec une clé jetable, désignée par
`MANGATRACK_SIGNING` ; jamais avec la clé de publication.

## Clé de signature

Hors du dépôt, dans `~/.mangatrack/` : `mangatrack-release.jks` et `signing.properties` (`storeFile`, `alias`, `password`).
**À sauvegarder** : sans elle, aucune mise à jour n'est possible sur les téléphones déjà équipés, il faut désinstaller (donc perdre
la collection d'un téléphone sans serveur) puis réinstaller. Autre emplacement : variable `MANGATRACK_SIGNING` (chemin du fichier
`.properties`).
