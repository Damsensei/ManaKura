import java.util.Properties

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// Clé de signature hors du dépôt (voir android/README.md). Sans elle, seul le build debug est possible.
val signingFile = file(System.getenv("MANGATRACK_SIGNING") ?: "${System.getProperty("user.home")}/.mangatrack/signing.properties")
val signing = Properties().apply { if (signingFile.isFile) signingFile.inputStream().use(::load) }

// Version des données de ../app, inscrite dans l'APK : un serveur ou un téléphone la compare avant d'installer.
val schema = rootDir.resolve("../app/migrations.py").readText().substringAfter("\nMIGRATIONS = [").substringBefore("LATEST")
    .let { list -> Regex("""\((\d+), _v""").findAll(list).maxOf { it.groupValues[1].toInt() } }

android {
    namespace = "fr.mangatrack.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "fr.mangatrack.app"
        minSdk = 29
        targetSdk = 36
        // À augmenter ensemble à chaque APK publié : Android refuse un code égal ou inférieur.
        versionCode = 1300
        versionName = "0.13.0"
        // Téléphones actuels. -Pabi=x86_64 pour un émulateur de PC (développement seulement).
        manifestPlaceholders["schema"] = schema
        ndk { abiFilters += (findProperty("abi") as String? ?: "arm64-v8a").split(",") }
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

// Le moteur est le code Python du serveur (../app), sans l'APK qu'il distribue lui-même.
val engine = tasks.register<Sync>("engine") {
    from(rootDir.resolve("../app")) {
        into("app")
        exclude("apk/**", "**/__pycache__/**")
    }
    into(layout.buildDirectory.dir("engine"))
}
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach { dependsOn(engine) }

chaquopy {
    defaultConfig {
        version = "3.13"
        // Python 3.13 de la machine de compilation : MANGATRACK_PYTHON, sinon « py -3.13 » ou « python3.13 ».
        System.getenv("MANGATRACK_PYTHON")?.let { buildPython(it) }
        pip {
            install("-r", rootDir.resolve("requirements.txt").path)
        }
    }
    sourceSets.getByName("main") { srcDir(layout.buildDirectory.dir("engine").get().asFile) }
}

dependencies {
    implementation("androidx.core:core:1.16.0")        // marges système
    implementation("androidx.webkit:webkit:1.15.0")    // pont limité à une seule adresse
    implementation("com.google.zxing:core:3.5.3")      // lecture des codes-barres, sans service Google
}
