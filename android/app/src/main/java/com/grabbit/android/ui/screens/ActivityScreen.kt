package com.grabbit.android.ui.screens

import android.os.Environment
import android.os.StatFs
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Cookie
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Schedule
import androidx.compose.material.icons.filled.Speed
import androidx.compose.material.icons.filled.Storage
import androidx.compose.material.icons.filled.WifiOff
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.Categories
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.glassPanel

private data class HostSummary(
    val host: String,
    val rank: Int?,
    val running: Int,
    val queued: Int,
    val paused: Int,
    val failed: Int,
    val speedBytesPerSec: Long
)

@OptIn(ExperimentalMaterial3Api::class)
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
    onRetryAllFailed: () -> Unit = {}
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

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Color.Transparent,
                    titleContentColor = GrabbitColors.Text
                ),
                title = { Text("Activity", fontWeight = FontWeight.Bold) },
                actions = {
                    if (heldForWifi) {
                        Surface(
                            modifier = Modifier.padding(end = 12.dp),
                            shape = RoundedCornerShape(999.dp),
                            color = GrabbitColors.Warning.copy(alpha = 0.16f),
                            border = BorderStroke(1.dp, GrabbitColors.Warning.copy(alpha = 0.4f))
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(4.dp)
                            ) {
                                Icon(
                                    Icons.Default.WifiOff,
                                    contentDescription = null,
                                    tint = GrabbitColors.Warning,
                                    modifier = Modifier.size(14.dp)
                                )
                                Text(
                                    "Wi-Fi hold",
                                    color = GrabbitColors.Warning,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.SemiBold
                                )
                            }
                        }
                    }
                }
            )
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item(key = "kpi-grid") {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        KpiCard(
                            modifier = Modifier.weight(1f),
                            icon = Icons.Default.Speed,
                            label = "Active speed",
                            value = if (totalSpeed > 0L) "${Categories.formatBytes(totalSpeed)}/s" else "0 B/s",
                            subtitle = "${runningJobs.size} running",
                            accent = if (runningJobs.isNotEmpty()) GrabbitColors.Accent else GrabbitColors.Muted
                        )
                        KpiCard(
                            modifier = Modifier.weight(1f),
                            icon = Icons.Default.Schedule,
                            label = "Queued / Paused",
                            value = "$queuedCount / $pausedCount",
                            subtitle = "${queuedCount + pausedCount} waiting",
                            accent = if (queuedCount > 0) GrabbitColors.Warning else GrabbitColors.Muted
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        KpiCard(
                            modifier = Modifier
                                .weight(1f)
                                .then(
                                    if (failedCount > 0) Modifier.clickable(onClick = onRetryAllFailed)
                                    else Modifier
                                ),
                            icon = if (failedCount > 0) Icons.Default.ErrorOutline else Icons.Default.CheckCircle,
                            label = "Failed / Alerts",
                            value = failedCount.toString(),
                            subtitle = if (failedCount > 0) "Tap to retry all" else "All clear",
                            accent = if (failedCount > 0) GrabbitColors.Danger else GrabbitColors.Success
                        )
                        KpiCard(
                            modifier = Modifier.weight(1f),
                            icon = Icons.Default.Storage,
                            label = "Free storage",
                            value = freeBytes?.let { Categories.formatBytes(it) } ?: "—",
                            subtitle = "On device",
                            accent = GrabbitColors.Text
                        )
                    }
                }
            }

            item(key = "cookie-status") {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .glassPanel(RoundedCornerShape(14.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Icon(
                        Icons.Default.Cookie,
                        contentDescription = null,
                        tint = GrabbitColors.Accent,
                        modifier = Modifier.size(18.dp)
                    )
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            "cookies.txt",
                            style = MaterialTheme.typography.labelLarge,
                            color = GrabbitColors.Text,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text(
                            cookieStatus.ifBlank { "No sign-in cookies saved." },
                            style = MaterialTheme.typography.bodySmall,
                            color = GrabbitColors.Muted,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
            }

            item(key = "host-pacing") {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .glassPanel(RoundedCornerShape(16.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                        .padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Text(
                            "Host pacing & priority",
                            style = MaterialTheme.typography.titleSmall,
                            color = GrabbitColors.Text,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text(
                            "${hostSummaries.size} active",
                            style = LocalTextStyle.current.copy(fontFeatureSettings = "tnum"),
                            fontSize = 12.sp,
                            color = GrabbitColors.Muted
                        )
                    }

                    if (hostSummaries.isEmpty()) {
                        Text(
                            "No active, queued, or failed hosts right now.",
                            style = MaterialTheme.typography.bodySmall,
                            color = GrabbitColors.Muted
                        )
                    } else {
                        hostSummaries.forEachIndexed { index, summary ->
                            if (index > 0) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(1.dp)
                                        .background(GrabbitColors.Edge)
                                )
                            }
                            HostSummaryRow(
                                summary = summary,
                                concurrencyLimit = siteConcurrency[summary.host],
                                onSetConcurrency = { onSetSiteConcurrency(summary.host, it) },
                                onResumeOnly = { onResumeOnlySite(summary.host) },
                                onPauseOthers = { onPauseExceptSite(summary.host) }
                            )
                        }
                    }
                }
            }

            item(key = "diagnostics-header") {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        "Live diagnostics",
                        style = MaterialTheme.typography.titleSmall,
                        color = GrabbitColors.Text,
                        fontWeight = FontWeight.SemiBold
                    )
                    Text(
                        "${recentEvents.size} events",
                        style = LocalTextStyle.current.copy(fontFeatureSettings = "tnum"),
                        fontSize = 12.sp,
                        color = GrabbitColors.Muted
                    )
                }
            }

            if (recentEvents.isEmpty()) {
                item(key = "diagnostics-empty") {
                    Text(
                        "Downloads and alerts will appear here as they run.",
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted,
                        modifier = Modifier
                            .fillMaxWidth()
                            .glassPanel(RoundedCornerShape(14.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                            .padding(14.dp)
                    )
                }
            } else {
                items(recentEvents, key = { "ev-${it.id}" }) { job ->
                    DiagnosticRow(job = job)
                }
            }

            item(key = "bottom-spacer") {
                Spacer(Modifier.height(8.dp))
            }
        }
    }
}

@Composable
private fun KpiCard(
    modifier: Modifier = Modifier,
    icon: ImageVector,
    label: String,
    value: String,
    subtitle: String,
    accent: Color
) {
    Column(
        modifier = modifier
            .glassPanel(RoundedCornerShape(16.dp), GrabbitColors.Glass, GrabbitColors.Edge)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Icon(icon, contentDescription = null, tint = accent, modifier = Modifier.size(16.dp))
            Text(
                label,
                style = MaterialTheme.typography.labelMedium,
                color = GrabbitColors.Muted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
        Text(
            value,
            style = MaterialTheme.typography.titleLarge.copy(fontFeatureSettings = "tnum"),
            color = accent,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis
        )
        Text(
            subtitle,
            style = MaterialTheme.typography.bodySmall,
            color = GrabbitColors.Muted,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis
        )
    }
}

@Composable
private fun HostSummaryRow(
    summary: HostSummary,
    concurrencyLimit: Int?,
    onSetConcurrency: (Int?) -> Unit,
    onResumeOnly: () -> Unit,
    onPauseOthers: () -> Unit
) {
    val parts = buildList {
        if (summary.running > 0) add("${summary.running} run")
        if (summary.queued > 0) add("${summary.queued} queued")
        if (summary.paused > 0) add("${summary.paused} paused")
        if (summary.failed > 0) add("${summary.failed} failed")
        if (summary.speedBytesPerSec > 0L) add("${Categories.formatBytes(summary.speedBytesPerSec)}/s")
    }.joinToString(" · ")

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            if (summary.rank != null) {
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = GrabbitColors.AccentSoft,
                    border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.45f))
                ) {
                    Text(
                        "#${summary.rank}",
                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                        color = GrabbitColors.AccentInk,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Bold,
                        style = LocalTextStyle.current.copy(fontFeatureSettings = "tnum")
                    )
                }
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    summary.host,
                    color = GrabbitColors.Text,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    parts,
                    color = GrabbitColors.Muted,
                    style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Text(
                "Per site:",
                style = MaterialTheme.typography.labelSmall,
                color = GrabbitColors.Muted
            )
            listOf(null to "Auto", 1 to "1", 2 to "2", 3 to "3").forEach { (limit, label) ->
                val selected = concurrencyLimit == limit
                FilterChip(
                    selected = selected,
                    onClick = { onSetConcurrency(limit) },
                    label = {
                        Text(
                            label,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal
                        )
                    },
                    colors = FilterChipDefaults.filterChipColors(
                        containerColor = GrabbitColors.Elevated,
                        labelColor = GrabbitColors.Text,
                        selectedContainerColor = GrabbitColors.Accent,
                        selectedLabelColor = GrabbitColors.AccentText
                    ),
                    border = FilterChipDefaults.filterChipBorder(
                        enabled = true,
                        selected = selected,
                        borderColor = GrabbitColors.Edge,
                        selectedBorderColor = GrabbitColors.Accent
                    )
                )
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SmallActionPill(
                icon = Icons.Default.PlayArrow,
                label = "Resume only",
                tint = GrabbitColors.Accent,
                onClick = onResumeOnly
            )
            SmallActionPill(
                icon = Icons.Default.Pause,
                label = "Pause others",
                tint = GrabbitColors.Muted,
                onClick = onPauseOthers
            )
        }
    }
}

@Composable
private fun SmallActionPill(
    icon: ImageVector,
    label: String,
    tint: Color,
    onClick: () -> Unit
) {
    Surface(
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(999.dp),
        color = GrabbitColors.Elevated,
        border = BorderStroke(1.dp, GrabbitColors.Edge)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(14.dp))
            Text(label, color = GrabbitColors.Text, fontSize = 11.sp, fontWeight = FontWeight.Medium)
        }
    }
}

@Composable
private fun DiagnosticRow(job: DownloadJob) {
    val host = remember(job.url, job.pageUrl) {
        SiteQueueOps.normalizeSiteHost(job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url)
            .ifBlank { "direct" }
    }
    val (dotColor, icon, statusText) = when (job.status) {
        JobStatus.RUNNING -> Triple(
            GrabbitColors.Accent,
            Icons.Default.Download,
            buildString {
                append("${job.progressPercent.toInt()}%")
                if (job.speedBytesPerSec > 0L) append(" · ${Categories.formatBytes(job.speedBytesPerSec)}/s")
            }
        )
        JobStatus.FAILED -> Triple(
            GrabbitColors.Danger,
            Icons.Default.ErrorOutline,
            job.error?.takeIf { it.isNotBlank() } ?: "Failed"
        )
        JobStatus.DONE -> Triple(
            GrabbitColors.Success,
            Icons.Default.CheckCircle,
            if (job.totalBytes > 0L) "Done · ${Categories.formatBytes(job.totalBytes)}" else "Done"
        )
        JobStatus.PAUSED -> Triple(
            GrabbitColors.Warning,
            Icons.Default.Pause,
            "Paused · ${job.progressPercent.toInt()}%"
        )
        JobStatus.QUEUED -> Triple(
            GrabbitColors.Muted,
            Icons.Default.Schedule,
            "Queued"
        )
        JobStatus.CANCELLED -> Triple(
            GrabbitColors.Muted,
            Icons.Default.ErrorOutline,
            "Cancelled"
        )
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .glassPanel(RoundedCornerShape(12.dp), GrabbitColors.Glass, GrabbitColors.Edge)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Box(
            modifier = Modifier
                .size(28.dp)
                .clip(CircleShape)
                .background(dotColor.copy(alpha = 0.16f)),
            contentAlignment = Alignment.Center
        ) {
            Icon(icon, contentDescription = null, tint = dotColor, modifier = Modifier.size(16.dp))
        }
        Column(modifier = Modifier.weight(1f)) {
            Text(
                job.title.ifBlank { job.url },
                color = GrabbitColors.Text,
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Spacer(Modifier.height(2.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Text(
                    host,
                    color = GrabbitColors.Muted,
                    fontSize = 11.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.width(96.dp)
                )
                Text(
                    statusText,
                    color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Muted,
                    fontSize = 11.sp,
                    style = LocalTextStyle.current.copy(fontFeatureSettings = "tnum"),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f)
                )
            }
        }
    }
}
