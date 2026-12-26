package fr.mangatrack.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.util.Log
import android.view.View
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.FileProvider
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/** L'interface de MangaTrack, servie par le moteur du téléphone (Engine) dans une WebView limitée à lui. */
class MainActivity : Activity() {
    private var engine: Engine? = null
    private lateinit var web: WebView
    private val bridge = Bridge(this)
    private val executor = Executors.newFixedThreadPool(3)
    private var filePicker: ValueCallback<Array<Uri>>? = null
    private var cameraRequest: PermissionRequest? = null

    /** Adresse et code reçus par un lien `mangatrack://synchro`, remis une seule fois à la page. */
    private var link: Uri? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContentView(R.layout.activity_main)
        padForSystemBars(findViewById(R.id.root))
        setBarsDark(this, isNight(this))
        web = findViewById(R.id.web)
        findViewById<Button>(R.id.retry).setOnClickListener { start(null) }
        if (state == null) link = intent.data
        start(state)
    }

    /** Démarre le moteur (écran d'attente la première fois), puis ouvre l'interface. */
    private fun start(state: Bundle?) {
        findViewById<View>(R.id.error).visibility = View.GONE
        findViewById<View>(R.id.progress).visibility = View.VISIBLE
        background {
            try {
                val started = Engine.start(this)
                runOnUiThread { if (!isDestroyed) open(started, state) }
            } catch (error: Exception) {
                Log.e("MangaTrack", "Démarrage du moteur impossible", error)
                runOnUiThread { showError(error.message?.lineSequence()?.first().orEmpty()) }
            }
        }
    }

    private fun open(started: Engine, state: Bundle?) {
        if (engine == null) {
            engine = started
            configure(started.origin)
        }
        CookieManager.getInstance().setCookie(started.origin, "${started.cookie}; Path=/; HttpOnly; SameSite=Strict")
        findViewById<View>(R.id.progress).visibility = View.GONE
        if (state == null || web.restoreState(state) == null) load()
    }

    private fun load() = engine?.let { web.loadUrl(it.origin + if (link != null) "/?lien=${System.nanoTime()}$SYNC_PAGE" else "/") }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        link = intent.data ?: return
        load() // adresse chaque fois différente : la page est relue, et avec elle le nouveau code
    }

    /** À défaut de lien, l'adresse saisie dans la 0.10.0, qui ne faisait qu'afficher ce serveur. */
    fun takeLink(): Uri? = link?.takeIf { it.isHierarchical }.also { link = null }
        ?: getSharedPreferences("server", MODE_PRIVATE).getString("origin", null)
            ?.let { Uri.Builder().scheme("mangatrack").authority("synchro").appendQueryParameter("url", it).build() }

    private fun showError(detail: String) {
        findViewById<TextView>(R.id.error_detail).text = detail
        findViewById<View>(R.id.progress).visibility = View.GONE
        findViewById<View>(R.id.error).visibility = View.VISIBLE
    }

    @SuppressLint("SetJavaScriptEnabled") // le script vient du seul moteur embarqué, avec sa politique CSP
    private fun configure(origin: String) {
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
        bridge.attach(web, origin)
    }

    private fun owns(uri: Uri) = engine != null && "${uri.scheme}://${uri.authority}" == engine?.origin

    fun background(work: () -> Unit) {
        if (!executor.isShutdown) executor.execute(work)
    }

    fun setDark(dark: Boolean) {
        findViewById<View>(R.id.root).setBackgroundColor(getColor(if (dark) R.color.page_dark else R.color.page_light))
        setBarsDark(this, dark)
    }

    private inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (owns(request.url)) return false
            // Boutiques, fiches… : dans le navigateur, jamais dans l'application. Aucun autre type de lien.
            if (request.url.scheme in setOf("https", "http", "mailto")) openOutside(Intent(Intent.ACTION_VIEW, request.url))
            return true
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (!request.isForMainFrame) return
            showError("Le moteur de l'application ne répond pas.")
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            recreate() // moteur arrêté par Android (mémoire) : repartir plutôt que planter
            return true
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            if (!owns(request.origin) || PermissionRequest.RESOURCE_VIDEO_CAPTURE !in request.resources) return request.deny()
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

    /** APK déjà téléchargé et contrôlé par le moteur ; Android vérifie la signature et demande confirmation. */
    fun installUpdate() {
        val file = File(filesDir, "mangatrack/maj/MangaTrack.apk")
        if (!file.isFile) throw IOException("Mise à jour à télécharger d'abord.")
        val uri = FileProvider.getUriForFile(this, "fr.mangatrack.app.files", file)
        runOnUiThread {
            openOutside(Intent(Intent.ACTION_VIEW).setDataAndType(uri, APK).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        }
    }

    private fun download(uri: Uri, disposition: String?, mime: String?) {
        if (!owns(uri)) return
        background {
            try {
                val connection = URL(uri.toString()).openConnection() as HttpURLConnection
                connection.setRequestProperty("Cookie", engine?.cookie)
                if (connection.responseCode != 200) throw IOException("Téléchargement impossible.")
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

    /** Arrivée et départ : occasion d'échanger avec le serveur, si une synchronisation est configurée. */
    override fun onStart() {
        super.onStart()
        exchange()
    }

    override fun onStop() {
        super.onStop()
        exchange()
    }

    private fun exchange() {
        if (engine != null) background { Engine.phone().callAttr("exchange") }
    }

    override fun onDestroy() {
        executor.shutdown()
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }

    private companion object {
        const val FILE = 1
        const val CAMERA = 2
        const val SYNC_PAGE = "#/parametres/synchro"
        const val APK = "application/vnd.android.package-archive"
    }
}
