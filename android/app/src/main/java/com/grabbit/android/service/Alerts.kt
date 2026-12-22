package com.grabbit.android.service

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import com.grabbit.android.MainActivity
import com.grabbit.android.core.Files

/** The notification each download leaves when it ends. Android drops them if notifications are not allowed. */
object Alerts {
    private const val CHANNEL_ID = "grabbit_results"
    private const val TAG = "result"

    fun finished(context: Context, jobId: Long, name: String, savedPath: String) =
        show(context, jobId, "Downloaded", name, android.R.drawable.stat_sys_download_done,
            Files.viewIntent(context, savedPath))

    fun failed(context: Context, jobId: Long, title: String, reason: String) =
        show(context, jobId, "Download failed", "$title: $reason", android.R.drawable.stat_notify_error, null)

    /** Android ended the background time it allows for downloads. */
    fun stopped(context: Context) = show(
        context, 0, "Downloads paused",
        "Android's limit for background downloading was reached. Open Grabbit and resume them.",
        android.R.drawable.stat_notify_error, null
    )

    private fun show(context: Context, jobId: Long, heading: String, text: String, icon: Int, tap: Intent?) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "Finished and failed downloads", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val open = tap ?: Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK)
        val pending = PendingIntent.getActivity(
            context, jobId.toInt(), open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        manager.notify(
            TAG, jobId.toInt(),
            NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(icon)
                .setContentTitle(heading)
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(pending)
                .setAutoCancel(true)
                .build()
        )
    }
}
