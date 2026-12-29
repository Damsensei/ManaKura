package fr.mangatrack.app

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.os.PersistableBundle
import android.util.Log
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import kotlin.concurrent.thread

/**
 * Sauvegarde programmée et contrôle des mises à jour, application fermée ou non. Android choisit le moment exact.
 * JobScheduler suffit (tâches périodiques, conservées au redémarrage) : WorkManager ajouterait une base de données et
 * six bibliothèques pour faire appel à lui.
 */
class Jobs : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        thread(name = "tache-${params.jobId}") {
            val retry = try {
                if (params.jobId == BACKUP) save() else update()
                false
            } catch (error: Exception) {
                Log.w("MangaTrack", "Tâche ${params.jobId}", error)
                error !is VaultProblem || error.retry
            }
            jobFinished(params, retry)
        }
        return true
    }

    /** Conditions perdues (réseau, délai) : Android relancera. Une copie en cours finit ou sera effacée la fois suivante. */
    override fun onStopJob(params: JobParameters) = true

    private fun save() {
        // Une tâche périodique peut partir juste après une sauvegarde à la demande : inutile de la doubler.
        val state = Vault.state(this)
        val last = state.optString("lastOk").takeIf { it.startsWith("2") }?.let(Instant::parse)
        val hours = state.getInt("hours").toLong()
        if (hours > 0 && (last == null || Duration.between(last, Instant.now()).toMinutes() > hours * 30)) Vault.save(this)
    }

    private fun update() {
        val state = JSONObject(Engine.phone(this).callAttr("update").toString())
        val notice = state.optJSONObject("notify")
        // Installer ferme l'application : jamais sous les yeux de l'utilisateur, ni pendant une sauvegarde.
        if (state.getBoolean("install") && MainActivity.visible == null && !Vault.state(this).getBoolean("running")) Updates.install(this, notice?.getString("version"))
        else if (notice != null) Updates.announce(this, notice.getString("version"), notice.getBoolean("ready"))
    }

    companion object {
        private const val BACKUP = 1
        private const val UPDATE = 2
        private const val HOUR = 3_600_000L

        fun backup(context: Context, hours: Int, network: Boolean) =
            plan(context, BACKUP, hours, if (network) JobInfo.NETWORK_TYPE_ANY else JobInfo.NETWORK_TYPE_NONE)

        /** Deux passages par jour au plus ; le moteur n'interroge la source qu'une fois par jour (releases.tick). */
        fun update(context: Context) {
            val wanted = JSONObject(Engine.phone(context).callAttr("update_settings").toString())
            plan(context, UPDATE, if (wanted.getBoolean("auto")) 12 else 0,
                if (wanted.getBoolean("wifi")) JobInfo.NETWORK_TYPE_UNMETERED else JobInfo.NETWORK_TYPE_ANY)
        }

        private fun plan(context: Context, id: Int, hours: Int, network: Int) {
            val scheduler = context.getSystemService(JobScheduler::class.java)
            if (hours <= 0) return scheduler.cancel(id)
            // Replanifier à l'identique remettrait l'attente à zéro à chaque ouverture de l'application.
            val same = "$hours/$network"
            if (scheduler.getPendingJob(id)?.extras?.getString("plan") == same) return
            scheduler.schedule(JobInfo.Builder(id, ComponentName(context, Jobs::class.java))
                .setPeriodic(hours * HOUR).setPersisted(true).setRequiresBatteryNotLow(true).setRequiredNetworkType(network)
                .setBackoffCriteria(HOUR / 2, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
                .setExtras(PersistableBundle().apply { putString("plan", same) }).build())
        }
    }
}
