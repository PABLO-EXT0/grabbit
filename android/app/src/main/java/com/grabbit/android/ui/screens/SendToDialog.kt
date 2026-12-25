package com.grabbit.android.ui.screens

import android.os.Build
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Handoff
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.common.Ask
import com.grabbit.android.ui.common.FlatButton

/** The "Send to" menu: only the apps that can use at least one of the finished downloads picked. */
@Composable
internal fun SendToDialog(jobs: List<DownloadJob>, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val finished = remember(jobs) { jobs.filter { it.status == JobStatus.DONE && it.filePath != null } }
    val tooOld = Build.VERSION.SDK_INT < Build.VERSION_CODES.Q
    Ask("Send to", yes = "Cancel", onYes = onDismiss, onClose = onDismiss, no = null) {
        if (tooOld) {
            Text("This needs Android 10 or newer. Open the file from your file manager.")
        } else if (finished.isEmpty()) {
            Text("Only finished downloads can be sent.")
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Handoff.App.entries.forEach { app ->
                    val fitting = app.fitting(finished)
                    if (fitting.isEmpty()) return@forEach
                    val packageName = remember(app) { Handoff.installed(context, app) }
                    val some = if (fitting.size < finished.size) " (${fitting.size} of ${finished.size}, ${app.takes} only)" else ""
                    val label = if (packageName == null) "Get ${app.label}" else app.label + some
                    FlatButton(label, {
                        val wrong = if (packageName == null) Handoff.get(context, app)
                        else Handoff.send(context, app, packageName, fitting.mapNotNull { it.filePath })
                        wrong?.let { Toast.makeText(context, it, Toast.LENGTH_LONG).show() }
                        onDismiss()
                    })
                }
            }
        }
    }
}
