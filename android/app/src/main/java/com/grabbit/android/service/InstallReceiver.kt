package com.grabbit.android.service

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.widget.Toast
import com.grabbit.android.core.UpdateException
import java.io.File

/**
 * Hands a downloaded APK to Android's installer, which asks the user and refuses any APK
 * that is not signed with the installed app's key.
 */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                // Android may refuse to open it from the background; that must not take the app down.
                guarded({ context.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }) {
                    Toast.makeText(context, "Update not installed: could not open Android's installer. Try again.", Toast.LENGTH_LONG).show()
                }
            }
            PackageInstaller.STATUS_SUCCESS, PackageInstaller.STATUS_FAILURE_ABORTED -> Unit
            else -> Toast.makeText(
                context,
                "Update not installed: " + intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE),
                Toast.LENGTH_LONG
            ).show()
        }
    }

    companion object {
        internal fun guarded(open: () -> Unit, onRefused: () -> Unit) {
            try {
                open()
            } catch (e: Exception) {
                onRefused()
            }
        }

        fun install(context: Context, apk: File, version: String) {
            val info = context.packageManager.getPackageArchiveInfo(apk.path, 0)
            if (info?.packageName != context.packageName || info.versionName != version) {
                throw UpdateException("The download is not Grabbit $version.")
            }
            val installer = context.packageManager.packageInstaller
            val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            params.setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
            }
            val id = installer.createSession(params)
            try {
                installer.openSession(id).use { session ->
                    session.openWrite("grabbit.apk", 0, apk.length()).use { out ->
                        apk.inputStream().use { it.copyTo(out) }
                        session.fsync(out)
                    }
                    // Mutable: the installer adds its status to the intent.
                    val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
                    val status = PendingIntent.getBroadcast(
                        context, id, Intent(context, InstallReceiver::class.java),
                        PendingIntent.FLAG_UPDATE_CURRENT or mutable
                    )
                    session.commit(status.intentSender)
                }
            } catch (e: Exception) {
                runCatching { installer.abandonSession(id) }
                throw UpdateException("Could not start the installer: ${e.message}", e)
            }
        }
    }
}
