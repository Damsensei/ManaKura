package fr.mangatrack.app

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.system.ErrnoException
import android.system.OsConstants
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.MessageDigest
import java.time.Instant
import java.util.concurrent.locks.ReentrantLock
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlin.concurrent.withLock

/** `retry` : cause passagère (place, réseau), Android peut réessayer seul ; sinon il faut l'utilisateur. */
class VaultProblem(message: String, val retry: Boolean = false) : IOException(message)

/**
 * Copies de la sauvegarde complète (app/vault.py) hors de l'application, là où l'utilisateur l'a choisi avec le
 * sélecteur de documents d'Android. Chaque copie est relue et comparée ; les anciennes ne sont retirées qu'ensuite,
 * et seulement celles que l'application a elle-même écrites. Docs : docs/SAUVEGARDES.md.
 */
object Vault {
    private const val ACCESS = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
    private const val KEY = "coffre"

    /** Stockage de l'appareil. Toute autre source peut envoyer le fichier ailleurs : chiffrement obligatoire. */
    private val LOCAL = setOf("com.android.externalstorage.documents", "com.android.providers.downloads.documents", "com.android.providers.media.documents")
    private val lock = ReentrantLock()

    private fun prefs(context: Context) = context.getSharedPreferences("coffre", Context.MODE_PRIVATE)
    private fun folder(context: Context) = prefs(context).getString("folder", null)?.let(Uri::parse)
    private fun isLocal(uri: Uri) = uri.authority in LOCAL
    private fun allowed(context: Context, tree: Uri) =
        context.contentResolver.persistedUriPermissions.any { it.uri == tree && it.isWritePermission && it.isReadPermission }

    // ---- état et réglages
    fun state(context: Context): JSONObject {
        val prefs = prefs(context)
        val tree = folder(context)
        return JSONObject()
            .put("folder", tree?.let { prefs.getString("folderName", null) ?: "Dossier choisi" } ?: JSONObject.NULL)
            .put("provider", tree?.let { provider(context, it) } ?: JSONObject.NULL)
            .put("local", tree == null || isLocal(tree)).put("allowed", tree == null || allowed(context, tree))
            .put("hours", prefs.getInt("hours", 0)).put("keep", prefs.getInt("keep", 5))
            .put("encrypted", prefs.contains("phrase")).put("running", lock.isLocked)
            .put("copies", written(context).size).put("partial", JSONArray(prefs.getString("missing", "[]")))
            .put("lastOk", prefs.getString("lastOk", null) ?: JSONObject.NULL).put("lastName", prefs.getString("lastName", null) ?: JSONObject.NULL)
            .put("lastSize", prefs.getLong("lastSize", 0))
            .put("lastTry", prefs.getString("lastTry", null) ?: JSONObject.NULL).put("error", prefs.getString("error", null) ?: JSONObject.NULL)
            .put("single", single(context, "single") ?: JSONObject.NULL).put("singleFull", single(context, "singleFull") ?: JSONObject.NULL)
    }

    /** Dernière copie unique relue avec succès (`single`), et dernière complète (`singleFull`). Rien ne dit que le fichier existe encore. */
    private fun single(context: Context, key: String) =
        prefs(context).getString(key, null)?.let { JSONObject(it).apply { remove("uri") } } // l'adresse reste côté Android

    /** Nom de l'application qui fournit cet emplacement (« Google Drive »…), donné par Android. */
    private fun provider(context: Context, uri: Uri): String = if (isLocal(uri)) "Ce téléphone" else
        context.packageManager.resolveContentProvider(uri.authority.orEmpty(), 0)?.applicationInfo?.loadLabel(context.packageManager)?.toString() ?: "Autre application"

    fun setFolder(context: Context, tree: Uri) {
        val resolver = context.contentResolver
        resolver.takePersistableUriPermission(tree, ACCESS)
        val old = folder(context)
        if (old == tree) return prefs(context).edit().remove("error").apply()
        if (old != null) runCatching { resolver.releasePersistableUriPermission(old, ACCESS) }
        // Les copies de l'ancien dossier y restent : elles ne sont plus suivies, donc plus jamais effacées.
        prefs(context).edit().putString("folder", tree.toString()).putString("folderName", name(resolver, root(tree)))
            .remove("written").remove("partial").remove("missing").remove("pending").remove("error").apply()
        schedule(context)
    }

    fun configure(context: Context, hours: Int, keep: Int) {
        prefs(context).edit().putInt("hours", if (hours <= 0) 0 else hours.coerceIn(6, 24 * 31)).putInt("keep", keep.coerceIn(1, 60)).apply()
        schedule(context)
    }

    fun schedule(context: Context) {
        val tree = folder(context)
        Jobs.backup(context, if (tree == null) 0 else prefs(context).getInt("hours", 0), network = tree != null && !isLocal(tree))
    }

    // ---- phrase secrète : gardée pour les copies programmées, chiffrée par une clé qui ne quitte pas ce téléphone
    fun setPhrase(context: Context, phrase: String) {
        if (phrase.isEmpty()) return prefs(context).edit().remove("phrase").apply()
        // Règle du moteur (app/sealed.py), celle qui jugera chaque copie : Kotlin compte autrement les accents et les espaces.
        Engine.phone(context).callAttr("phrase_problem", phrase)?.let { throw VaultProblem(it.toString()) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        val sealed = cipher.iv + cipher.doFinal(phrase.toByteArray())
        prefs(context).edit().putString("phrase", Base64.encodeToString(sealed, Base64.NO_WRAP)).remove("error").apply()
    }

    private fun phrase(context: Context): String? {
        val sealed = Base64.decode(prefs(context).getString("phrase", null) ?: return null, Base64.NO_WRAP)
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, sealed, 0, 12)) }
            String(cipher.doFinal(sealed, 12, sealed.size - 12))
        } catch (_: GeneralSecurityException) {
            throw VaultProblem("La phrase secrète gardée sur ce téléphone n'est plus lisible : saisissez-la de nouveau.")
        }
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(KEY, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }

    // ---- copier
    /** Copie dans le dossier choisi, à la demande ou programmée. Le résultat est gardé pour l'écran. */
    fun save(context: Context) = lock.withLock {
        val prefs = prefs(context)
        try {
            val tree = folder(context) ?: throw VaultProblem("Choisissez d'abord un dossier.")
            if (!allowed(context, tree)) throw VaultProblem("Android ne donne plus accès à ce dossier (déplacé, supprimé ou accès retiré) : choisissez-le de nouveau.")
            // Copie coupée la fois précédente (arrêt du téléphone) : incomplète, donc effacée.
            prefs.getString("pending", null)?.let { delete(context.contentResolver, Uri.parse(it)) }
            val made = create(context, isLocal(tree))
            val target = try {
                DocumentsContract.createDocument(context.contentResolver, root(tree), mime(made), made.getString("name"))
            } catch (error: Exception) {
                throw problem(error)
            } ?: throw VaultProblem("Ce dossier refuse l'enregistrement : choisissez-en un autre.")
            prefs.edit().putString("pending", target.toString()).commit()
            copy(context.contentResolver, made, target)
            val now = Instant.now().toString()
            val missing = made.getJSONArray("missing") // collections illisibles : la copie n'est pas complète
            val list = if (missing.length() == 0) "written" else "partial"
            prefs.edit().apply {
                remove("pending").remove("error").putString("missing", missing.toString()).putString("lastTry", now)
                    .putString(list, JSONArray(written(context, list) + target.toString()).toString())
                if (list == "written") putString("lastOk", now).putString("lastName", made.getString("name")).putLong("lastSize", made.getLong("size"))
            }.commit()
            rotate(context, list)
        } catch (error: Exception) {
            prefs.edit().putString("error", readable(error)).putString("lastTry", Instant.now().toString()).apply()
            throw error
        } finally {
            runCatching { Engine.phone(context).callAttr("saved") }
        }
    }

    /** Copie unique, à l'endroit que l'utilisateur vient de nommer. Un échec n'y laisse pas de fichier incomplet. */
    fun copyTo(context: Context, target: Uri): JSONObject = lock.withLock {
        val prefs = prefs(context)
        var writing = false
        try {
            val made = create(context, isLocal(target))
            writing = true
            // Fichier déjà connu, choisi de nouveau : il va être remplacé, ou effacé en cas d'échec.
            prefs.edit().apply {
                listOf("single", "singleFull").forEach { key ->
                    if (prefs.getString(key, null)?.let { JSONObject(it).optString("uri") } == target.toString()) remove(key)
                }
            }.commit()
            copy(context.contentResolver, made, target)
            val done = JSONObject().put("name", name(context.contentResolver, target)).put("size", made.getLong("size"))
                .put("encrypted", made.getBoolean("encrypted")).put("missing", made.getJSONArray("missing")).put("provider", provider(context, target)).put("local", isLocal(target))
                .put("at", Instant.now().toString())
            val kept = JSONObject(done.toString()).put("uri", target.toString()).toString()
            prefs.edit().apply {
                putString("single", kept)
                if (made.getJSONArray("missing").length() == 0) putString("singleFull", kept) // une partielle ne fait pas oublier la complète
            }.commit()
            done
        } catch (error: Exception) {
            // Échec avant toute écriture : une ancienne sauvegarde choisie pour être remplacée reste intacte.
            if (writing || isEmpty(context.contentResolver, target)) delete(context.contentResolver, target)
            throw error
        } finally {
            runCatching { Engine.phone(context).callAttr("saved") }
        }
    }

    fun isEncrypted(context: Context) = prefs(context).contains("phrase")

    private fun create(context: Context, local: Boolean): JSONObject {
        val phrase = phrase(context)
        if (phrase == null && !local) throw VaultProblem("Cet emplacement peut envoyer le fichier en ligne : choisissez d'abord une phrase secrète.")
        return JSONObject(Engine.phone(context).callAttr("save", phrase).toString())
    }

    private fun mime(made: JSONObject) = if (made.getBoolean("encrypted")) "application/octet-stream" else "application/zip"

    private fun copy(resolver: ContentResolver, made: JSONObject, target: Uri) {
        try {
            // « t » : remplacer un fichier plus long en laisserait sinon la fin, et la relecture échouerait.
            val out = resolver.openOutputStream(target, "wt") ?: throw IOException()
            out.use { File(made.getString("path")).inputStream().use { source -> source.copyTo(it, 1 shl 16) } }
            val digest = MessageDigest.getInstance("SHA-256")
            val back = resolver.openInputStream(target) ?: throw IOException()
            back.use {
                val buffer = ByteArray(1 shl 16)
                while (true) digest.update(buffer, 0, it.read(buffer).takeIf { n -> n > 0 } ?: break)
            }
            if (digest.digest().joinToString("") { "%02x".format(it) } != made.getString("sha256")) {
                throw VaultProblem("La copie relue est différente de l'original : réessayez, ou choisissez un autre emplacement.", retry = true)
            }
        } catch (error: Exception) {
            delete(resolver, target)
            throw problem(error)
        }
    }

    private fun problem(error: Exception): Exception = when {
        error is VaultProblem -> error
        generateSequence<Throwable>(error) { it.cause }.any { it is ErrnoException && it.errno == OsConstants.ENOSPC || it.message?.contains("ENOSPC") == true } ->
            VaultProblem("Plus assez de place à cet emplacement. Vos copies précédentes sont intactes.", retry = true)
        error is SecurityException -> VaultProblem("Android ne donne plus accès à cet emplacement : choisissez-le de nouveau.")
        error is IOException || error is IllegalArgumentException || error is IllegalStateException || error is UnsupportedOperationException ->
            VaultProblem("Emplacement introuvable ou injoignable. MangaTrack n'a rien effacé.", retry = true)
        else -> error
    }

    /** Copies écrites ici, de la plus ancienne à la plus récente. */
    private fun written(context: Context, list: String = "written"): List<String> =
        JSONArray(prefs(context).getString(list, "[]")).let { list -> List(list.length()) { list.getString(it) } }

    /** Complètes et partielles sont comptées à part : une copie partielle n'efface jamais une complète. */
    private fun rotate(context: Context, list: String) {
        val all = written(context, list)
        val keep = all.takeLast(prefs(context).getInt("keep", 5))
        all.dropLast(keep.size).forEach { delete(context.contentResolver, Uri.parse(it)) }
        prefs(context).edit().putString(list, JSONArray(keep).toString()).apply()
    }

    private fun delete(resolver: ContentResolver, uri: Uri) {
        runCatching { DocumentsContract.deleteDocument(resolver, uri) } // déjà effacée par l'utilisateur : rien à faire
    }

    private fun isEmpty(resolver: ContentResolver, uri: Uri) =
        runCatching { resolver.openInputStream(uri)?.use { it.read() } == -1 }.getOrDefault(false)

    private fun root(tree: Uri): Uri = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))

    private fun name(resolver: ContentResolver, uri: Uri): String? = runCatching {
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
    }.getOrNull()
}
