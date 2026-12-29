package fr.mangatrack.app

import android.content.ContentValues
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.webkit.WebView
import android.widget.Toast
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.NotFoundException
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import org.json.JSONObject
import java.io.IOException

/** Côté Android de `app/static/v4/core/android.js` ; injecté seulement dans les pages du moteur embarqué. */
class Bridge(private val activity: MainActivity) : WebViewCompat.WebMessageListener {
    private var awaitingBytes: JSONObject? = null

    fun attach(web: WebView, origin: String) {
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) &&
            WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_ARRAY_BUFFER)
        ) WebViewCompat.addWebMessageListener(web, "MangaTrackApp", setOf(origin), this)
    }

    override fun onPostMessage(view: WebView, message: WebMessageCompat, sourceOrigin: Uri, isMainFrame: Boolean, replyProxy: JavaScriptReplyProxy) {
        if (!isMainFrame) return
        if (message.type == WebMessageCompat.TYPE_ARRAY_BUFFER) {
            awaitingBytes?.let { handle(it, message.arrayBuffer, replyProxy) }
            awaitingBytes = null
        } else {
            val request = JSONObject(message.data ?: return)
            if (request.optBoolean("bytes")) awaitingBytes = request else handle(request, ByteArray(0), replyProxy)
        }
    }

    private fun handle(request: JSONObject, bytes: ByteArray, proxy: JavaScriptReplyProxy) {
        fun reply(key: String, value: Any?) = activity.runOnUiThread {
            proxy.postMessage(JSONObject().put("id", request.getInt("id")).put(key, value ?: JSONObject.NULL).toString())
        }
        fun background(work: () -> Any?) = activity.background {
            try {
                reply("value", work())
            } catch (error: Exception) {
                reply("error", readable(error))
            }
        }
        when (request.getString("t")) {
            "info" -> reply("value", JSONObject().put("version", BuildConfig.VERSION_NAME).put("code", BuildConfig.VERSION_CODE))
            "theme" -> { activity.setDark(request.getBoolean("dark")); reply("value", true) }
            "link" -> reply("value", activity.takeLink()?.let {
                JSONObject().put("url", it.getQueryParameter("url").orEmpty()).put("code", it.getQueryParameter("code").orEmpty())
            })
            "update" -> background { Updates.state(activity) }
            "update-allow" -> { activity.openOutside(Updates.permissionScreen(activity)); reply("value", true) }
            "update-notify" -> { activity.runOnUiThread { Updates.askNotices(activity) }; reply("value", true) }
            "update-plan" -> background { Jobs.update(activity); true }
            "install" -> background { Updates.install(activity); true }
            "vault" -> background { Vault.state(activity) }
            "vault-config" -> background { Vault.configure(activity, request.getInt("hours"), request.getInt("keep")); Vault.state(activity) }
            "vault-phrase" -> background { Vault.setPhrase(activity, request.getString("phrase")); Vault.state(activity) }
            "vault-save" -> background { Vault.save(activity); Vault.state(activity) }
            // Réponse « null » si l'utilisateur referme le sélecteur.
            "vault-folder" -> activity.chooseFolder { chosen -> background { if (chosen) Vault.state(activity) else null } }
            "vault-copy" -> activity.createDocument { uri -> background { uri?.let { Vault.copyTo(activity, it) } } }
            "scan" -> background { decode(bytes, request.getInt("width"), request.getInt("height")) }
            "save" -> background { save(request.getString("name"), request.getString("mime"), bytes); true }
            else -> reply("error", "Application à mettre à jour.")
        }
    }

    private fun decode(grey: ByteArray, width: Int, height: Int): String? {
        fun read(pixels: ByteArray, w: Int, h: Int) = try {
            val image = PlanarYUVLuminanceSource(pixels, w, h, 0, 0, w, h, false)
            MultiFormatReader().decode(BinaryBitmap(HybridBinarizer(image)), HINTS).text
        } catch (_: NotFoundException) {
            null
        }
        // Un code-barres ne se lit que dans sa largeur : second essai pour un livre tenu couché.
        return read(grey, width, height)
            ?: read(ByteArray(grey.size) { i -> grey[(height - 1 - i % height) * width + i / height] }, height, width)
    }

    fun save(name: String, mime: String, bytes: ByteArray) {
        val resolver = activity.contentResolver
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime.substringBefore(';').ifBlank { "application/octet-stream" })
            put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: throw IOException("Enregistrement impossible.")
        resolver.openOutputStream(uri)?.use { it.write(bytes) } ?: throw IOException("Enregistrement impossible.")
        activity.runOnUiThread { Toast.makeText(activity, "Enregistré dans Téléchargements : $name", Toast.LENGTH_LONG).show() }
    }

    private companion object {
        val HINTS = mapOf(
            DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.EAN_13, BarcodeFormat.EAN_8, BarcodeFormat.UPC_A),
            DecodeHintType.TRY_HARDER to true,
        )
    }
}
