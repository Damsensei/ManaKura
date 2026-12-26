package fr.mangatrack.app

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.util.Base64
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.net.URL
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.util.concurrent.ConcurrentHashMap
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/** Serveur MangaTrack choisi : son adresse (`https://hôte[:port]`) et, si besoin, sa propre autorité de certification. */
class Server(val origin: String, val ca: X509Certificate? = null) {
    // Avec une autorité confirmée par l'utilisateur, elle seule est acceptée ; le nom d'hôte reste vérifié.
    private val sockets = ca?.let { authority ->
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null); setCertificateEntry("mangatrack", authority) }
        val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
        SSLContext.getInstance("TLS").apply { init(null, trust.trustManagers, null) }.socketFactory
    }
    private val knownLeaves = ConcurrentHashMap.newKeySet<String>()

    fun open(path: String): HttpsURLConnection = (URL(origin + path).openConnection() as HttpsURLConnection).apply {
        sockets?.let { sslSocketFactory = it }
        connectTimeout = 5_000
        readTimeout = 20_000
        instanceFollowRedirects = false
    }

    /** Présentation publique du serveur ; IOException si ce n'est pas un MangaTrack assez récent. */
    fun info(): JSONObject {
        val connection = open("/api/mobile")
        if (connection.responseCode != 200) throw NotMangaTrack()
        val body = connection.inputStream.use { it.readBytes().decodeToString() }
        return runCatching { JSONObject(body) }.getOrNull()?.takeIf { it.optString("app") == "MangaTrack" } ?: throw NotMangaTrack()
    }

    fun owns(uri: Uri) = originOf(uri) == origin

    /**
     * Certificat refusé par la WebView, qui ignore l'autorité confirmée : on refait la connexion avec
     * elle, et on n'accepte que si le serveur y présente exactement ce certificat.
     */
    fun vouches(leaf: X509Certificate): Boolean {
        if (ca == null) return false
        val print = fingerprint(leaf)
        if (print in knownLeaves) return true
        return try {
            val connection = open("/health")
            connection.responseCode
            val served = fingerprint(connection.serverCertificates[0] as X509Certificate)
            connection.disconnect()
            knownLeaves += served
            served == print
        } catch (_: IOException) {
            false
        }
    }

    fun save(context: Context) = prefs(context).edit()
        .putString("origin", origin).putString("ca", ca?.let { Base64.encodeToString(it.encoded, Base64.NO_WRAP) }).apply()

    class NotMangaTrack : IOException()

    companion object {
        private fun prefs(context: Context) = context.getSharedPreferences("server", Context.MODE_PRIVATE)

        fun load(context: Context): Server? {
            val origin = prefs(context).getString("origin", null) ?: return null
            return Server(origin, prefs(context).getString("ca", null)?.let { certificate(Base64.decode(it, Base64.NO_WRAP)) })
        }

        /** « 192.168.1.10:10020/… » → « https://192.168.1.10:10020 » ; null si inutilisable (dont http://). */
        fun normalize(text: String): String? {
            val typed = text.trim()
            val uri = Uri.parse(if ("://" in typed) typed else "https://$typed")
            return if (uri.userInfo == null) originOf(uri)?.takeIf { it.startsWith("https://") } else null
        }

        fun originOf(uri: Uri): String? {
            val scheme = uri.scheme?.lowercase() ?: return null
            val host = uri.host?.lowercase()?.takeIf { Regex("[a-z0-9.-]+|\\[[0-9a-f:]+]").matches(it) } ?: return null
            val port = if (uri.port == -1 || (scheme == "https" && uri.port == 443)) "" else ":${uri.port}"
            return "$scheme://$host$port"
        }

        fun certificate(bytes: ByteArray) =
            CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(bytes)) as X509Certificate

        fun fingerprint(certificate: X509Certificate): String =
            MessageDigest.getInstance("SHA-256").digest(certificate.encoded).joinToString(":") { "%02X".format(it) }

        /**
         * Lit l'autorité publiée par le Caddy de MangaTrack. Rien n'est encore vérifiable à ce stade :
         * cette connexion ne transporte aucune donnée, et son résultat n'est utilisé qu'après
         * confirmation de l'empreinte par l'utilisateur.
         */
        @SuppressLint("CustomX509TrustManager", "TrustAllX509TrustManager", "BadHostnameVerifier")
        fun fetchAuthority(origin: String): X509Certificate? {
            val blind = object : X509TrustManager {
                override fun checkClientTrusted(chain: Array<X509Certificate>, type: String) = Unit
                override fun checkServerTrusted(chain: Array<X509Certificate>, type: String) = Unit
                override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
            }
            val connection = Server(origin).open("/ca.crt")
            connection.sslSocketFactory = SSLContext.getInstance("TLS").apply { init(null, arrayOf(blind), null) }.socketFactory
            connection.setHostnameVerifier { _, _ -> true }
            if (connection.responseCode != 200) return null
            return runCatching { certificate(connection.inputStream.use { it.readBytes() }) }.getOrNull()
        }
    }
}
