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
import android.provider.DocumentsContract
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

/** L'interface de MangaTrack, servie par le moteur du téléphone (Engine) dans une WebView limitée à lui. */
class MainActivity : Activity() {
    private var engine: Engine? = null
    private lateinit var web: WebView
    private val bridge = Bridge(this)
    private val executor = Executors.newFixedThreadPool(3)
    private var filePicker: ValueCallback<Array<Uri>>? = null
    private var cameraRequest: PermissionRequest? = null
    private var folderChosen: ((Boolean) -> Unit)? = null
    private var documentCreated: ((Uri?) -> Unit)? = null

    /** Adresse et code reçus par un lien `mangatrack://synchro`, remis une seule fois à la page. */
    private var link: Uri? = null

    /** Ouverture par la notification de mise à jour. */
    private var toUpdates = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContentView(R.layout.activity_main)
        padForSystemBars(findViewById(R.id.root))
        setBarsDark(this, isNight(this))
        web = findViewById(R.id.web)
        findViewById<Button>(R.id.retry).setOnClickListener { start(null) }
        if (state == null) {
            link = intent.data
            // Rouverte depuis les applications récentes, elle reçoit de nouveau l'ancienne intention.
            toUpdates = intent.action == Updates.OPEN && intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0
        }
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
                Vault.schedule(this) // Android oublie les tâches d'une application arrêtée de force
                Jobs.update(this)
            } catch (error: Exception) {
                Log.e("MangaTrack", "Démarrage du moteur impossible", error)
                runOnUiThread { showError(readable(error)) }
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
        // Le port change s'il a été pris : l'ancienne adresse, et le cookie avec elle, iraient à l'application qui le tient.
        if (state?.getString(ORIGIN) != started.origin || web.restoreState(state) == null) load()
    }

    private fun load() = engine?.let {
        val page = if (link != null) SYNC_PAGE else if (toUpdates) UPDATE_PAGE else null
        toUpdates = false
        web.loadUrl(it.origin + if (page != null) "/?lien=${System.nanoTime()}$page" else "/")
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val event = if (intent.action == Updates.OPEN) "mt4:maj" else "mt4:lien"
        if (intent.action == Updates.OPEN) toUpdates = true else link = intent.data ?: return
        if (engine == null) return // lu à l'ouverture de la page
        // La page y va elle-même, après avoir demandé pour une saisie en cours. Sinon (erreur, page pas encore prête), la rouvrir.
        web.evaluateJavascript("!window.dispatchEvent(new Event('$event', { cancelable: true }))") { if (it != "true") load() else toUpdates = false }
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
        if (code != CAMERA) return // notifications : la page relit l'état au retour de la question
        val request = cameraRequest ?: return
        cameraRequest = null
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) grantCamera(request) else request.deny()
    }

    @Deprecated("Activity sans AppCompat")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val uri = data?.data?.takeIf { result == RESULT_OK }
        when (code) {
            FILE -> {
                filePicker?.onReceiveValue(uri?.let { arrayOf(it) })
                filePicker = null
            }
            FOLDER -> {
                uri?.let { Vault.setFolder(this, it) } // gardé même si l'application a été relancée pendant le choix
                folderChosen?.invoke(uri != null)
                folderChosen = null
            }
            DOCUMENT -> {
                val created = documentCreated
                documentCreated = null
                if (created != null) created(uri)
                else if (uri != null) runCatching { DocumentsContract.deleteDocument(contentResolver, uri) } // demande perdue : pas de fichier vide
            }
        }
    }

    fun chooseFolder(done: (Boolean) -> Unit) {
        folderChosen?.invoke(false)
        folderChosen = done
        if (!launch(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), FOLDER)) { folderChosen = null; done(false) }
    }

    fun createDocument(done: (Uri?) -> Unit) {
        documentCreated?.invoke(null)
        documentCreated = done
        val encrypted = Vault.isEncrypted(this)
        val name = "mangatrack-sauvegarde-${SimpleDateFormat("yyyyMMdd-HHmm", Locale.ROOT).format(Date())}.zip" + if (encrypted) ".chiffre" else ""
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType(if (encrypted) "application/octet-stream" else "application/zip").putExtra(Intent.EXTRA_TITLE, name)
        if (!launch(intent, DOCUMENT)) { documentCreated = null; done(null) }
    }

    @Suppress("DEPRECATION")
    private fun launch(intent: Intent, code: Int) = try {
        startActivityForResult(intent, code)
        true
    } catch (_: ActivityNotFoundException) {
        toast("Ce téléphone n'a pas de sélecteur de documents.")
        false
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

    fun openOutside(intent: Intent) {
        try { startActivity(intent) } catch (_: ActivityNotFoundException) { toast("Aucune application pour ouvrir ce lien.") }
    }

    private fun toast(text: String) = runOnUiThread { Toast.makeText(this, text, Toast.LENGTH_LONG).show() }

    @Deprecated("Retour prédictif désactivé dans le manifeste")
    @SuppressLint("GestureBackNavigation")
    override fun onBackPressed() {
        if (findViewById<View>(R.id.error).visibility == View.VISIBLE) return quit()
        if (web.canGoBack()) return web.goBack()
        // Android ne voit pas la fenêtre d'une page jamais touchée (ouverte par un lien) ; la page, elle, la ferme.
        web.evaluateJavascript("history.state?.window > 0 && (history.back(), true)") { if (it != "true") quit() }
    }

    @Suppress("DEPRECATION")
    private fun quit() = super.onBackPressed()

    override fun onSaveInstanceState(state: Bundle) {
        super.onSaveInstanceState(state)
        if (::web.isInitialized) web.saveState(state)
        state.putString(ORIGIN, engine?.origin)
    }

    /** Arrivée et départ : occasion d'échanger avec le serveur, si une synchronisation est configurée. */
    override fun onStart() {
        super.onStart()
        visible = this
        Updates.present(this)
        Updates.dismiss(this)
        exchange()
    }

    /** Retour d'un écran d'Android posé par-dessus : la page relit son état (une WebView ne reçoit pas toujours « focus »). */
    override fun onWindowFocusChanged(focused: Boolean) {
        super.onWindowFocusChanged(focused)
        if (focused && engine != null) web.evaluateJavascript("window.dispatchEvent(new Event('mt4:retour'))", null)
    }

    override fun onStop() {
        super.onStop()
        if (visible === this) visible = null
        exchange()
    }

    private fun exchange() {
        if (engine != null) background { Engine.phone(this).callAttr("exchange") }
    }

    override fun onDestroy() {
        executor.shutdown()
        if (::web.isInitialized) web.destroy()
        super.onDestroy()
    }

    companion object {
        /** Écran affiché, s'il y en a un (remis à null dès qu'il est quitté : pas de fuite). */
        @SuppressLint("StaticFieldLeak")
        @Volatile var visible: MainActivity? = null
            private set
        private const val FILE = 1
        private const val CAMERA = 2
        private const val FOLDER = 3
        private const val DOCUMENT = 4
        const val NOTICES = 5
        private const val ORIGIN = "origin"
        private const val SYNC_PAGE = "#/parametres/synchro"
        private const val UPDATE_PAGE = "#/parametres/mises-a-jour"
    }
}
