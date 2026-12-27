package fr.mangatrack.app

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageInstaller.SessionParams
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.annotation.Keep
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/** Contrôle et installation d'une nouvelle version, téléchargée par app/releases.py. Docs : docs/MISES-A-JOUR.md. */
@Keep // `identify` est appelée par son nom depuis Python
object Updates {
    /** Demande d'Android à présenter dès que l'application est visible : interdite en arrière-plan. */
    @Volatile private var confirm: Intent? = null

    private fun prefs(context: Context) = context.getSharedPreferences("maj", Context.MODE_PRIVATE)

    /** Fiche d'un APK lue et vérifiée par Android. `trusted` : même éditeur que l'application installée. */
    @JvmStatic
    fun identify(path: String): String {
        val context = (Python.getPlatform() as AndroidPlatform).application
        val manager = context.packageManager
        val flags = PackageManager.GET_SIGNING_CERTIFICATES or PackageManager.GET_META_DATA
        val found = manager.getPackageArchiveInfo(path, flags) ?: throw IOException("Fichier refusé : ce n'est pas une application lisible.")
        return JSONObject().put("package", found.packageName).put("code", found.longVersionCode).put("version", found.versionName)
            .put("schema", found.applicationInfo?.metaData?.getInt("fr.mangatrack.schema", 0)?.takeIf { it > 0 } ?: JSONObject.NULL)
            .put("trusted", signers(found).let { it.isNotEmpty() && it == signers(manager.getPackageInfo(context.packageName, flags)) }).toString()
    }

    private fun signers(info: PackageInfo): Set<String> = info.signingInfo?.apkContentsSigners.orEmpty()
        .map { MessageDigest.getInstance("SHA-256").digest(it.toByteArray()).joinToString("") { b -> "%02x".format(b) } }.toSet()

    fun state(context: Context): JSONObject {
        val prefs = prefs(context)
        val installed = prefs.getInt("target", 0) == BuildConfig.VERSION_CODE
        if (installed) prefs.edit().remove("target").remove("result").apply() // annoncé une fois
        return JSONObject().put("code", BuildConfig.VERSION_CODE).put("allowed", context.packageManager.canRequestPackageInstalls())
            .put("silent", Build.VERSION.SDK_INT >= Build.VERSION_CODES.S)
            .put("metered", context.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered)
            .put("installed", installed)
            .put("result", prefs.getString("result", null) ?: JSONObject.NULL)
    }

    /** Réglage Android « Installer des applis inconnues » de cette seule application. */
    fun permissionScreen(context: Context) = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))

    /** Remet le fichier à Android, qui vérifie encore la signature et demande confirmation, sauf s'il accepte de s'en passer. */
    fun install(context: Context) {
        val ready = Engine.phone(context).callAttr("apk").toString()
        if (ready == "null") throw IOException("Mise à jour à télécharger d'abord.")
        val apk = JSONObject(ready)
        val installer = context.packageManager.packageInstaller
        installer.mySessions.forEach { runCatching { installer.abandonSession(it.sessionId) } } // essais précédents, coupés ou sans réponse
        val params = SessionParams(SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            setSize(apk.getLong("size"))
            setInstallReason(PackageManager.INSTALL_REASON_USER)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                setRequireUserAction(if (apk.getBoolean("silent")) SessionParams.USER_ACTION_NOT_REQUIRED else SessionParams.USER_ACTION_REQUIRED)
            }
        }
        val id = installer.createSession(params)
        try {
            installer.openSession(id).use { session ->
                session.openWrite("base.apk", 0, apk.getLong("size")).use { out ->
                    File(apk.getString("path")).inputStream().use { it.copyTo(out, 1 shl 16) }
                    session.fsync(out)
                }
                prefs(context).edit().putInt("target", apk.getInt("code")).putString("result", "Installation en cours…").commit()
                // Modifiable : Android y ajoute le résultat. Explicite et non exportée : personne d'autre ne la reçoit.
                val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
                session.commit(PendingIntent.getBroadcast(context, id, Intent(context, InstallResult::class.java), PendingIntent.FLAG_UPDATE_CURRENT or mutable).intentSender)
            }
        } catch (error: Exception) {
            runCatching { installer.abandonSession(id) }
            prefs(context).edit().putString("result", "Installation impossible : ${readable(error)}").apply()
            throw error
        }
    }

    fun onResult(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            @Suppress("DEPRECATION") // la version typée de getParcelableExtra est défectueuse sur Android 13
            confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT)
            prefs(context).edit().putString("result", "Android attend votre confirmation.").apply()
            MainActivity.visible?.let(::present)
            return
        }
        prefs(context).edit().putString("result", when (status) {
            PackageInstaller.STATUS_SUCCESS -> null
            PackageInstaller.STATUS_FAILURE_ABORTED -> "Installation annulée. Le fichier vérifié est gardé : vous pouvez recommencer."
            PackageInstaller.STATUS_FAILURE_BLOCKED -> "Installation bloquée par ce téléphone (protection ou règle de l'appareil)."
            PackageInstaller.STATUS_FAILURE_CONFLICT -> "Installation refusée : une autre version, signée différemment, est déjà là."
            PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> "Cette version ne convient pas à ce téléphone."
            PackageInstaller.STATUS_FAILURE_INVALID -> "Android a refusé le fichier : retéléchargez la mise à jour."
            PackageInstaller.STATUS_FAILURE_STORAGE -> "Plus assez de place pour installer la mise à jour."
            else -> "Installation refusée par Android."
        }).apply()
    }

    /** Une seule présentation par demande : un refus ne doit pas la faire revenir en boucle. */
    fun present(activity: MainActivity) {
        val intent = confirm ?: return
        confirm = null
        activity.startActivity(intent)
    }
}

class InstallResult : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Updates.onResult(context, intent)
}
