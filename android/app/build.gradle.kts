import java.util.Properties

plugins { id("com.android.application") }

// Clé de signature hors du dépôt (voir android/README.md). Sans elle, seul le build debug est possible.
val signingFile = file(System.getenv("MANGATRACK_SIGNING") ?: "${System.getProperty("user.home")}/.mangatrack/signing.properties")
val signing = Properties().apply { if (signingFile.isFile) signingFile.inputStream().use(::load) }

android {
    namespace = "fr.mangatrack.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "fr.mangatrack.app"
        minSdk = 29
        targetSdk = 36
        // À augmenter ensemble à chaque APK publié : Android refuse un code égal ou inférieur.
        versionCode = 1000
        versionName = "0.10.0"
    }
    signingConfigs {
        if (signingFile.isFile) create("release") {
            storeFile = signingFile.parentFile.resolve(signing.getProperty("storeFile"))
            storePassword = signing.getProperty("password")
            keyAlias = signing.getProperty("alias")
            keyPassword = signing.getProperty("password")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.findByName("release")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { buildConfig = true }
}

dependencies {
    implementation("androidx.core:core:1.16.0")        // marges système, FileProvider
    implementation("androidx.webkit:webkit:1.15.0")    // pont limité à une seule adresse
    implementation("com.google.zxing:core:3.5.3")      // lecture des codes-barres, sans service Google
}
