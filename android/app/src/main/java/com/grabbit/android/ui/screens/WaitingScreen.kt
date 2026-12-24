package com.grabbit.android.ui.screens

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.WordButton
import com.grabbit.android.ui.river.siteName
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.inkFor
import java.util.Locale

/** Everything that has yet to run: held up ones first, then the queue in the order it starts in. */
internal fun waitingLine(jobs: List<DownloadJob>, siteOrder: List<String>, first: List<Long>): List<DownloadJob> {
    val held = jobs.filter { it.status == JobStatus.PAUSED || it.status == JobStatus.FAILED || it.status == JobStatus.CANCELLED }
        .sortedWith(compareBy({ it.status == JobStatus.CANCELLED }, { it.id }))
    return held + SiteQueueOps.queueOrder(jobs.filter { it.status == JobStatus.QUEUED }, siteOrder, first)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun WaitingScreen(
    jobs: List<DownloadJob>,
    siteOrder: List<String>,
    first: List<Long>,
    heldForWifi: Boolean,
    actions: JobActions,
    prompts: JobPrompts,
    onGoFirst: (Long) -> Unit,
    onRetryAllFailed: () -> Unit,
    onOpenList: () -> Unit,
    onSelectJob: (DownloadJob) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }
    // Running downloads renew the list many times a second; these rarely change.
    val still = jobs.filter { it.status != JobStatus.RUNNING && it.status != JobStatus.DONE }
    val line = remember(still, siteOrder, first) { waitingLine(still, siteOrder, first) }
    val shown = remember(line, query) {
        val needle = query.trim()
        if (needle.isEmpty()) line else line.filter { it.title.contains(needle, true) || JobList.siteOf(it).contains(needle, true) || it.url.contains(needle, true) }
    }
    val next = remember(line) { line.firstOrNull { it.status == JobStatus.QUEUED }?.id }
    val size = remember(line) { line.sumOf { (it.totalBytes - it.downloadedBytes).coerceAtLeast(0) } }
    val failed = remember(line) { line.count { it.status == JobStatus.FAILED } }

    LazyColumn(Modifier.fillMaxSize().background(GrabbitColors.Bg), contentPadding = PaddingValues(top = 10.dp, bottom = 24.dp)) {
        item(key = "head") {
            Column(Modifier.padding(horizontal = 16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "%,d waiting".format(Locale.US, line.size),
                        style = MaterialTheme.typography.titleLarge, color = GrabbitColors.Text, maxLines = 1,
                    )
                    if (size > 0) Text(
                        Categories.formatBytes(size), style = MaterialTheme.typography.titleMedium, color = GrabbitColors.Muted,
                        maxLines = 1, modifier = Modifier.padding(start = 10.dp),
                    )
                    Spacer(Modifier.weight(1f))
                    WordButton("All as a list", onOpenList)
                }
                if (heldForWifi) Text(
                    "Waiting for Wi-Fi. Turn off \"Wi-Fi only\" in Settings to download now.",
                    style = MaterialTheme.typography.labelMedium, color = GrabbitColors.Warning, modifier = Modifier.padding(vertical = 4.dp),
                )
                if (line.isNotEmpty()) {
                    LineField(query, { query = it }, "Search", Modifier.fillMaxWidth(), icon = Icons.Default.Search, clearable = true)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                        if (failed > 1) WordButton("Try all $failed again", onRetryAllFailed)
                        if (shown.size > 1) WordButton(if (query.isBlank()) "Remove all" else "Remove these ${shown.size}", { prompts.remove(shown) })
                    }
                }
                if (shown.isEmpty()) Text(
                    if (line.isEmpty()) "Nothing is waiting. New links line up here when enough others are running." else "Nothing here is called that.",
                    style = MaterialTheme.typography.headlineSmall, color = GrabbitColors.Text, modifier = Modifier.padding(top = 32.dp, end = 40.dp),
                )
            }
        }
        items(shown, key = { it.id }, contentType = { 0 }) { job ->
            WaitingRow(job, job.id == next, heldForWifi, actions, prompts, onGoFirst, onSelectJob)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun WaitingRow(
    job: DownloadJob, next: Boolean, heldForWifi: Boolean, actions: JobActions, prompts: JobPrompts,
    onGoFirst: (Long) -> Unit, onSelectJob: (DownloadJob) -> Unit,
) {
    val site = remember(job.url, job.pageUrl) { JobList.siteOf(job) }
    val ink = remember(site) { inkFor(site) }
    val queued = job.status == JobStatus.QUEUED
    JobMenu(job, actions, prompts, onSelect = { onSelectJob(job) }, onDetails = { prompts.details = job }) { open ->
        Row(
            Modifier
                .fillMaxWidth()
                .combinedClickable(onClickLabel = "More", onLongClick = { onSelectJob(job) }, onLongClickLabel = "Select", onClick = open)
                .heightIn(min = 62.dp)
                .padding(start = 16.dp, end = 4.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier.size(16.dp).then(
                    if (queued) Modifier.background(ink.full, CircleShape) else Modifier.border(3.5.dp, ink.full, CircleShape)
                )
            )
            Column(Modifier.weight(1f).padding(horizontal = 14.dp)) {
                Text(job.title, style = MaterialTheme.typography.titleSmall, color = GrabbitColors.Text, maxLines = 1, overflow = TextOverflow.Ellipsis)
                val failed = job.status == JobStatus.FAILED
                Text(
                    when {
                        failed -> job.error?.takeIf { it.isNotBlank() } ?: "It failed"
                        job.status == JobStatus.CANCELLED -> "${siteName(site)}, cancelled"
                        job.status == JobStatus.PAUSED -> if (job.progressPercent > 0) "${Words.percent(job)}%, paused" else "${siteName(site)}, paused"
                        else -> listOfNotNull(
                            siteName(site),
                            if (heldForWifi) null else job.error?.takeIf { it.isNotBlank() },
                            job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes),
                        ).joinToString(", ")
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = if (failed) GrabbitColors.Danger else GrabbitColors.Muted,
                    maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
            }
            when {
                !queued -> WordButton(if (job.status == JobStatus.PAUSED) "Resume" else "Try again", { actions.resume(job) })
                next -> Text("Next", style = MaterialTheme.typography.labelLarge, color = GrabbitColors.Muted, modifier = Modifier.padding(horizontal = 8.dp))
                else -> WordButton("Go first", { onGoFirst(job.id) })
            }
            Spacer(Modifier.width(2.dp))
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { prompts.remove(listOf(job)) },
            ) { Icon(Icons.Default.Close, contentDescription = "Remove ${job.title}", tint = GrabbitColors.Text, modifier = Modifier.size(20.dp)) }
        }
    }
}
