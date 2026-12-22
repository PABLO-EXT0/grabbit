package com.grabbit.android.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Quality
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.ui.theme.GrabbitColors
import kotlin.math.roundToInt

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
        AlertDialog(
            onDismissRequest = close,
            containerColor = GrabbitColors.Surface,
            title = { Text(if (again) "Download again" else "Change quality") },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    if (again) {
                        Text("Pick a quality for the new copy. Your original file will be kept.")
                    } else {
                        Text(
                            if (eligible == 0) "None of these downloads can change quality. Running jobs and direct video files are untouched."
                            else "$eligible of ${targets.size} selected can change quality. Unstarted downloads keep their queue position."
                        )
                        if (paused > 0) {
                            Row(
                                modifier = Modifier.clickable { copyPausedPartials = !copyPausedPartials },
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Checkbox(checked = copyPausedPartials, onCheckedChange = { copyPausedPartials = it })
                                Text("If a paused download already started, queue a new copy. Keep the original and its progress.")
                            }
                        }
                    }
                    if (again || eligible > 0) QualitySelector(quality = quality, onSelect = { quality = it })
                }
            },
            confirmButton = {
                TextButton(
                    enabled = again || eligible > 0,
                    onClick = {
                        close()
                        if (again) actions.redownloadWithQuality(targets.single(), quality)
                        else actions.changeQueuedQuality(targets, quality, copyPausedPartials)
                    }
                ) { Text(if (again) "Download" else "Apply") }
            },
            dismissButton = { TextButton(onClick = close) { Text("Cancel") } }
        )
    }

    prompts.settings?.let { targets ->
        val editable = targets.filter { DownloadManager.canChangeSegments(it) }
        val qualityEditable = editable.any { DownloadManager.canChangeQueuedQuality(it) }
        var connections by remember(targets) {
            mutableStateOf((targets.firstOrNull()?.segments ?: 8).coerceIn(1, DownloadManager.MAX_SEGMENTS).toFloat())
        }
        var changeQuality by remember(targets) { mutableStateOf(false) }
        var quality by remember(targets) { mutableStateOf(targets.singleOrNull()?.maxHeight ?: Quality.BEST) }
        val close = { prompts.settings = null }
        AlertDialog(
            onDismissRequest = close,
            containerColor = GrabbitColors.Surface,
            title = { Text("Edit download settings") },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    if (editable.isEmpty()) {
                        Text("None of these can change. Only queued or paused downloads that have not started can.")
                    } else {
                        Text("${editable.size} of ${targets.size} selected can change. Unstarted downloads keep their queue position.")
                        Text("Connections per file: ${connections.roundToInt()}")
                        Slider(
                            value = connections,
                            onValueChange = { connections = it },
                            valueRange = 1f..DownloadManager.MAX_SEGMENTS.toFloat(),
                            steps = DownloadManager.MAX_SEGMENTS - 2
                        )
                        if (qualityEditable) {
                            Row(
                                modifier = Modifier.clickable { changeQuality = !changeQuality },
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Checkbox(checked = changeQuality, onCheckedChange = { changeQuality = it })
                                Text("Change video quality")
                            }
                            if (changeQuality) QualitySelector(quality = quality, onSelect = { quality = it })
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(
                    enabled = editable.isNotEmpty(),
                    onClick = {
                        close()
                        actions.editSettings(
                            editable,
                            connections.roundToInt(),
                            if (qualityEditable && changeQuality) quality else null
                        )
                    }
                ) { Text("Apply") }
            },
            dismissButton = { TextButton(onClick = close) { Text("Cancel") } }
        )
    }
}

/** Link, connections and the full error of one download. */
@Composable
private fun DetailsDialog(job: DownloadJob, actions: JobActions, onDismiss: () -> Unit) {
    val clipboard = LocalClipboardManager.current
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = { Text("Details") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                SelectionContainer {
                    Text(job.url, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
                }
                Text(jobDetails(job), style = MaterialTheme.typography.bodyMedium)
                if (!job.error.isNullOrBlank()) {
                    SelectionContainer {
                        Text(job.error, style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Danger)
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
        dismissButton = {
            TextButton(onClick = {
                val link = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url
                actions.linkCopied(link)
                clipboard.setText(AnnotatedString(link))
                onDismiss()
            }) { Text("Copy link") }
        }
    )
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
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = {
            Text(if (request.clearing) "Clear completed?" else if (count == 1) "Remove download?" else "Remove $count downloads?")
        },
        text = {
            Column {
                Text(
                    when {
                        request.clearing -> "$count finished or cancelled entries leave the list."
                        count == 1 -> request.jobs[0].title
                        else -> "They leave the list."
                    } + if (running) "\nDownloads still running are stopped." else ""
                )
                if (files > 0) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { deleteFiles = !deleteFiles }
                    ) {
                        Checkbox(checked = deleteFiles, onCheckedChange = { deleteFiles = it })
                        Text(if (files == 1) "Also delete the file" else "Also delete the $files files")
                    }
                    if (deleteFiles) {
                        Text(
                            "Deleted files cannot be recovered.",
                            color = GrabbitColors.Danger,
                            style = MaterialTheme.typography.labelSmall
                        )
                    }
                }
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(deleteFiles) }) { Text(if (deleteFiles) "Delete" else "Remove") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun RenameDialog(job: DownloadJob, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    val fileName = job.filePath.orEmpty().substringAfterLast('/')
    var name by remember { mutableStateOf(fileName.substringBeforeLast('.')) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = { Text("Rename file") },
        text = {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("New name") },
                suffix = { if ('.' in fileName) Text("." + fileName.substringAfterLast('.')) },
                modifier = Modifier.fillMaxWidth()
            )
        },
        confirmButton = { Button(onClick = { onConfirm(name.trim()) }, enabled = name.isNotBlank()) { Text("Rename") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}
