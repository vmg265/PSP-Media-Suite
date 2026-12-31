package io.github.vmg265.pspms.transfer

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import io.github.vmg265.pspms.App
import io.github.vmg265.pspms.BackupState
import io.github.vmg265.pspms.MainActivity
import io.github.vmg265.pspms.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Keeps copying while the app is in the background, and shows how far it is. */
class TransferService : Service() {
    private val scope = CoroutineScope(Dispatchers.Main)
    private var wake: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null
    private val model get() = (application as App).model

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            model.engine.stop()
            model.stopBackup()
            return START_NOT_STICKY
        }
        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, "Copying to the PSP", NotificationManager.IMPORTANCE_LOW))
        ServiceCompat.startForeground(this, 1, notification("Copying to the PSP", 0f), if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0)
        if (wake == null) {
            wake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pspms:copy").apply { acquire(6 * 3600 * 1000L) }
            @Suppress("DEPRECATION")
            wifi = applicationContext.getSystemService(WifiManager::class.java)?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "pspms:copy")?.apply { runCatching { acquire() } }
            scope.launch { follow() }
        }
        return START_NOT_STICKY
    }

    private suspend fun follow() {
        while (true) {
            val backup = model.backup.value
            when {
                model.engine.running.value -> {
                    val items = model.engine.items.value
                    val done = items.count { it.finished }
                    val progress = items.sumOf { (if (it.finished || it.status == Status.FAILED) 1f else it.progress).toDouble() } / items.size.coerceAtLeast(1)
                    show("Copying to the PSP, $done of ${items.size} finished", progress.toFloat())
                }
                backup is BackupState.Copying -> show("Copying ${backup.name}", backup.progress)
                else -> break
            }
            delay(1000)
        }
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun show(text: String, progress: Float) = runCatching { getSystemService(NotificationManager::class.java).notify(1, notification(text, progress)) }

    private fun notification(text: String, progress: Float): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, TransferService::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_refresh_cw).setContentTitle(text)
            .setContentText("Keep the PSP connected").setProgress(100, (progress * 100).toInt(), false).setOngoing(true).setOnlyAlertOnce(true)
            .setContentIntent(open).addAction(0, "Stop", stop).build()
    }

    /** Android 15 allows six hours a day; stopping cleanly keeps the rest in the queue. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        model.engine.stop()
        model.stopBackup()
        stopSelf()
    }

    override fun onDestroy() {
        scope.cancel()
        wake?.takeIf { it.isHeld }?.release()
        wifi?.takeIf { it.isHeld }?.release()
    }

    companion object {
        private const val CHANNEL = "transfer"
        private const val STOP = "stop"

        fun start(context: Context) {
            // Refused when the app is in the background; copying then simply goes on without a notification.
            runCatching { ContextCompat.startForegroundService(context, Intent(context, TransferService::class.java)) }
        }
    }
}
