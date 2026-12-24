package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.core.Files
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.JobThumb
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.RiverPicture
import com.grabbit.android.ui.common.Rope
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.common.SquareCheck
import com.grabbit.android.ui.common.bleed
import com.grabbit.android.ui.common.rememberDrift
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.Inks
import com.grabbit.android.ui.theme.SmallVesselShape
import com.grabbit.android.ui.theme.VesselShape
import com.grabbit.android.ui.theme.inkFor
import kotlinx.coroutines.delay

private val PRESETS = CompressMode.entries.filter { it != CompressMode.OFF }.map { it to it.label }

/** Compress finished videos later: pick videos and a preset; they run one at a time in the background. */
@Composable
fun CompressScreen(
    jobs: List<DownloadJob>,
    compressed: Set<String>,
    status: Map<Long, String>,
    defaultPreset: CompressMode,
    onCompress: (List<DownloadJob>, CompressMode) -> Unit,
    onQueuedPreset: (Long, CompressMode) -> Unit = { _, _ -> },
    onCancelCompress: (Long) -> Unit = {},
    onBack: () -> Unit
) {
    BackHandler(onBack = onBack)
    val context = LocalContext.current
    val candidates = remember(jobs, compressed, context) {
        DownloadRules.compressCandidates(jobs, compressed) { Files.exists(context, it) }
    }
    var picked by remember { mutableStateOf(emptySet<Long>()) }
    var preset by remember { mutableStateOf(defaultPreset.takeIf { it != CompressMode.OFF } ?: CompressMode.BALANCED) }
    val running = jobs.firstOrNull { status[it.id] == "Compressing…" }
    val waiting = status.values.count { it == "Waiting…" }
    fun busy(job: DownloadJob) = status[job.id].let { it == "Waiting…" || it == "Compressing…" }
    val pickable = candidates.filterNot(::busy)
    val chosen = pickable.filter { it.id in picked }
    val sizes = remember(candidates, status) {
        candidates.associate { job -> job.id to (job.filePath?.let { Files.sizeBytes(context, it) } ?: 0L) }
    }
    fun sizeText(job: DownloadJob) = Categories.formatBytes(sizes[job.id] ?: 0L)

    BigPage {
        LazyVerticalGrid(
            columns = GridCells.Adaptive(150.dp),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
            modifier = Modifier.fillMaxSize()
        ) {
            item(key = "head", span = { GridItemSpan(maxLineSpan) }) {
                Column {
                    PageTitle("Compress", "Makes videos smaller. A file is only replaced if it shrinks.", Modifier.padding(top = 12.dp, bottom = 16.dp))
                    Stage(
                        running = running,
                        idle = if (chosen.isEmpty()) "Pick videos below" else plural(chosen.size, "video") + " picked",
                        idleDetail = if (chosen.isEmpty()) {
                            "After each download: ${if (defaultPreset == CompressMode.OFF) "off" else defaultPreset.label.lowercase()}"
                        } else {
                            "${Categories.formatBytes(chosen.sumOf { sizes[it.id] ?: 0L })} now"
                        },
                        lead = chosen.lastOrNull() ?: pickable.firstOrNull(),
                        waiting = waiting,
                        onStop = onCancelCompress
                    )
                }
            }
            item(key = "preset", span = { GridItemSpan(maxLineSpan) }) {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Segmented(PRESETS, preset, { preset = it })
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FlatButton(
                            if (chosen.isEmpty()) "Compress" else "Compress ${chosen.size}",
                            onClick = {
                                onCompress(chosen, preset)
                                picked = emptySet()
                            },
                            main = true,
                            enabled = chosen.isNotEmpty(),
                            modifier = Modifier.weight(1f)
                        )
                        val all = pickable.isNotEmpty() && chosen.size == pickable.size
                        FlatButton(
                            if (all) "Select none" else "Select all",
                            onClick = { picked = if (all) emptySet() else pickable.map { it.id }.toSet() },
                            enabled = pickable.isNotEmpty()
                        )
                    }
                }
            }
            if (candidates.isEmpty()) {
                item(key = "empty", span = { GridItemSpan(maxLineSpan) }) {
                    Text(
                        if (running != null || waiting > 0) "Working on the queued videos."
                        else "No finished videos waiting to be compressed.",
                        style = MaterialTheme.typography.bodyLarge,
                        color = GrabbitColors.Muted,
                        modifier = Modifier.padding(vertical = 16.dp)
                    )
                }
            }
            // Videos in the queue take a whole line, so their preset and Cancel fit.
            items(
                candidates.sortedByDescending(::busy),
                key = { it.id },
                span = { GridItemSpan(if (busy(it)) maxLineSpan else 1) }
            ) { job ->
                val state = status[job.id]
                if (busy(job)) {
                    QueuedRow(
                        job = job,
                        line = compressStateLine(state, sizeText(job)),
                        waiting = state == "Waiting…",
                        preset = job.compressPreset?.let { n -> CompressMode.entries.firstOrNull { it.name == n } } ?: preset,
                        onPreset = { onQueuedPreset(job.id, it) },
                        onCancel = { onCancelCompress(job.id) }
                    )
                } else {
                    val on = job.id in picked
                    PickTile(
                        job = job,
                        line = compressStateLine(state, sizeText(job)),
                        bad = state?.startsWith("Failed") == true,
                        picked = on,
                        onClick = { picked = if (on) picked - job.id else picked + job.id }
                    )
                }
            }
        }
    }
}

/** The video being compressed, afloat on water that runs while the work does, or an invitation to pick. */
@Composable
private fun Stage(
    running: DownloadJob?,
    idle: String,
    idleDetail: String,
    lead: DownloadJob?,
    waiting: Int,
    onStop: (Long) -> Unit
) {
    val shown = running ?: lead
    val drift = rememberDrift()
    LaunchedEffect(drift, running?.id) {
        // The compressor reports no percentage; the moving water only says that work is going on.
        while (running != null) {
            drift.wake()
            delay(10_000)
        }
    }
    val rope = remember { Rope(3) }
    val inks = remember(shown?.url, shown?.pageUrl) {
        listOf(shown?.let { inkFor(JobList.siteOf(it)) } ?: Inks.first())
    }
    val glint = if (GrabbitColors.Night) Color.White.copy(alpha = 0.8f) else Color.White
    Column(Modifier.fillMaxWidth()) {
        BoxWithConstraints(Modifier.fillMaxWidth().bleed(16.dp)) {
            val high = ((maxWidth - 80.dp) * 9 / 16).coerceAtMost(260.dp)
            Box(
                contentAlignment = Alignment.TopCenter,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(high + 34.dp)
                    .drawBehind { with(rope) { draw(drift.seconds.value, high.toPx(), inks, glint) } }
            ) {
                val afloat = Modifier.height(high).aspectRatio(16f / 9f).graphicsLayer {
                    translationY = bob(7, 0, 0, drift.seconds.value).dp.toPx()
                }
                if (shown == null) RiverPicture(null, inks[0], "MP4", afloat)
                else JobThumb(shown, afloat, small = false)
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f)) {
                Text(
                    running?.title ?: idle,
                    style = MaterialTheme.typography.titleLarge,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    when {
                        running == null -> idleDetail
                        waiting > 0 -> "Compressing, $waiting more after this"
                        else -> "Compressing"
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = GrabbitColors.Muted
                )
            }
            if (running != null) FlatButton("Stop", onClick = { onStop(running.id) })
        }
    }
}

@Composable
private fun PickTile(job: DownloadJob, line: String, bad: Boolean, picked: Boolean, onClick: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .semantics { stateDescription = if (picked) "Picked" else "Not picked" }
            .clickable(role = Role.Checkbox, onClick = onClick)
    ) {
        Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f)) {
            JobThumb(job, Modifier.fillMaxSize())
            if (picked) Box(Modifier.fillMaxSize().border(4.dp, GrabbitColors.Accent, VesselShape))
            SquareCheck(picked, Modifier.align(Alignment.TopEnd).padding(8.dp), hole = GrabbitColors.Bg)
        }
        Text(
            job.title,
            style = MaterialTheme.typography.titleSmall,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(top = 8.dp)
        )
        Text(
            line,
            style = MaterialTheme.typography.bodySmall,
            color = if (bad) GrabbitColors.Danger else GrabbitColors.Muted,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis
        )
    }
}

@Composable
private fun QueuedRow(
    job: DownloadJob,
    line: String,
    waiting: Boolean,
    preset: CompressMode,
    onPreset: (CompressMode) -> Unit,
    onCancel: () -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            JobThumb(job, Modifier.width(96.dp).aspectRatio(16f / 9f), shape = SmallVesselShape)
            Column(Modifier.weight(1f).padding(horizontal = 10.dp)) {
                Text(job.title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(line, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
            }
            FlatButton("Cancel", onClick = onCancel)
        }
        // A waiting video keeps its own preset; the choice is saved to this job.
        if (waiting) Segmented(PRESETS, preset, onPreset)
    }
}
