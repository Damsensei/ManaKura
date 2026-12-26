# Application Android

Le serveur MangaTrack tourne dans l'application : Python 3.13 ([Chaquopy](https://chaquo.com/chaquopy/)) exécute `../app` sur
`127.0.0.1`, et une WebView affiche la même interface. Guide utilisateur : [docs/MOBILE.md](../docs/MOBILE.md).

| Fichier | Rôle |
| --- | --- |
| `Engine.kt` | démarre `app/phone.py`, une fois par processus |
| `MainActivity.kt` | WebView, caméra, choix de fichier, liens externes, lien d'association `mangatrack://synchro` |
| `Bridge.kt` | pont avec `app/static/v4/core/android.js` : scan (ZXing), enregistrement de fichiers, mise à jour |
| `requirements.txt` | dépendances Python embarquées, versions exactes |
| `../app/link.py`, `../app/records.py` | synchronisation, côté téléphone et contenu échangé |

Pydantic 2 contient du code compilé indisponible pour Android : l'application embarque Pydantic 1. Le code partagé passe donc par
`app/schemas.py`, jamais par `pydantic` directement ; la CI lance la suite de tests avec les deux.

Sécurité : une autre application du téléphone peut atteindre `127.0.0.1`, mais sans le cookie remis à la WebView elle reçoit un 403.

## Publier une version

L'APK contient le code de `app/` : **toute nouvelle version de MangaTrack demande un nouvel APK**.

1. Même numéro dans `APP_VERSION` (`app/config.py`) et `versionName` (`app/build.gradle.kts`) ; augmenter `versionCode`.
2. `pwsh android/publier.ps1` : compile, signe et dépose `app/apk/MangaTrack.apk` avec sa fiche.
3. Commit, push sur `main`. L'image Docker embarque l'APK ; si les tests passent, GitHub crée la version `v<APP_VERSION>` avec le
   même fichier.

Outils : JDK 17, SDK Android 36 et Python 3.13 (`JAVA_HOME`, `ANDROID_HOME`, `MANGATRACK_PYTHON` ; le script trouve seul un Python
installé par `uv`).

## Essayer

`./gradlew assembleDebug` ne demande pas de clé. Pour un émulateur de PC, ajouter `-Pabi=x86_64`.

## Clé de signature

Hors du dépôt, dans `~/.mangatrack/` : `mangatrack-release.jks` et `signing.properties` (`storeFile`, `alias`, `password`).
**À sauvegarder** : sans elle, aucune mise à jour n'est possible sur les téléphones déjà équipés, il faut désinstaller (donc perdre
la collection d'un téléphone sans serveur) puis réinstaller. Autre emplacement : variable `MANGATRACK_SIGNING` (chemin du fichier
`.properties`).
