package fr.mangatrack.app

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.TimeZone

/** MangaTrack lui-même (Python), dans ce processus ; il ne répond que sur ce téléphone (app/phone.py). */
class Engine private constructor(val origin: String, val cookie: String) {
    companion object {
        @Volatile private var running: Engine? = null

        /** Bloquant (une à quelques secondes au premier appel) : jamais sur le fil de l'interface. */
        @Synchronized
        fun start(context: Context): Engine = running ?: run {
            if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
            val directory = File(context.filesDir, "mangatrack").path
            val state = JSONObject(phone().callAttr("start", directory, TimeZone.getDefault().id).toString())
            Engine(state.getString("origin"), state.getString("cookie")).also { running = it }
        }

        fun phone() = Python.getInstance().getModule("app.phone")
    }
}
