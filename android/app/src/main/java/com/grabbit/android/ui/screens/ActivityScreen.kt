package com.grabbit.android.ui.screens

import android.os.Environment
import android.os.StatFs
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.HostPacer
import com.grabbit.android.core.Pacing
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.inkFor
import kotlinx.coroutines.delay

private data class HostSummary(
    val host: String,
    val rank: Int?,
    val running: Int,
    val queued: Int,
    val paused: Int,
    val failed: Int,
    val speedBytesPerSec: Long
)

private val AT_ONCE = listOf<Pair<Int?, String>>(null to "Auto", 1 to "1", 2 to "2", 3 to "3")

/** Ms until a site that pushed back may be asked again, null while it is fine. Read only. */
private fun pacerWaitMs(host: String, pacer: HostPacer = Pacing.shared): Long? =
    if (pacer.widened(host)) pacer.waitMs(host) else null

@Composable
fun ActivityScreen(
    jobs: List<DownloadJob>,
    siteOrder: List<String> = emptyList(),
    siteConcurrency: Map<String, Int> = emptyMap(),
    onSetSiteConcurrency: (String, Int?) -> Unit = { _, _ -> },
    cookieStatus: String = "",
    heldForWifi: Boolean = false,
    onResumeOnlySite: (String) -> Unit = {},
    onPauseExceptSite: (String) -> Unit = {},
    onRetryAllFailed: () -> Unit = {},
    siteWaitMs: (String) -> Long? = { pacerWaitMs(it) }
) {
    val runningJobs = remember(jobs) { jobs.filter { it.status == JobStatus.RUNNING } }
    val queuedCount = remember(jobs) { jobs.count { it.status == JobStatus.QUEUED } }
    val pausedCount = remember(jobs) { jobs.count { it.status == JobStatus.PAUSED } }
    val failedCount = remember(jobs) { jobs.count { it.status == JobStatus.FAILED } }
    val totalSpeed = remember(runningJobs) { runningJobs.sumOf { it.speedBytesPerSec.coerceAtLeast(0L) } }

    val freeBytes = remember {
        runCatching {
            StatFs(Environment.getExternalStorageDirectory().path).availableBytes
        }.getOrNull()?.takeIf { it > 0L }
    }

    val normalizedOrder = remember(siteOrder) {
        siteOrder.map { SiteQueueOps.normalizeSiteHost(it) }.filter { it.isNotEmpty() }.distinct()
    }

    val hostSummaries = remember(jobs, normalizedOrder) {
        val relevant = jobs.filter {
            it.status == JobStatus.RUNNING ||
                it.status == JobStatus.QUEUED ||
                it.status == JobStatus.PAUSED ||
                it.status == JobStatus.FAILED
        }
        relevant
            .groupBy { job ->
                SiteQueueOps.normalizeSiteHost(job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url)
                    .ifBlank { "unknown" }
            }
            .map { (host, list) ->
                val rankIndex = normalizedOrder.indexOf(host)
                HostSummary(
                    host = host,
                    rank = if (rankIndex >= 0) rankIndex + 1 else null,
                    running = list.count { it.status == JobStatus.RUNNING },
                    queued = list.count { it.status == JobStatus.QUEUED },
                    paused = list.count { it.status == JobStatus.PAUSED },
                    failed = list.count { it.status == JobStatus.FAILED },
                    speedBytesPerSec = list
                        .filter { it.status == JobStatus.RUNNING }
                        .sumOf { it.speedBytesPerSec.coerceAtLeast(0L) }
                )
            }
            .sortedWith(compareBy({ SiteQueueOps.siteRank(it.host, normalizedOrder) }, { it.host }))
    }

    val recentEvents = remember(jobs) {
        jobs.sortedWith(
            compareBy<DownloadJob> {
                when (it.status) {
                    JobStatus.RUNNING -> 0
                    JobStatus.FAILED -> 1
                    JobStatus.QUEUED -> 2
                    JobStatus.PAUSED -> 3
                    JobStatus.DONE -> 4
                    JobStatus.CANCELLED -> 5
                }
            }.thenByDescending { it.createdAt }
        ).take(25)
    }

    // A site's wait counts down once a second while something is queued or running.
    var tick by remember { mutableIntStateOf(0) }
    val live = queuedCount > 0 || runningJobs.isNotEmpty()
    LaunchedEffect(live) {
        while (live) {
            delay(1_000)
            tick++
        }
    }

    val summary = listOfNotNull(
        countsLine(runningJobs.size, queuedCount, pausedCount, failedCount).ifEmpty { "Nothing going on" },
        "${Categories.formatBytes(totalSpeed)}/s".takeIf { totalSpeed > 0L },
        freeBytes?.let { "${Categories.formatBytes(it)} free" }
    ).joinToString(", ")

    BigPage {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp)
        ) {
            item(key = "head") {
                Column {
                    PageTitle("Sites", summary, Modifier.padding(top = 12.dp, bottom = 16.dp))
                    if (heldForWifi) {
                        Text(
                            "Waiting for Wi-Fi before downloading.",
                            style = MaterialTheme.typography.bodyLarge,
                            color = GrabbitColors.Warning,
                            modifier = Modifier.padding(bottom = 12.dp)
                        )
                    }
                    if (failedCount > 0) {
                        FlatButton(
                            "Retry ${plural(failedCount, "failed download")}",
                            onClick = onRetryAllFailed,
                            main = true,
                            modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp)
                        )
                    }
                    if (hostSummaries.isEmpty()) {
                        Text(
                            "No site has anything running, waiting or failed.",
                            style = MaterialTheme.typography.bodyLarge,
                            color = GrabbitColors.Muted
                        )
                    }
                }
            }
            items(hostSummaries, key = { "site-${it.host}" }) { site ->
                val busy = remember(tick, jobs) { busyLine(siteWaitMs(site.host)) }
                SiteBlock(
                    summary = site,
                    busy = busy,
                    limit = siteConcurrency[site.host],
                    onLimit = { onSetSiteConcurrency(site.host, it) },
                    onOnly = { onResumeOnlySite(site.host) },
                    onPauseOthers = { onPauseExceptSite(site.host) }
                )
            }

            item(key = "events-header") { SectionTitle("What happened") }
            if (recentEvents.isEmpty()) {
                item(key = "events-empty") {
                    Text(
                        "Downloads and problems show up here.",
                        style = MaterialTheme.typography.bodyLarge,
                        color = GrabbitColors.Muted
                    )
                }
            } else {
                items(recentEvents, key = { "ev-${it.id}" }) { EventRow(it) }
            }

            item(key = "cookies") {
                Column {
                    SectionTitle("Sign-in file")
                    Text(cookieStatus.ifBlank { "No sign-in cookies saved." }, style = MaterialTheme.typography.bodyLarge)
                    Text(
                        "Add or remove cookies.txt in Settings.",
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted
                    )
                }
            }
        }
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.headlineSmall,
        modifier = Modifier.fillMaxWidth().padding(top = 32.dp, bottom = 12.dp).semantics { heading() }
    )
}

@Composable
private fun SiteBlock(
    summary: HostSummary,
    busy: String?,
    limit: Int?,
    onLimit: (Int?) -> Unit,
    onOnly: () -> Unit,
    onPauseOthers: () -> Unit
) {
    Column(Modifier.fillMaxWidth().padding(vertical = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            SiteDrop(summary.host, 30.dp, Modifier.padding(top = 3.dp))
        Column(Modifier.weight(1f)) {
            Text(
                summary.host,
                // A long name takes the smaller size so it does not break mid-word on a narrow phone.
                style = if (summary.host.length > 15) MaterialTheme.typography.headlineSmall
                else MaterialTheme.typography.headlineMedium,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis
            )
            val counts = listOfNotNull(
                countsLine(summary.running, summary.queued, summary.paused, summary.failed),
                "${Categories.formatBytes(summary.speedBytesPerSec)}/s".takeIf { summary.speedBytesPerSec > 0L },
                summary.rank?.let { "number $it in line" }
            ).joinToString(", ")
            Text(counts, style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Muted)
            if (busy != null) Text(busy, style = MaterialTheme.typography.titleSmall, color = GrabbitColors.Warning)
        }
        }
        Row {
            Text(
                "At once",
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(top = 14.dp, end = 12.dp)
            )
            // A limit set elsewhere that is not one of these simply shows none as chosen.
            Segmented(AT_ONCE, limit, onLimit)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FlatButton("Only this one", onClick = onOnly, modifier = Modifier.weight(1f))
            FlatButton("Pause the others", onClick = onPauseOthers, modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun EventRow(job: DownloadJob) {
    val host = remember(job.url, job.pageUrl) {
        SiteQueueOps.normalizeSiteHost(job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url)
            .ifBlank { "direct" }
    }
    val speed = if (job.speedBytesPerSec > 0L) ", ${Categories.formatBytes(job.speedBytesPerSec)}/s" else ""
    val status = when (job.status) {
        JobStatus.RUNNING -> "${job.progressPercent.toInt()}%$speed"
        JobStatus.FAILED -> job.error?.takeIf { it.isNotBlank() } ?: "Failed"
        JobStatus.DONE -> if (job.totalBytes > 0L) "Saved, ${Categories.formatBytes(job.totalBytes)}" else "Saved"
        JobStatus.PAUSED -> "Paused at ${job.progressPercent.toInt()}%"
        JobStatus.QUEUED -> "Waiting"
        JobStatus.CANCELLED -> "Cancelled"
    }
    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
    SiteDrop(host, 14.dp, Modifier.padding(top = 3.dp), hollow = job.status == JobStatus.PAUSED || job.status == JobStatus.FAILED)
    Column(Modifier.weight(1f)) {
        Text(
            job.title.ifBlank { job.url },
            style = MaterialTheme.typography.titleSmall,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis
        )
        Text(
            "$status, $host",
            style = MaterialTheme.typography.bodySmall,
            color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Muted,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis
        )
    }
    }
}

/** A drop of the site's ink; an empty ring where nothing flows. */
@Composable
private fun SiteDrop(host: String, across: Dp, modifier: Modifier = Modifier, hollow: Boolean = false) {
    val color = remember(host) { inkFor(host) }.full
    Box(
        modifier.size(across).clip(CircleShape)
            .then(if (hollow) Modifier.border(3.dp, color, CircleShape) else Modifier.background(color))
    )
}
