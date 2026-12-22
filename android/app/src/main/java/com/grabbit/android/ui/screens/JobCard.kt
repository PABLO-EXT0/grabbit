package com.grabbit.android.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckBox
import androidx.compose.material.icons.filled.CheckBoxOutlineBlank
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.PaperItem
import com.grabbit.android.ui.common.PaperMenu
import com.grabbit.android.ui.stage.JobPicture
import com.grabbit.android.ui.stage.Tiles
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.GrabbitColors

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
    val rename: (DownloadJob, String) -> Unit,
    val share: (List<DownloadJob>) -> Unit = {}
)

/** The one action that fits a download's state. */
internal data class MainAction(val label: String, val icon: ImageVector, val run: () -> Unit)

internal fun mainAction(job: DownloadJob, actions: JobActions): MainAction = when (job.status) {
    JobStatus.RUNNING, JobStatus.QUEUED -> MainAction("Pause", Icons.Default.Pause) { actions.pause(job) }
    JobStatus.PAUSED -> MainAction("Resume", Icons.Default.PlayArrow) { actions.resume(job) }
    JobStatus.FAILED, JobStatus.CANCELLED -> MainAction("Try again", Icons.Default.Refresh) { actions.resume(job) }
    JobStatus.DONE -> MainAction("Open", Icons.Default.PlayArrow) { actions.open(job) }
}

/** A flat row of the list: picture, title, one line of facts, the main action and the menu. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun JobCard(
    job: DownloadJob,
    actions: JobActions,
    prompts: JobPrompts,
    selecting: Boolean,
    selected: Boolean,
    onToggleSelected: () -> Unit,
    priorityRank: Int? = null,
    expanded: Boolean = false,
    onToggleExpand: () -> Unit = {},
    heldForWifi: Boolean = false
) {
    val clipboard = LocalClipboardManager.current
    Column(
        Modifier
            .fillMaxWidth()
            .background(if (selected) GrabbitColors.Elevated else Color.Transparent)
            .combinedClickable(
                onClick = { if (selecting) onToggleSelected() else onToggleExpand() },
                onLongClick = onToggleSelected,
                onLongClickLabel = "Select"
            )
    ) {
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp, bottom = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            if (selecting) {
                Icon(
                    if (selected) Icons.Default.CheckBox else Icons.Default.CheckBoxOutlineBlank,
                    contentDescription = if (selected) "Selected" else "Select",
                    tint = if (selected) GrabbitColors.Accent else GrabbitColors.Muted,
                    modifier = Modifier.size(24.dp)
                )
            }
            Box(Modifier.size(width = 112.dp, height = 63.dp)) {
                JobPicture(
                    job,
                    Tiles.filled(job, emptyList()),
                    Modifier.size(width = 112.dp, height = 63.dp),
                    grey = job.status == JobStatus.PAUSED
                )
                if (job.status != JobStatus.DONE && job.progressPercent > 0f) {
                    Box(Modifier.align(Alignment.BottomStart).fillMaxWidth().height(4.dp).background(Color(0xB30B090E))) {
                        Box(
                            Modifier
                                .fillMaxHeight()
                                .fillMaxWidth((job.progressPercent / 100f).coerceIn(0f, 1f))
                                .background(GrabbitColors.Accent)
                        )
                    }
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    job.title,
                    style = MaterialTheme.typography.titleSmall,
                    color = GrabbitColors.Text,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    Words.unbroken(Words.row(job, heldForWifi, priorityRank)),
                    style = MaterialTheme.typography.bodySmall,
                    color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Muted,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
                val error = job.error?.takeIf {
                    it.isNotBlank() && !expanded &&
                        (job.status == JobStatus.FAILED || (job.status == JobStatus.RUNNING && job.kind == JobKind.WEBVIEW))
                }
                if (error != null) {
                    Text(
                        error,
                        style = MaterialTheme.typography.bodySmall,
                        color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
            if (!selecting) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    JobMenu(job, actions, prompts, onSelect = onToggleSelected) { open ->
                        IconButton(onClick = open) {
                            Icon(Icons.Default.MoreVert, contentDescription = "More", tint = GrabbitColors.Muted)
                        }
                    }
                    val main = mainAction(job, actions)
                    IconButton(onClick = main.run) {
                        Icon(main.icon, contentDescription = main.label, tint = GrabbitColors.Text)
                    }
                }
            }
        }

        AnimatedVisibility(visible = expanded && !selecting) {
            Column(
                Modifier.fillMaxWidth().background(GrabbitColors.Surface).padding(horizontal = 16.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    SelectionContainer(Modifier.weight(1f)) {
                        Text(
                            job.url,
                            style = MaterialTheme.typography.bodySmall,
                            color = GrabbitColors.Muted,
                            maxLines = 3,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                    IconButton(onClick = {
                        val link = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url
                        actions.linkCopied(link)
                        clipboard.setText(AnnotatedString(link))
                    }) {
                        Icon(Icons.Default.ContentCopy, contentDescription = "Copy URL", tint = GrabbitColors.Text)
                    }
                }
                Text(jobDetails(job), style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
                val failed = job.status == JobStatus.FAILED || job.status == JobStatus.CANCELLED
                if (!job.error.isNullOrBlank()) {
                    Text(
                        job.error,
                        style = MaterialTheme.typography.bodySmall,
                        color = if (failed) GrabbitColors.Danger else GrabbitColors.Muted
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    val main = mainAction(job, actions)
                    FlatButton(main.label, main.run, icon = main.icon)
                    if (job.status == JobStatus.DONE) {
                        FlatButton("Share", { actions.share(listOf(job)) })
                        if (DownloadManager.supportsQuality(job)) FlatButton("Quality", { prompts.quality = job })
                    }
                }
            }
        }
    }
}

/** Everything that can be done with one download. [onDetails] is shown only where rows have no details of their own. */
@Composable
internal fun JobMenu(
    job: DownloadJob,
    actions: JobActions,
    prompts: JobPrompts,
    onSelect: () -> Unit,
    onDetails: (() -> Unit)? = null,
    open: Boolean? = null,
    onOpenChange: (Boolean) -> Unit = {},
    anchor: @Composable (open: () -> Unit) -> Unit
) {
    var own by remember { mutableStateOf(false) }
    val expanded = open ?: own
    val set = { value: Boolean -> own = value; onOpenChange(value) }
    val clipboard = LocalClipboardManager.current
    val page = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url.takeIf { job.kind == JobKind.YTDLP }
    val active = job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED

    Box {
        anchor { set(true) }
        PaperMenu(expanded, { set(false) }) {
            @Composable
            fun item(label: String, onClick: () -> Unit) = PaperItem(label) {
                set(false)
                onClick()
            }
            if (job.status == JobStatus.DONE) {
                item("Open") { actions.open(job) }
                item("Share") { actions.share(listOf(job)) }
                item("Rename") { prompts.renaming = job }
            }
            if (active || job.status == JobStatus.PAUSED) item("Cancel download") { actions.cancel(job) }
            if (DownloadManager.canChangeSegments(job) || DownloadManager.canRequestQualityChange(job)) {
                item("Edit download settings") { prompts.settings = listOf(job) }
            }
            if (DownloadManager.canRequestQualityChange(job)) item("Change quality") { prompts.quality = job }
            if (!active) item("Download again") {
                if (job.status == JobStatus.DONE && DownloadManager.supportsQuality(job)) prompts.quality = job
                else actions.redownload(job)
            }
            item("Copy link") {
                val link = page ?: job.url
                actions.linkCopied(link)
                clipboard.setText(AnnotatedString(link))
            }
            if (page != null) item("Open source page") { actions.openPage(page) }
            if (onDetails != null) item("Details", onDetails)
            item("Select", onSelect)
            item("Delete…") { prompts.remove(listOf(job)) }
        }
    }
}
