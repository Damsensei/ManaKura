package fr.mangatrack.app

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.WebStorage
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import java.io.File
import java.io.IOException
import javax.net.ssl.SSLException
import kotlin.concurrent.thread

/** Seul réglage de l'application : l'adresse du serveur. */
class ConnectActivity : Activity() {
    private val address by lazy { findViewById<EditText>(R.id.address) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContentView(R.layout.activity_connect)
        padForSystemBars(findViewById(R.id.root))
        setBarsDark(this, isNight(this))
        findViewById<Button>(R.id.connect).setOnClickListener { connect() }
        address.setOnEditorActionListener { _, action, _ -> (action == EditorInfo.IME_ACTION_GO).also { if (it) connect() } }
        if (state == null) prefill(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        prefill(intent)
    }

    private fun prefill(intent: Intent) {
        val linked = intent.data?.takeIf { it.isHierarchical }?.getQueryParameter("url")
        address.setText(linked ?: Server.load(this)?.origin.orEmpty())
        address.setSelection(address.length())
    }

    private fun connect() {
        val origin = Server.normalize(address.text.toString())
            ?: return show(if (address.text.trim().startsWith("http://", true)) "L'adresse doit commencer par https://." else "Adresse non reconnue. Exemple : 192.168.1.10:10020")
        busy(true)
        thread {
            val outcome: () -> Unit = try {
                val server = Server(origin)
                server.info();
                { finishWith(server) }
            } catch (_: SSLException) {
                privateAuthority(origin)
            } catch (error: IOException) {
                { show(explain(error)) }
            }
            runOnUiThread { if (!isDestroyed) { busy(false); outcome() } }
        }
    }

    /** Certificat inconnu d'Android : essayer l'autorité du Caddy fourni, après confirmation. */
    private fun privateAuthority(origin: String): () -> Unit = try {
        val server = Server.fetchAuthority(origin)?.let { Server(origin, it) }
        if (server == null) {
            { show("Le certificat de ce serveur n'est pas reconnu. Mettez MangaTrack à jour, ou installez l'autorité de votre proxy dans les réglages d'Android.") }
        } else {
            server.info(); // l'autorité annoncée a bien signé le certificat de cette adresse
            { confirm(server) }
        }
    } catch (_: SSLException) {
        { show("Le certificat ne correspond pas à cette adresse. Utilisez l'adresse configurée sur le serveur (SITE_ADDRESS).") }
    } catch (error: IOException) {
        { show(explain(error)) }
    }

    private fun confirm(server: Server) {
        AlertDialog.Builder(this)
            .setTitle("Certificat privé")
            .setMessage("Ce serveur utilise son propre certificat, comme prévu par l'installation Docker de MangaTrack.\n\n" +
                "Continuez si vous êtes sur votre réseau. L'application n'acceptera ensuite que ce certificat.\n\n" +
                "Empreinte SHA-256 :\n${Server.fingerprint(server.ca!!)}")
            .setPositiveButton("Faire confiance") { _, _ -> finishWith(server) }
            .setNegativeButton("Annuler", null)
            .show()
    }

    private fun finishWith(server: Server) {
        val previous = Server.load(this)
        if (previous != null && previous.origin != server.origin) {
            AlertDialog.Builder(this)
                .setTitle(R.string.change_server)
                .setMessage("La copie hors ligne de ${previous.origin} sera effacée de ce téléphone, avec les modifications pas encore envoyées. Rien n'est effacé sur le serveur.")
                .setPositiveButton("Changer") { _, _ ->
                    CookieManager.getInstance().removeAllCookies(null)
                    WebStorage.getInstance().deleteAllData()
                    File(filesDir, "shell").deleteRecursively()
                    open(server)
                }
                .setNegativeButton("Annuler", null)
                .show()
        } else open(server)
    }

    private fun open(server: Server) {
        server.save(this)
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        finish()
    }

    private fun explain(error: IOException) =
        if (error is Server.NotMangaTrack) "Cette adresse répond, mais ce n'est pas un MangaTrack 0.10 ou plus récent."
        else "Serveur injoignable. Vérifiez l'adresse, le port, et que le téléphone est sur le même réseau (Wi-Fi ou VPN)."

    private fun show(text: String) { findViewById<TextView>(R.id.message).text = text }

    private fun busy(on: Boolean) {
        show("")
        findViewById<View>(R.id.connect).isEnabled = !on
        findViewById<View>(R.id.progress).visibility = if (on) View.VISIBLE else View.GONE
    }
}
