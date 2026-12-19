package com.grabbit.android.ui.screens

import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import android.util.LruCache
import android.util.Size
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Archive
import androidx.compose.material.icons.filled.AudioFile
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Description
import androidx.compose.material.icons.filled.InsertDriveFile
import androidx.compose.material.icons.filled.Movie
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Files
import com.grabbit.android.core.JobList
import com.grabbit.android.core.Progress
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.theme.GlowProgress
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.service.DownloadManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class JobActions(
    val pause: (DownloadJob) -> Unit,
    val resume: (DownloadJob) -> Unit,
    val cancel: (DownloadJob) -> Unit,
    val open: (DownloadJob) -> Unit,
    val redownload: (DownloadJob) -> Unit,
    val changeQueuedQuality: (List<DownloadJob>, Int, Boolean) -> Unit,
    val redownloadWithQuality: (DownloadJob, Int) -> Unit,
    val linkCopied: (String) -> Unit,
    val openPage: (String) -> Unit,
    val rename: (DownloadJob, String) -> Unit
)

/** The one line under a title: state, progress or size, and where it came from. */
internal fun jobSummary(job: DownloadJob): String {
    val parts = mutableListOf<String>()
    val size = job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
    val sofar = if (job.downloadedBytes > 0 && size != null) "${Categories.formatBytes(job.downloadedBytes)} of $size" else size
    val percent = "${job.progressPercent.toInt()}%"
    when (job.status) {
        JobStatus.RUNNING -> {
            parts += if (job.progressPercent > 0f) percent else "Starting…"
            sofar?.let { parts += it }
            if (job.speedBytesPerSec > 0) parts += "${Categories.formatBytes(job.speedBytesPerSec)}/s"
            Progress.timeLeft(job.downloadedBytes, job.totalBytes, job.speedBytesPerSec)?.let { parts += it }
        }
        JobStatus.PAUSED -> {
            parts += "Paused"
            if (job.progressPercent > 0f) parts += percent
            sofar?.let { parts += it }
        }
        else -> {
            parts += job.status.name.lowercase().replaceFirstChar { it.uppercase() }
            if (job.status == JobStatus.DONE) size?.let { parts += it }
        }
    }
    if (job.status != JobStatus.RUNNING) JobList.siteOf(job).takeIf { it.isNotEmpty() }?.let { parts += it }
    return parts.joinToString(" · ")
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun JobCard(
    job: DownloadJob,
    actions: JobActions,
    selecting: Boolean,
    selected: Boolean,
    onToggleSelected: () -> Unit,
    onShare: () -> Unit,
    onRename: () -> Unit,
    onChooseQuality: () -> Unit,
    onDelete: () -> Unit
) {
    val statusColor = when (job.status) {
        JobStatus.DONE -> GrabbitColors.Success
        JobStatus.FAILED -> GrabbitColors.Danger
        JobStatus.PAUSED -> GrabbitColors.Warning
        JobStatus.RUNNING -> GrabbitColors.Accent
        JobStatus.QUEUED, JobStatus.CANCELLED -> GrabbitColors.Muted
    }

    Card(
        shape = RoundedCornerShape(6.dp),
        colors = CardDefaults.cardColors(containerColor = if (selected) GrabbitColors.AccentSoft else GrabbitColors.Glass),
        border = BorderStroke(1.dp, if (selected) GrabbitColors.Accent else GrabbitColors.Edge),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier
                .combinedClickable(
                    onClick = {
                        if (selecting) onToggleSelected()
                        else if (job.status == JobStatus.DONE) actions.open(job)
                    },
                    onLongClick = onToggleSelected,
                    onLongClickLabel = "Select"
                )
                .padding(start = 8.dp, top = 4.dp, bottom = 4.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Thumbnail(job, selected)
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = job.title,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.Medium,
                        color = GrabbitColors.Text,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        StatusChip(job.status, statusColor)
                        Text(
                            text = jobSummary(job),
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f)
                        )
                    }
                    if (job.status == JobStatus.RUNNING && job.kind == JobKind.WEBVIEW && !job.error.isNullOrBlank()) {
                        Text(
                            text = job.error,
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                    if (job.status == JobStatus.FAILED && !job.error.isNullOrBlank()) {
                        Text(
                            text = job.error,
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Danger,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
                if (!selecting) {
                    Row {
                        when (job.status) {
                            JobStatus.RUNNING, JobStatus.QUEUED -> IconButton(onClick = { actions.pause(job) }) {
                                Icon(Icons.Default.Pause, contentDescription = "Pause", tint = GrabbitColors.Text)
                            }
                            JobStatus.PAUSED, JobStatus.FAILED, JobStatus.CANCELLED ->
                                IconButton(onClick = { actions.resume(job) }) {
                                    Icon(
                                        if (job.status == JobStatus.FAILED) Icons.Default.Refresh else Icons.Default.PlayArrow,
                                        contentDescription = if (job.status == JobStatus.FAILED) "Retry" else "Resume",
                                        tint = GrabbitColors.Accent
                                    )
                                }
                            JobStatus.DONE -> {}
                        }
                        JobMenu(job, actions, onShare, onRename, onDelete, onToggleSelected, onChooseQuality)
                    }
                }
            }

            if (job.status == JobStatus.RUNNING || (job.status == JobStatus.PAUSED && job.progressPercent > 0f)) {
                GlowProgress(
                    progress = job.progressPercent / 100f,
                    fill = if (job.status == JobStatus.RUNNING) GrabbitColors.Accent else statusColor,
                    track = GrabbitColors.Elevated,
                    active = job.status == JobStatus.RUNNING,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 4.dp, end = 8.dp)
                )
            }
        }
    }
}

@Composable
private fun StatusChip(status: JobStatus, color: Color) {
    Surface(color = color.copy(alpha = 0.16f), shape = RoundedCornerShape(4.dp)) {
        Text(
            text = status.name.lowercase().replaceFirstChar { it.uppercase() },
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold,
            color = color,
            maxLines = 1,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 1.dp)
        )
    }
}

@Composable
private fun JobMenu(
    job: DownloadJob,
    actions: JobActions,
    onShare: () -> Unit,
    onRename: () -> Unit,
    onDelete: () -> Unit,
    onSelect: () -> Unit,
    onChooseQuality: () -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    val page = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url.takeIf { job.kind == JobKind.YTDLP }
    val active = job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED

    Box {
        IconButton(onClick = { expanded = true }) {
            Icon(Icons.Default.MoreVert, contentDescription = "More", tint = GrabbitColors.Muted)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            @Composable
            fun item(label: String, onClick: () -> Unit) = DropdownMenuItem(
                text = { Text(label) },
                onClick = {
                    expanded = false
                    onClick()
                }
            )
            if (job.status == JobStatus.DONE) {
                item("Open") { actions.open(job) }
                item("Share", onShare)
                item("Rename", onRename)
            }
            if (active || job.status == JobStatus.PAUSED) item("Cancel download") { actions.cancel(job) }
            if (DownloadManager.canRequestQualityChange(job)) item("Change quality", onChooseQuality)
            if (!active) item("Download again") {
                if (job.status == JobStatus.DONE && DownloadManager.supportsQuality(job)) onChooseQuality()
                else actions.redownload(job)
            }
            item("Copy link") {
                val link = page ?: job.url
                actions.linkCopied(link)
                clipboard.setText(AnnotatedString(link))
            }
            if (page != null) item("Open source page") { actions.openPage(page) }
            item("Select", onSelect)
            item("Delete…", onDelete)
        }
    }
}

private val thumbnails = LruCache<String, Bitmap>(80)

private fun loadThumbnail(context: Context, path: String): Bitmap? {
    thumbnails.get(path)?.let { return it }
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
    val uri = Files.find(context, path) ?: return null
    return runCatching { context.contentResolver.loadThumbnail(uri, Size(192, 192), null) }
        .getOrNull()?.also { thumbnails.put(path, it) }
}

@Composable
private fun Thumbnail(job: DownloadJob, selected: Boolean) {
    val context = LocalContext.current
    val category = JobList.categoryOf(job)
    val path = job.filePath?.takeIf { job.status == JobStatus.DONE }
    val image by produceState<Bitmap?>(initialValue = path?.let { thumbnails.get(it) }, path) {
        value = path?.let { withContext(Dispatchers.IO) { loadThumbnail(context, it) } }
    }
    Box(
        modifier = Modifier
            .size(52.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(GrabbitColors.Bg),
        contentAlignment = Alignment.Center
    ) {
        val bitmap = image
        when {
            selected -> Icon(Icons.Default.CheckCircle, contentDescription = "Selected", tint = GrabbitColors.Accent)
            bitmap != null -> Image(
                bitmap.asImageBitmap(),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize()
            )
            else -> Icon(
                when (category) {
                    "Video" -> Icons.Default.Movie
                    "Audio" -> Icons.Default.AudioFile
                    "Archives" -> Icons.Default.Archive
                    "Documents" -> Icons.Default.Description
                    else -> Icons.Default.InsertDriveFile
                },
                contentDescription = category,
                tint = GrabbitColors.Muted
            )
        }
    }
}
