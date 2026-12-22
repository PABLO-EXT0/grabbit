package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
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
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.core.Files
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.stage.PictureImage
import com.grabbit.android.ui.stage.rememberPicture
import com.grabbit.android.ui.stage.FilmLeader
import androidx.compose.runtime.key
import androidx.compose.ui.unit.IntSize
import com.grabbit.android.ui.common.bleed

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
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
            modifier = Modifier.fillMaxSize()
        ) {
            item(key = "head", span = { GridItemSpan(maxLineSpan) }) {
                Column {
                    PageTitle("Compress", "Makes videos smaller. A file is only replaced if it shrinks.", Modifier.padding(top = 20.dp, bottom = 16.dp))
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

/** The same picture the Library shows for this download. */
@Composable
private fun CompressPicture(job: DownloadJob, modifier: Modifier, small: Boolean = true) {
    PictureImage(rememberPicture(job, small, if (small) IntSize(360, 204) else IntSize(720, 405)), modifier)
}

/** The big picture: the video being compressed with Stop, or an invitation to pick. */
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
    BoxWithConstraints(Modifier.fillMaxWidth().bleed(16.dp)) {
        Box(
            Modifier
                .fillMaxWidth()
                .height((maxWidth * 9 / 16).coerceIn(180.dp, 300.dp))
                .clipToBounds()
        ) {
            if (shown == null) FilmLeader("", "MP4", Modifier.fillMaxSize())
            else key(shown.id) { CompressPicture(shown, Modifier.fillMaxSize(), small = false) }
            Box(
                Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            0f to Color.Transparent,
                            0.35f to GrabbitColors.Bg.copy(alpha = 0.2f),
                            1f to GrabbitColors.Bg.copy(alpha = 0.96f)
                        )
                    )
            )
            Column(
                Modifier.align(Alignment.BottomStart).fillMaxWidth().padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    running?.title ?: idle,
                    style = MaterialTheme.typography.titleLarge,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
                if (running != null) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            if (waiting > 0) "Compressing, $waiting more after this" else "Compressing",
                            style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.weight(1f)
                        )
                        FlatButton("Stop", onClick = { onStop(running.id) })
                    }
                    MovingBar()
                } else {
                    Text(idleDetail, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
    }
}

/** The compressor reports no percentage, so the bar only says that work is going on. */
@Composable
private fun MovingBar() {
    // Always left to right: in from the left edge, out at the right.
    val position by rememberInfiniteTransition(label = "compressing").animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1600, easing = LinearEasing), RepeatMode.Restart),
        label = "position"
    )
    BoxWithConstraints(Modifier.fillMaxWidth().height(6.dp).clipToBounds().background(Color.White.copy(alpha = 0.18f))) {
        val piece = maxWidth * 0.3f
        Box(Modifier.offset(x = (maxWidth + piece) * position - piece).width(piece).height(6.dp).background(GrabbitColors.Accent))
    }
}

@Composable
private fun PickTile(job: DownloadJob, line: String, bad: Boolean, picked: Boolean, onClick: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .semantics { stateDescription = if (picked) "Picked" else "Not picked" }
            .clickable(onClick = onClick)
    ) {
        Box(
            Modifier
                .fillMaxWidth()
                .aspectRatio(16f / 9f)
        ) {
            CompressPicture(job, Modifier.fillMaxSize())
            if (picked) Box(Modifier.fillMaxSize().border(4.dp, GrabbitColors.Accent))
            else Box(Modifier.fillMaxSize().background(GrabbitColors.Bg.copy(alpha = 0.25f)))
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
            CompressPicture(job, Modifier.width(96.dp).aspectRatio(16f / 9f))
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
