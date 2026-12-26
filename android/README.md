# Application Android

Coque Kotlin sans framework : l'interface reste celle du serveur (`app/static/v4`), affichée dans une WebView limitée à son
adresse. Une évolution d'écran ne demande donc pas de nouvel APK. Guide utilisateur : [docs/MOBILE.md](../docs/MOBILE.md).

| Fichier | Rôle |
| --- | --- |
| `ConnectActivity.kt` | saisie de l'adresse, confirmation de l'autorité privée |
| `Server.kt` | adresse, confiance TLS (autorité publiée par Caddy sur `/ca.crt`) |
| `Shell.kt` | copie hors ligne de l'interface (liste fournie par `GET /api/mobile`) |
| `Bridge.kt` | pont avec `app/static/v4/core/android.js` : scan (ZXing), enregistrement de fichiers, mise à jour |
| `MainActivity.kt` | WebView, caméra, choix de fichier, liens externes, erreurs |

## Publier une version

1. Augmenter `versionCode` et `versionName` dans `app/build.gradle.kts` (seulement si `android/` a changé).
2. `pwsh android/publier.ps1` : compile, signe et dépose `app/apk/MangaTrack.apk` avec sa fiche.
3. Augmenter `APP_VERSION` (`app/config.py`), commit, push sur `main`. L'image Docker embarque l'APK ; si les tests passent,
   GitHub crée la version `v<APP_VERSION>` avec le même fichier.

Outils : JDK 17 et SDK Android 36 (`JAVA_HOME`, `ANDROID_HOME`).

## Clé de signature

Hors du dépôt, dans `~/.mangatrack/` : `mangatrack-release.jks` et `signing.properties` (`storeFile`, `alias`, `password`).
**À sauvegarder** : sans elle, aucune mise à jour n'est possible sur les téléphones déjà équipés, il faut désinstaller puis
réinstaller. Autre emplacement : variable `MANGATRACK_SIGNING` (chemin du fichier `.properties`).

Essai sans clé : `./gradlew assembleDebug`.
