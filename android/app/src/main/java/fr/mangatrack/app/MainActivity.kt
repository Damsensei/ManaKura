package fr.mangatrack.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.net.http.SslError
import android.os.Bundle
import android.util.Log
import android.view.View
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.FileProvider
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.Executors
import javax.net.ssl.SSLException

/** L'interface du serveur, dans une WebView limitée à son adresse. */
class MainActivity : Activity() {
    private lateinit var server: Server
    private lateinit var shell: Shell
    private lateinit var web: WebView
    private val bridge = Bridge(this)
    private val executor = Executors.newFixedThreadPool(3)
    private var filePicker: ValueCallback<Array<Uri>>? = null
    private var cameraRequest: PermissionRequest? = null
    private var updateOffered = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        server = Server.load(this) ?: return changeServer().also { finish() }
        shell = Shell(this, server)
        setContentView(R.layout.activity_main)
        padForSystemBars(findViewById(R.id.root))
        setBarsDark(this, isNight(this))
        web = findViewById(R.id.web)
        configure()
        findViewById<Button>(R.id.retry).setOnClickListener { load() }
        findViewById<Button>(R.id.change).setOnClickListener { changeServer() }
        if (state == null || web.restoreState(state) == null) load()
    }

    @SuppressLint("SetJavaScriptEnabled") // le script vient du seul serveur choisi, avec sa politique CSP
    private fun configure() {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        web.setBackgroundColor(getColor(R.color.page))
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mediaPlaybackRequiresUserGesture = false // aperçu de la caméra
        }
        web.webViewClient = Client()
        web.webChromeClient = Chrome()
        web.setDownloadListener { url, _, disposition, mime, _ -> download(Uri.parse(url), disposition, mime) }
        bridge.attach(web, server.origin)
    }

    private fun load() {
        findViewById<View>(R.id.error).visibility = View.GONE
        web.loadUrl(server.origin + "/")
    }

    fun background(work: () -> Unit) {
        if (!executor.isShutdown) executor.execute(work)
    }

    fun changeServer() = startActivity(Intent(this, ConnectActivity::class.java))

    fun setDark(dark: Boolean) {
        findViewById<View>(R.id.root).setBackgroundColor(getColor(if (dark) R.color.page_dark else R.color.page_light))
        setBarsDark(this, dark)
    }

    private inner class Client : WebViewClient() {
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
            val path = request.url.path ?: return null
            if (request.method != "GET" || !server.owns(request.url)) return null
            return when {
                path == "/" && request.isForMainFrame -> shell.page(::onSession, ::onOffline)
                path.startsWith("/assets/") -> shell.asset(path)
                else -> null
            }
        }

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (server.owns(request.url)) return false
            // Boutiques, fiches… : dans le navigateur, jamais dans l'application. Aucun autre type de lien.
            if (request.url.scheme in setOf("https", "http", "mailto")) openOutside(Intent(Intent.ACTION_VIEW, request.url))
            return true
        }

        override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
            val leaf = error.certificate.x509Certificate
            val ours = Server.originOf(Uri.parse(error.url)) == server.origin
            if (!ours || leaf == null || error.primaryError != SslError.SSL_UNTRUSTED) return handler.cancel()
            background {
                val trusted = server.vouches(leaf)
                runOnUiThread { if (trusted) handler.proceed() else handler.cancel() }
            }
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (!request.isForMainFrame) return
            findViewById<TextView>(R.id.error_detail).text =
                "${server.origin} ne répond pas. Vérifiez que le téléphone est sur le même réseau (Wi-Fi ou VPN)."
            findViewById<View>(R.id.error).visibility = View.VISIBLE
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            recreate() // moteur arrêté par Android (mémoire) : repartir plutôt que planter
            return true
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            if (!server.owns(request.origin) || PermissionRequest.RESOURCE_VIDEO_CAPTURE !in request.resources) return request.deny()
            if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) return grantCamera(request)
            cameraRequest = request
            requestPermissions(arrayOf(Manifest.permission.CAMERA), CAMERA)
        }

        override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
            filePicker?.onReceiveValue(null)
            filePicker = callback
            val types = params.acceptTypes.filter { it.isNotBlank() }
            val intent = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            // « .csv » n'est pas un type MIME : dans ce cas tout proposer, la page vérifie le fichier.
            if (types.isNotEmpty() && types.all { "/" in it }) intent.putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
            @Suppress("DEPRECATION")
            try {
                startActivityForResult(intent, FILE)
            } catch (_: ActivityNotFoundException) {
                filePicker = null
                return false
            }
            return true
        }
    }

    private fun grantCamera(request: PermissionRequest) = request.grant(arrayOf(PermissionRequest.RESOURCE_VIDEO_CAPTURE))

    override fun onRequestPermissionsResult(code: Int, permissions: Array<String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        val request = cameraRequest ?: return
        cameraRequest = null
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) grantCamera(request) else request.deny()
    }

    @Deprecated("Activity sans AppCompat")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (code != FILE) return
        filePicker?.onReceiveValue(data?.data?.takeIf { result == RESULT_OK }?.let { arrayOf(it) })
        filePicker = null
    }

    /** Page de l'application affichée avec une session valide : copie hors ligne et version de l'APK. */
    private fun onSession(version: String) = background {
        CookieManager.getInstance().flush() // sinon session perdue si Android tue l'application juste après la connexion
        try {
            val info = server.info()
            val apk = info.optJSONObject("apk")
            if (apk != null && apk.getInt("code") > BuildConfig.VERSION_CODE && !updateOffered) {
                updateOffered = true
                runOnUiThread { if (!isFinishing) offerUpdate(apk.getString("version")) }
            }
            shell.sync(info, version)
        } catch (error: Exception) {
            Log.w("MangaTrack", "Copie hors ligne incomplète", error) // reprise au prochain chargement
        }
    }

    /** Serveur joint mais certificat refusé : ne pas le présenter comme une simple absence de réseau. */
    private fun onOffline(error: IOException) {
        if (error is SSLException) runOnUiThread {
            if (!isFinishing) AlertDialog.Builder(this)
                .setTitle("Identité du serveur changée")
                .setMessage("Le certificat reçu n'est pas celui que vous avez accepté. Rien n'a été envoyé.\n\n" +
                    "Si vous avez réinstallé MangaTrack, reconnectez-vous depuis votre réseau. Sinon, restez hors ligne et vérifiez votre connexion.")
                .setPositiveButton("Se reconnecter") { _, _ -> changeServer() }
                .setNegativeButton("Rester hors ligne", null)
                .show()
        }
    }

    private fun offerUpdate(version: String) {
        AlertDialog.Builder(this)
            .setTitle("Mise à jour de l'application")
            .setMessage("La version $version est disponible sur votre serveur.")
            .setPositiveButton("Installer") { _, _ ->
                background {
                    try { installUpdate() } catch (error: Exception) { toast(error.message ?: "Mise à jour impossible.") }
                }
            }
            .setNegativeButton("Plus tard", null)
            .show()
    }

    /** Android vérifie lui-même que l'APK porte la même signature et demande confirmation. */
    fun installUpdate() {
        val apk = server.info().optJSONObject("apk") ?: throw IOException("Aucune application sur ce serveur.")
        val file = File(cacheDir, "update/MangaTrack.apk").apply { parentFile?.mkdirs() }
        val connection = server.open(apk.getString("url"))
        if (connection.responseCode != 200) throw IOException("Téléchargement refusé par le serveur.")
        connection.inputStream.use { input -> file.outputStream().use(input::copyTo) }
        val digest = MessageDigest.getInstance("SHA-256").digest(file.readBytes()).joinToString("") { "%02x".format(it) }
        if (digest != apk.getString("sha256")) throw IOException("Fichier incomplet : réessayez.")
        val uri = FileProvider.getUriForFile(this, "fr.mangatrack.app.files", file)
        runOnUiThread {
            openOutside(Intent(Intent.ACTION_VIEW).setDataAndType(uri, APK).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        }
    }

    private fun download(uri: Uri, disposition: String?, mime: String?) {
        if (!server.owns(uri)) return
        background {
            try {
                val connection = server.open(uri.encodedPath + (uri.encodedQuery?.let { "?$it" } ?: ""))
                CookieManager.getInstance().getCookie(uri.toString())?.let { connection.setRequestProperty("Cookie", it) }
                if (connection.responseCode != 200) throw IOException("Téléchargement refusé par le serveur.")
                bridge.save(URLUtil.guessFileName(uri.toString(), disposition, mime), mime.orEmpty(), connection.inputStream.use { it.readBytes() })
            } catch (error: IOException) {
                toast(error.message ?: "Téléchargement impossible.")
            }
        }
    }

    private fun openOutside(intent: Intent) {
        try { startActivity(intent) } catch (_: ActivityNotFoundException) { toast("Aucune application pour ouvrir ce lien.") }
    }

    private fun toast(text: String) = runOnUiThread { Toast.makeText(this, text, Toast.LENGTH_LONG).show() }

    @Deprecated("Retour prédictif désactivé dans le manifeste")
    @SuppressLint("GestureBackNavigation")
    override fun onBackPressed() {
        if (findViewById<View>(R.id.error).visibility != View.VISIBLE && web.canGoBack()) web.goBack()
        else @Suppress("DEPRECATION") super.onBackPressed()
    }

    override fun onSaveInstanceState(state: Bundle) {
        super.onSaveInstanceState(state)
        if (::web.isInitialized) web.saveState(state)
    }

    override fun onPause() {
        super.onPause()
        CookieManager.getInstance().flush()
    }

    override fun onDestroy() {
        executor.shutdown()
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }

    private companion object {
        const val FILE = 1
        const val CAMERA = 2
        const val APK = "application/vnd.android.package-archive"
    }
}
