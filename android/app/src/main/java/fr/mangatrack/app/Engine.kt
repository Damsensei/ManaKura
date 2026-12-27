package fr.mangatrack.app

import android.content.Context
import com.chaquo.python.PyException
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.TimeZone

/** MangaTrack lui-même (Python), dans ce processus ; il ne répond que sur ce téléphone (app/phone.py). */
class Engine private constructor(val origin: String, val cookie: String) {
    companion object {
        @Volatile private var running: Engine? = null
        private var module: PyObject? = null

        /** Bloquant (une à quelques secondes au premier appel) : jamais sur le fil de l'interface. */
        @Synchronized
        fun start(context: Context): Engine = running ?: run {
            val directory = directory(context)
            File(directory, "maj").deleteRecursively() // mises à jour téléchargées par la 0.11, remplacées par « apk »
            val state = JSONObject(phone(context).callAttr("start", directory.path, TimeZone.getDefault().id, BuildConfig.VERSION_CODE).toString())
            Engine(state.getString("origin"), state.getString("cookie")).also { running = it }
        }

        /** Python réglé, sans moteur lancé : suffit aux tâches de fond (Jobs). */
        @Synchronized
        fun phone(context: Context): PyObject = module ?: run {
            if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
            Python.getInstance().getModule("app.phone").also {
                it.callAttr("configure", directory(context).path, TimeZone.getDefault().id, BuildConfig.VERSION_CODE)
                module = it
            }
        }

        private fun directory(context: Context) = File(context.filesDir, "mangatrack")
    }
}

/** Message à montrer. Python préfixe les siens du nom de l'exception (« VaultError: … »). */
fun readable(error: Throwable): String {
    val text = error.message?.lineSequence()?.first()?.ifBlank { null } ?: return "Action impossible."
    return if (error is PyException) text.substringAfter(": ") else text
}
