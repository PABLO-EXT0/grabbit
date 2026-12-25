package com.grabbit.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Quality
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.ui.common.Ask
import com.grabbit.android.ui.common.FieldRow
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.Stepper
import com.grabbit.android.ui.common.TickRow
import com.grabbit.android.ui.theme.GrabbitColors

/** What the delete dialog is about; clearing is the same removal, worded differently. */
internal data class Removal(val jobs: List<DownloadJob>, val clearing: Boolean = false)

/** The questions a screen can ask about downloads. Screens set a field; [JobDialogs] asks. */
@Stable
class JobPrompts {
    internal var removal by mutableStateOf<Removal?>(null)
    var renaming by mutableStateOf<DownloadJob?>(null)
    var quality by mutableStateOf<DownloadJob?>(null)
    var qualitySelection by mutableStateOf<List<DownloadJob>?>(null)
    var settings by mutableStateOf<List<DownloadJob>?>(null)
    var details by mutableStateOf<DownloadJob?>(null)
    var sending by mutableStateOf<List<DownloadJob>?>(null)

    fun remove(jobs: List<DownloadJob>, clearing: Boolean = false) {
        removal = Removal(jobs, clearing)
    }
}

@Composable
fun rememberJobPrompts(): JobPrompts = remember { JobPrompts() }

@Composable
fun JobDialogs(
    prompts: JobPrompts,
    actions: JobActions,
    onDelete: (List<DownloadJob>, deleteFiles: Boolean) -> Unit,
    onRemoved: () -> Unit = {},
) {
    prompts.removal?.let { request ->
        RemoveDialog(
            request = request,
            onDismiss = { prompts.removal = null },
            onConfirm = { deleteFiles ->
                onDelete(request.jobs, deleteFiles)
                onRemoved()
                prompts.removal = null
            }
        )
    }

    prompts.renaming?.let { job ->
        RenameDialog(
            job = job,
            onDismiss = { prompts.renaming = null },
            onConfirm = {
                actions.rename(job, it)
                prompts.renaming = null
            }
        )
    }

    prompts.sending?.let { jobs -> SendToDialog(jobs, onDismiss = { prompts.sending = null }) }

    prompts.details?.let { job -> DetailsDialog(job, actions, onDismiss = { prompts.details = null }) }

    val qualityTargets = prompts.qualitySelection ?: prompts.quality?.let(::listOf)
    qualityTargets?.let { targets ->
        val again = prompts.qualitySelection == null && prompts.quality?.status == JobStatus.DONE
        val eligible = targets.count { DownloadManager.canRequestQualityChange(it) }
        val paused = targets.count { it.status == JobStatus.PAUSED && DownloadManager.canRequestQualityChange(it) }
        var quality by remember(targets) { mutableStateOf(targets.singleOrNull()?.maxHeight ?: Quality.BEST) }
        var copyPausedPartials by remember(targets) { mutableStateOf(false) }
        val close = {
            prompts.quality = null
            prompts.qualitySelection = null
        }
        Ask(
            if (again) "Download again" else "Change quality",
            yes = if (again) "Download" else "Apply",
            enabled = again || eligible > 0,
            onYes = {
                close()
                if (again) actions.redownloadWithQuality(targets.single(), quality)
                else actions.changeQueuedQuality(targets, quality, copyPausedPartials)
            },
            onClose = close
        ) {
            Text(
                when {
                    again -> "Pick a quality for the new copy. Your original file will be kept."
                    eligible == 0 -> "None of these downloads can change quality. Running jobs and direct video files are untouched."
                    else -> "$eligible of ${targets.size} selected can change quality. Unstarted downloads keep their queue position."
                }
            )
            if (!again && paused > 0) {
                TickRow(
                    "If a paused download already started, queue a new copy. Keep the original and its progress.",
                    copyPausedPartials,
                    { copyPausedPartials = it }
                )
            }
            if (again || eligible > 0) {
                Spacer(Modifier.height(12.dp))
                QualitySelector(quality = quality, onSelect = { quality = it })
            }
        }
    }

    prompts.settings?.let { targets ->
        val editable = targets.filter { DownloadManager.canChangeSegments(it) }
        val qualityEditable = editable.any { DownloadManager.canChangeQueuedQuality(it) }
        var connections by remember(targets) {
            mutableStateOf((targets.firstOrNull()?.segments ?: 8).coerceIn(1, DownloadManager.MAX_SEGMENTS))
        }
        var changeQuality by remember(targets) { mutableStateOf(false) }
        var quality by remember(targets) { mutableStateOf(targets.singleOrNull()?.maxHeight ?: Quality.BEST) }
        val close = { prompts.settings = null }
        Ask(
            "Edit download settings",
            yes = "Apply",
            enabled = editable.isNotEmpty(),
            onYes = {
                close()
                actions.editSettings(editable, connections, if (qualityEditable && changeQuality) quality else null)
            },
            onClose = close
        ) {
            if (editable.isEmpty()) {
                Text("None of these can change. Only queued or paused downloads that have not started can.")
            } else {
                Text("${editable.size} of ${targets.size} selected can change. Unstarted downloads keep their queue position.")
                FieldRow("Connections per file", inline = true) {
                    Stepper(connections, 1..DownloadManager.MAX_SEGMENTS, { connections = it }, "connections")
                }
                if (qualityEditable) {
                    TickRow("Change video quality", changeQuality, { changeQuality = it })
                    if (changeQuality) QualitySelector(quality = quality, onSelect = { quality = it })
                }
            }
        }
    }
}

/** Link, connections and the full error of one download. */
@Composable
private fun DetailsDialog(job: DownloadJob, actions: JobActions, onDismiss: () -> Unit) {
    val clipboard = LocalClipboardManager.current
    Ask(
        "Details",
        yes = "Copy link",
        onYes = {
            val link = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url
            actions.linkCopied(link)
            clipboard.setText(AnnotatedString(link))
            onDismiss()
        },
        onClose = onDismiss,
        no = "Close"
    ) {
        SelectionContainer {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(job.title, style = MaterialTheme.typography.titleMedium)
                Text(job.url, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
                Text(jobDetails(job))
                if (!job.error.isNullOrBlank()) Text(job.error, color = GrabbitColors.Danger)
            }
        }
    }
}

internal fun jobDetails(job: DownloadJob): String = buildList {
    add("${job.segments} ${if (job.segments == 1) "segment" else "segments"}")
    add(job.kind.name.lowercase().replaceFirstChar { it.uppercase() })
    job.maxHeight?.takeIf { it > 0 }?.let { add("max ${it}p") }
    if (job.speedBytesPerSec > 0 && job.status == JobStatus.RUNNING) {
        add("${Categories.formatBytes(job.speedBytesPerSec)}/s")
    }
}.joinToString(", ")

@Composable
private fun RemoveDialog(request: Removal, onDismiss: () -> Unit, onConfirm: (deleteFiles: Boolean) -> Unit) {
    var deleteFiles by remember { mutableStateOf(false) }
    val count = request.jobs.size
    val files = request.jobs.count { it.status == JobStatus.DONE && !it.filePath.isNullOrBlank() }
    val running = request.jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
    Ask(
        if (request.clearing) "Clear completed?" else if (count == 1) "Remove download?" else "Remove $count downloads?",
        yes = if (deleteFiles) "Delete" else "Remove",
        onYes = { onConfirm(deleteFiles) },
        onClose = onDismiss
    ) {
        Text(
            when {
                request.clearing -> "$count finished or cancelled entries leave the list."
                count == 1 -> request.jobs[0].title
                else -> "They leave the list."
            } + if (running) "\nDownloads still running are stopped." else ""
        )
        if (files > 0) {
            TickRow(
                if (files == 1) "Also delete the file" else "Also delete the $files files",
                deleteFiles,
                { deleteFiles = it },
                Modifier.padding(top = 8.dp)
            )
            if (deleteFiles) {
                Text(
                    "Deleted files cannot be recovered.",
                    color = GrabbitColors.Danger,
                    style = MaterialTheme.typography.titleSmall
                )
            }
        }
    }
}

@Composable
private fun RenameDialog(job: DownloadJob, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    val fileName = job.filePath.orEmpty().substringAfterLast('/')
    var name by remember { mutableStateOf(fileName.substringBeforeLast('.')) }
    val ending = if ('.' in fileName) "." + fileName.substringAfterLast('.') else null
    Ask(
        "Rename file",
        yes = "Rename",
        enabled = name.isNotBlank(),
        onYes = { onConfirm(name.trim()) },
        onClose = onDismiss
    ) {
        LineField(
            name, { name = it }, "New name", Modifier.fillMaxWidth(),
            trailing = ending?.let { { Text(it, style = MaterialTheme.typography.bodyLarge, color = GrabbitColors.Muted) } }
        )
    }
}
