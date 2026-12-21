package com.grabbit.android.ui.screens

import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import android.util.LruCache
import android.util.Size
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Archive
import androidx.compose.material.icons.filled.AudioFile
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.Description
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.InsertDriveFile
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Movie
import androidx.compose.material.icons.filled.OpenInNew
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.RadioButtonUnchecked
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Share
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Files
import com.grabbit.android.core.JobList
import com.grabbit.android.core.Progress
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.ui.theme.GlowProgress
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.glassPanel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class JobActions(
    val pause: (DownloadJob) -> Unit,
    val resume: (DownloadJob) -> Unit,
    val cancel: (DownloadJob) -> Unit,
    val open: (DownloadJob) -> Unit,
    val redownload: (DownloadJob) -> Unit,
    val changeQueuedQuality: (List<DownloadJob>, Int, Boolean) -> Unit,
    /** Connections per file and, when the Int is non-null, video quality for queued or paused jobs. */
    val editSettings: (List<DownloadJob>, Int, Int?) -> Unit,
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

private fun jobKindBadge(job: DownloadJob): String = when {
    job.maxHeight != null && job.maxHeight > 0 -> "${job.maxHeight}p"
    job.kind == JobKind.STREAM -> "HLS"
    job.kind == JobKind.FILE -> "Direct"
    job.kind == JobKind.WEBVIEW -> "Web"
    else -> "Video"
}

private fun jobMetaMetrics(job: DownloadJob): String {
    val parts = mutableListOf<String>()
    val size = job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
    val downloaded = job.downloadedBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
    val pct = job.progressPercent.toInt().coerceIn(0, 100)
    when (job.status) {
        JobStatus.RUNNING -> {
            parts += if (job.progressPercent > 0f) "$pct%" else "Starting…"
            if (job.speedBytesPerSec > 0) parts += "${Categories.formatBytes(job.speedBytesPerSec)}/s"
            when {
                downloaded != null && size != null -> parts += "$downloaded / $size"
                size != null -> parts += size
                downloaded != null -> parts += downloaded
            }
            Progress.timeLeft(job.downloadedBytes, job.totalBytes, job.speedBytesPerSec)?.let { parts += "ETA $it" }
        }
        JobStatus.PAUSED -> {
            if (job.progressPercent > 0f) parts += "$pct%"
            when {
                downloaded != null && size != null -> parts += "$downloaded / $size"
                size != null -> parts += size
            }
        }
        JobStatus.DONE -> {
            size?.let { parts += it }
        }
        JobStatus.QUEUED -> {
            size?.let { parts += it } ?: run { parts += "Waiting" }
        }
        JobStatus.FAILED, JobStatus.CANCELLED -> {
            if (job.progressPercent > 0f) parts += "$pct%"
            size?.let { parts += it }
        }
    }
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
    onEditSettings: () -> Unit,
    onDelete: () -> Unit,
    priorityRank: Int? = null,
    expanded: Boolean = false,
    onToggleExpand: (() -> Unit)? = null,
    onRemove: (() -> Unit)? = null
) {
    val statusColor = when (job.status) {
        JobStatus.DONE -> GrabbitColors.Success
        JobStatus.FAILED -> GrabbitColors.Danger
        JobStatus.PAUSED -> GrabbitColors.Warning
        JobStatus.RUNNING -> GrabbitColors.Accent
        JobStatus.QUEUED, JobStatus.CANCELLED -> GrabbitColors.Muted
    }
    val cardShape = RoundedCornerShape(12.dp)
    val cardFill = if (selected) GrabbitColors.AccentSoft.copy(alpha = 0.78f) else GrabbitColors.Glass
    val cardRim = if (selected) GrabbitColors.Accent else GrabbitColors.Edge
    val host = JobList.siteOf(job)
    val metrics = jobMetaMetrics(job)
    val showProgress = job.status == JobStatus.RUNNING ||
        (job.status == JobStatus.PAUSED && job.progressPercent > 0f) ||
        (job.status == JobStatus.FAILED && job.progressPercent > 0f) ||
        job.status == JobStatus.DONE
    val progressValue = if (job.status == JobStatus.DONE) 1f else (job.progressPercent / 100f).coerceIn(0f, 1f)
    val clipboard = LocalClipboardManager.current

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .glassPanel(shape = cardShape, fill = cardFill, rim = cardRim)
            .combinedClickable(
                onClick = {
                    when {
                        selecting -> onToggleSelected()
                        onToggleExpand != null -> onToggleExpand()
                        job.status == JobStatus.DONE -> actions.open(job)
                    }
                },
                onLongClick = onToggleSelected,
                onLongClickLabel = "Select"
            )
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            // Top row: optional multi-select checkbox, thumbnail, rank+status+title, menu
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                if (selecting) {
                    Icon(
                        imageVector = if (selected) Icons.Default.CheckCircle else Icons.Default.RadioButtonUnchecked,
                        contentDescription = if (selected) "Selected" else "Select",
                        tint = if (selected) GrabbitColors.Accent else GrabbitColors.Muted,
                        modifier = Modifier
                            .size(22.dp)
                            .clickable(onClick = onToggleSelected)
                    )
                }

                Thumbnail(job, selected && !selecting)

                Column(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        if (priorityRank != null && priorityRank > 0) {
                            PriorityBadge(rank = priorityRank)
                        }
                        StatusChip(status = job.status, color = statusColor)
                    }
                    Text(
                        text = job.title,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = GrabbitColors.Text,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        lineHeight = 18.sp
                    )
                }

                if (!selecting) {
                    JobMenu(job, actions, onShare, onRename, onDelete, onToggleSelected, onChooseQuality, onEditSettings)
                }
            }

            // Meta row: host + quality/kind + tabular metrics
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                if (host.isNotEmpty()) {
                    Text(
                        text = host,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Medium,
                        color = GrabbitColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
                MetaTag(label = jobKindBadge(job))
                if (metrics.isNotEmpty()) {
                    Spacer(modifier = Modifier.weight(1f))
                    Text(
                        text = metrics,
                        style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                        color = if (job.status == JobStatus.RUNNING) GrabbitColors.Accent else GrabbitColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }

            // Collapsed status/error hint
            if (!expanded && !job.error.isNullOrBlank()) {
                when {
                    job.status == JobStatus.FAILED -> Text(
                        text = job.error,
                        style = MaterialTheme.typography.labelSmall,
                        color = GrabbitColors.Danger,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                    job.status == JobStatus.RUNNING && job.kind == JobKind.WEBVIEW -> Text(
                        text = job.error,
                        style = MaterialTheme.typography.labelSmall,
                        color = GrabbitColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }

            // Progress bar (gold→cyan gradient for active downloads inside GlowProgress)
            if (showProgress) {
                GlowProgress(
                    progress = progressValue,
                    fill = if (job.status == JobStatus.RUNNING) GrabbitColors.Accent else statusColor,
                    track = GrabbitColors.Elevated,
                    active = job.status == JobStatus.RUNNING,
                    barHeight = if (job.status == JobStatus.DONE) 3.dp else 5.dp,
                    modifier = Modifier.fillMaxWidth()
                )
            }

            // Quick action row
            if (!selecting) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    when (job.status) {
                        JobStatus.RUNNING, JobStatus.QUEUED -> ActionPill(
                            icon = Icons.Default.Pause,
                            label = "Pause",
                            tint = GrabbitColors.Text,
                            background = GrabbitColors.Elevated,
                            onClick = { actions.pause(job) }
                        )
                        JobStatus.PAUSED -> ActionPill(
                            icon = Icons.Default.PlayArrow,
                            label = "Resume",
                            tint = GrabbitColors.Accent,
                            background = GrabbitColors.AccentSoft,
                            onClick = { actions.resume(job) }
                        )
                        JobStatus.FAILED, JobStatus.CANCELLED -> ActionPill(
                            icon = Icons.Default.Refresh,
                            label = "Retry",
                            tint = GrabbitColors.Accent,
                            background = GrabbitColors.AccentSoft,
                            onClick = { actions.resume(job) }
                        )
                        JobStatus.DONE -> {
                            ActionPill(
                                icon = Icons.Default.OpenInNew,
                                label = "Open",
                                tint = GrabbitColors.Text,
                                background = GrabbitColors.Elevated,
                                onClick = { actions.open(job) }
                            )
                            ActionPill(
                                icon = Icons.Default.Share,
                                label = "Share",
                                tint = GrabbitColors.Text,
                                background = GrabbitColors.Elevated,
                                onClick = onShare
                            )
                            if (DownloadManager.supportsQuality(job)) {
                                ActionPill(
                                    icon = Icons.Default.Refresh,
                                    label = "Quality",
                                    tint = GrabbitColors.Muted,
                                    background = GrabbitColors.Surface,
                                    onClick = onChooseQuality
                                )
                            }
                        }
                    }

                    Spacer(modifier = Modifier.weight(1f))

                    if (onRemove != null) {
                        Box(
                            modifier = Modifier
                                .size(30.dp)
                                .clip(RoundedCornerShape(8.dp))
                                .background(GrabbitColors.Surface)
                                .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(8.dp))
                                .clickable(onClick = onRemove),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(
                                imageVector = Icons.Default.DeleteOutline,
                                contentDescription = "Remove",
                                tint = GrabbitColors.Muted,
                                modifier = Modifier.size(16.dp)
                            )
                        }
                    }

                    if (onToggleExpand != null) {
                        Box(
                            modifier = Modifier
                                .size(30.dp)
                                .clip(RoundedCornerShape(8.dp))
                                .background(GrabbitColors.Surface)
                                .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(8.dp))
                                .clickable(onClick = onToggleExpand),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(
                                imageVector = if (expanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore,
                                contentDescription = if (expanded) "Collapse details" else "Expand details",
                                tint = GrabbitColors.Muted,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                    }
                }
            }

            // Expandable detail panel
            AnimatedVisibility(
                visible = expanded,
                enter = expandVertically() + fadeIn(),
                exit = shrinkVertically() + fadeOut()
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 2.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(1.dp)
                            .background(GrabbitColors.Edge)
                    )

                    // URL box (selectable + copy button)
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(GrabbitColors.Surface)
                            .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(8.dp))
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        SelectionContainer(modifier = Modifier.weight(1f)) {
                            Text(
                                text = job.url,
                                style = MaterialTheme.typography.labelSmall,
                                color = GrabbitColors.Muted,
                                maxLines = 3,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        IconButton(
                            onClick = {
                                val link = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url
                                actions.linkCopied(link)
                                clipboard.setText(AnnotatedString(link))
                            },
                            modifier = Modifier.size(28.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Default.ContentCopy,
                                contentDescription = "Copy URL",
                                tint = GrabbitColors.Muted,
                                modifier = Modifier.size(15.dp)
                            )
                        }
                    }

                    // Segment / pacing summary
                    val details = buildList {
                        add("${job.segments} ${if (job.segments == 1) "segment" else "segments"}")
                        add(job.kind.name.lowercase().replaceFirstChar { it.uppercase() })
                        job.maxHeight?.takeIf { it > 0 }?.let { add("Max ${it}p") }
                        if (job.speedBytesPerSec > 0 && job.status == JobStatus.RUNNING) {
                            add("${Categories.formatBytes(job.speedBytesPerSec)}/s")
                        }
                    }.joinToString(" · ")

                    Text(
                        text = details,
                        style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                        color = GrabbitColors.Muted
                    )

                    // Error box (danger tint + one-tap Retry for failed/cancelled)
                    if (!job.error.isNullOrBlank()) {
                        val isErrorState = job.status == JobStatus.FAILED || job.status == JobStatus.CANCELLED
                        val boxTint = if (isErrorState) GrabbitColors.Danger.copy(alpha = 0.14f) else GrabbitColors.Surface
                        val boxRim = if (isErrorState) GrabbitColors.Danger.copy(alpha = 0.4f) else GrabbitColors.Edge
                        val textTint = if (isErrorState) GrabbitColors.Danger else GrabbitColors.Muted
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(8.dp))
                                .background(boxTint)
                                .border(1.dp, boxRim, RoundedCornerShape(8.dp))
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                text = job.error,
                                style = MaterialTheme.typography.labelSmall,
                                color = textTint,
                                modifier = Modifier.weight(1f)
                            )
                            if (isErrorState) {
                                ActionPill(
                                    icon = Icons.Default.Refresh,
                                    label = "Retry",
                                    tint = GrabbitColors.AccentText,
                                    background = GrabbitColors.Accent,
                                    onClick = { actions.resume(job) }
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun PriorityBadge(rank: Int) {
    val isTop = rank == 1
    val bg = if (isTop) GrabbitColors.AccentSoft else GrabbitColors.Surface
    val rim = if (isTop) GrabbitColors.Accent.copy(alpha = 0.55f) else GrabbitColors.Edge
    val fg = if (isTop) GrabbitColors.Accent else GrabbitColors.Muted
    Row(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(bg)
            .border(1.dp, rim, RoundedCornerShape(6.dp))
            .padding(horizontal = 6.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = "#$rank",
            style = MaterialTheme.typography.labelSmall.copy(
                fontWeight = FontWeight.Bold,
                fontFeatureSettings = "tnum"
            ),
            color = fg,
            maxLines = 1
        )
    }
}

@Composable
private fun StatusChip(status: JobStatus, color: Color) {
    Surface(
        color = color.copy(alpha = 0.14f),
        shape = RoundedCornerShape(6.dp)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(5.dp)
        ) {
            Box(
                modifier = Modifier
                    .size(6.dp)
                    .clip(CircleShape)
                    .background(color)
            )
            Text(
                text = status.name.lowercase().replaceFirstChar { it.uppercase() },
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.SemiBold,
                color = color,
                maxLines = 1
            )
        }
    }
}

@Composable
private fun MetaTag(label: String) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(4.dp))
            .background(GrabbitColors.Surface)
            .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(4.dp))
            .padding(horizontal = 5.dp, vertical = 1.dp)
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = GrabbitColors.Muted,
            maxLines = 1
        )
    }
}

@Composable
private fun ActionPill(
    icon: ImageVector,
    label: String,
    tint: Color,
    background: Color,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier
            .height(30.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(background)
            .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(8.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        Icon(
            imageVector = icon,
            contentDescription = label,
            tint = tint,
            modifier = Modifier.size(15.dp)
        )
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold,
            color = tint,
            maxLines = 1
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
    onChooseQuality: () -> Unit,
    onEditSettings: () -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    val page = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url.takeIf { job.kind == JobKind.YTDLP }
    val active = job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED

    Box {
        IconButton(
            onClick = { expanded = true },
            modifier = Modifier.size(32.dp)
        ) {
            Icon(Icons.Default.MoreVert, contentDescription = "More", tint = GrabbitColors.Muted, modifier = Modifier.size(18.dp))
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
            if (DownloadManager.canChangeSegments(job) || DownloadManager.canRequestQualityChange(job)) {
                item("Edit download settings", onEditSettings)
            }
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
            .size(48.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(GrabbitColors.Surface)
            .border(1.dp, GrabbitColors.Edge, RoundedCornerShape(10.dp)),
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
                tint = GrabbitColors.Muted,
                modifier = Modifier.size(22.dp)
            )
        }
    }
}
