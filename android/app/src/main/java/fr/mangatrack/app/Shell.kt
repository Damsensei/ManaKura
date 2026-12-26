package fr.mangatrack.app

import android.content.Context
import android.util.Log
import android.webkit.CookieManager
import android.webkit.WebResourceResponse
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/**
 * Copie hors ligne de l'interface (page et modules, jamais de données : elles sont dans l'IndexedDB
 * de la page). Remplace le service worker, qu'Android n'enregistre pas avec un certificat privé.
 * Une version = un dossier, utilisé seulement s'il est complet.
 */
class Shell(context: Context, private val server: Server) {
    private val root = File(context.filesDir, "shell")
    @Volatile private var active: File? = null

    /** « / » : le réseau d'abord ; sans réseau, la dernière copie complète. null = laisser faire la WebView. */
    fun page(onSession: (version: String) -> Unit, onOffline: (IOException) -> Unit): WebResourceResponse? {
        try {
            val fetched = fetch("/") ?: return null.also { active = null } // redirection vers la connexion
            val version = VERSION.find(fetched.body.decodeToString())?.groupValues?.get(1)
            active = version?.let(::directory)?.takeIf(::complete)
            if (version != null) onSession(version)
            return fetched.response()
        } catch (error: IOException) {
            Log.i("MangaTrack", "Hors ligne : $error")
            onOffline(error)
            active = root.listFiles()?.filter(::complete)?.maxByOrNull(File::lastModified)
            return active?.let { read(it, "/") }
        }
    }

    fun asset(path: String): WebResourceResponse? = active?.let { read(it, path) }

    /** Télécharge la version affichée si elle manque, puis supprime les anciennes. */
    fun sync(info: JSONObject, shown: String) {
        val shell = info.optJSONObject("shell") ?: return
        val version = shell.getString("version")
        val target = directory(version)
        if (version != shown || complete(target)) return
        target.mkdirs()
        val urls = shell.getJSONArray("urls")
        for (i in 0 until urls.length()) {
            val fetched = fetch(urls.getString(i)) ?: return
            File(target, name(urls.getString(i))).writeBytes(fetched.body)
            File(target, name(urls.getString(i)) + ".json").writeText(JSONObject(fetched.headers as Map<*, *>).toString())
        }
        File(target, DONE).createNewFile()
        root.listFiles()?.filter { it != target }?.forEach(File::deleteRecursively)
    }

    fun clear() = root.deleteRecursively()

    private class Fetched(val body: ByteArray, val headers: Map<String, String>) {
        fun response() = response(body, headers)
    }

    private fun fetch(path: String): Fetched? {
        val connection = server.open(path)
        CookieManager.getInstance().getCookie(server.origin + path)?.let { connection.setRequestProperty("Cookie", it) }
        if (connection.responseCode != 200) return null
        val headers = KEPT.mapNotNull { key -> connection.getHeaderField(key)?.let { key to it } }.toMap()
        return Fetched(connection.inputStream.use { it.readBytes() }, headers)
    }

    private fun read(directory: File, path: String): WebResourceResponse? {
        val file = File(directory, name(path))
        if (!file.isFile) return null
        val headers = JSONObject(File(directory, name(path) + ".json").readText())
        return response(file.readBytes(), headers.keys().asSequence().associateWith(headers::getString))
    }

    private fun directory(version: String) = File(root, version)
    private fun complete(directory: File) = File(directory, DONE).isFile
    private fun name(path: String) = MessageDigest.getInstance("SHA-256").digest(path.encodeToByteArray()).joinToString("") { "%02x".format(it) }

    private companion object {
        const val DONE = "complet"
        val VERSION = Regex("""name="app-version" content="[^"]*· ([0-9a-f]{10})"""")
        val KEPT = listOf("Content-Type", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy", "X-Frame-Options")

        fun response(body: ByteArray, headers: Map<String, String>) = WebResourceResponse(
            headers["Content-Type"]?.substringBefore(';') ?: "application/octet-stream", "utf-8", 200, "OK", headers, body.inputStream())
    }
}
