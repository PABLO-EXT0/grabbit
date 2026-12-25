package com.grabbit.android.service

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
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import com.grabbit.android.GrabbitApp
import com.grabbit.android.MainActivity
import com.grabbit.android.R

class DownloadService : Service() {

    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                releaseLocks()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            else -> {
                acquireLocks()
                val activeCount = intent?.getIntExtra(EXTRA_ACTIVE_COUNT, 1) ?: 1
                val progress = intent?.getIntExtra(EXTRA_PROGRESS, 0) ?: 0
                val title = intent?.getStringExtra(EXTRA_TITLE) ?: "Downloading…"
                val notification = buildNotification(activeCount, progress, title)
                val started = runCatching {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                        startForeground(
                            NOTIFICATION_ID,
                            notification,
                            ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
                        )
                    } else {
                        startForeground(NOTIFICATION_ID, notification)
                    }
                }
                // Refused: the background time is used up, or Android does not allow a start right now.
                if (started.isFailure) {
                    releaseLocks()
                    stopSelf()
                    return START_NOT_STICKY
                }
                // No intent: Android brought the process back after killing it. The queue decides what goes on.
                if (intent == null) (application as? GrabbitApp)?.downloadManager?.pumpQueue()
            }
        }
        return START_STICKY
    }

    /** Android 15 allows data-sync services 6 hours a day in the background and crashes one that stays on. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        releaseLocks()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
        (application as? GrabbitApp)?.downloadManager?.onBackgroundTimeout()
    }

    override fun onDestroy() {
        releaseLocks()
        super.onDestroy()
    }

    private fun acquireLocks() {
        // Renew the safety timeout on every update so a long batch never loses its wake lock mid-way.
        if (wakeLock?.isHeld == true) runCatching { wakeLock?.acquire(60 * 60 * 1000L) }
        if (wakeLock?.isHeld != true) {
            val pm = getSystemService(PowerManager::class.java)
            wakeLock = pm?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Grabbit::DownloadWakeLock")?.apply {
                setReferenceCounted(false)
                acquire(60 * 60 * 1000L) // 1 hour safety timeout, renewed on progress updates
            }
        }
        if (wifiLock?.isHeld != true) {
            val wm = applicationContext.getSystemService(WifiManager::class.java)
            wifiLock = wm?.createWifiLock(WIFI_LOCK_MODE, "Grabbit::DownloadWifiLock")?.apply {
                setReferenceCounted(false)
                acquire()
            }
        }
    }

    private fun releaseLocks() {
        runCatching { if (wakeLock?.isHeld == true) wakeLock?.release() }
        runCatching { if (wifiLock?.isHeld == true) wifiLock?.release() }
        wakeLock = null
        wifiLock = null
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun buildNotification(activeCount: Int, progress: Int, title: String): Notification {
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val pendingOpen = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val contentTitle = if (activeCount > 1) {
            "Grabbit · $activeCount active downloads"
        } else {
            "Grabbit · $title"
        }

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_grabbit)
            .setContentTitle(contentTitle)
            .setContentText(if (progress > 0) "$progress%" else "Preparing…")
            .setProgress(100, progress.coerceIn(0, 100), progress <= 0)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(pendingOpen)
            .build()
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Downloads",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Active Grabbit downloads"
        }
        manager.createNotificationChannel(channel)
    }

    companion object {
        // Not low-latency: Android applies that one only while the app is on screen. (From Android 14 on the
        // system treats this mode as low-latency too, and offers no lock that works with the screen off.)
        @Suppress("DEPRECATION")
        internal const val WIFI_LOCK_MODE = WifiManager.WIFI_MODE_FULL_HIGH_PERF
        private const val CHANNEL_ID = "grabbit_downloads"
        private const val NOTIFICATION_ID = 1001
        private const val ACTION_START = "com.grabbit.android.action.START"
        private const val ACTION_STOP = "com.grabbit.android.action.STOP"
        private const val EXTRA_ACTIVE_COUNT = "active_count"
        private const val EXTRA_PROGRESS = "progress"
        private const val EXTRA_TITLE = "title"

        fun update(context: Context, activeCount: Int, progress: Int, title: String) {
            val intent = Intent(context, DownloadService::class.java).apply {
                action = ACTION_START
                putExtra(EXTRA_ACTIVE_COUNT, activeCount)
                putExtra(EXTRA_PROGRESS, progress)
                putExtra(EXTRA_TITLE, title)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            val intent = Intent(context, DownloadService::class.java).apply {
                action = ACTION_STOP
            }
            context.startService(intent)
        }
    }
}
