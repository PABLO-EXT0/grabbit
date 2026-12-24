package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.absoluteOffset
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.MoreHoriz
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.Role as Kind
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.core.Links
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import com.grabbit.android.engine.LinkLook
import com.grabbit.android.engine.SpeedLimit
import com.grabbit.android.ui.common.ClipboardBanner
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.WordButton
import com.grabbit.android.ui.river.Banks
import com.grabbit.android.ui.river.Cast
import com.grabbit.android.ui.river.Flow
import com.grabbit.android.ui.river.NowLayout
import com.grabbit.android.ui.river.Place
import com.grabbit.android.ui.river.RiverColors
import com.grabbit.android.ui.river.RiverHost
import com.grabbit.android.ui.river.RiverPictures
import com.grabbit.android.ui.river.Role
import com.grabbit.android.ui.river.finishing
import com.grabbit.android.ui.river.leftWords
import com.grabbit.android.ui.river.rememberParts
import com.grabbit.android.ui.river.rememberRiver
import com.grabbit.android.ui.river.siteName
import com.grabbit.android.ui.river.speedWords
import com.grabbit.android.ui.river.unknownSize
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.GrabbitDisplay
import com.grabbit.android.ui.theme.TABULAR
import com.grabbit.android.ui.theme.inkFor
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.roundToInt

/** Running downloads as a river: springs above, the narrows, and the files it fills. */
@Composable
fun NowScreen(
    jobs: List<DownloadJob>,
    focusId: Long?,
    onFocus: (Long?) -> Unit,
    actions: JobActions,
    prompts: JobPrompts,
    siteOrder: List<String>,
    heldForWifi: Boolean,
    engineError: String?,
    defaultQuality: Int?,
    loadSegments: suspend (Long) -> List<SegmentEntity>,
    clipboardBannerUrl: String?,
    onDismissClipboard: () -> Unit,
    onAddLinks: (List<String>, Int?) -> Unit,
    onOpenPlaylistUrl: (String) -> Unit,
    onSelectJob: (DownloadJob) -> Unit,
    speedPreset: String,
    onSpeedPreset: (String) -> Unit,
    onPauseAll: () -> Unit,
    onResumeAll: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenBrowser: () -> Unit,
    onOpenWaiting: () -> Unit,
    look: suspend (String) -> LinkLook? = { null },
) {
    var draft by rememberSaveable { mutableStateOf("") }
    var adding by rememberSaveable { mutableStateOf(false) }

    Column(
        Modifier.fillMaxSize().background(GrabbitColors.Bg).statusBarsPadding().windowInsetsPadding(
            WindowInsets.systemBars.union(WindowInsets.displayCutout).only(WindowInsetsSides.Horizontal)
        )
    ) {
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 6.dp, top = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            LinkField(draft, { draft = it }, { adding = true }, Modifier.weight(1f))
            Spacer(Modifier.width(6.dp))
            val busy = jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
            val paused = jobs.any { it.status == JobStatus.PAUSED }
            if (busy || !paused) Tool(Icons.Default.Pause, "Pause all", onPauseAll, enabled = busy)
            else Tool(Icons.Default.PlayArrow, "Resume all", onResumeAll)
            Tool(Icons.Outlined.Tune, "Settings", onOpenSettings)
        }
        if (engineError != null) Notice("Download engine error: $engineError", GrabbitColors.Danger)
        if (heldForWifi) Notice("Waiting for Wi-Fi. Turn off \"Wi-Fi only\" in Settings to download now.", GrabbitColors.Warning)
        if (clipboardBannerUrl != null) {
            ClipboardBanner(
                clipboardBannerUrl,
                onDownload = { onAddLinks(listOf(clipboardBannerUrl), null); onDismissClipboard() },
                onPlaylist = { onOpenPlaylistUrl(clipboardBannerUrl); onDismissClipboard() },
                onDismiss = onDismissClipboard,
                modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp),
            )
        }
        RiverPage(
            jobs, focusId, onFocus, actions, prompts, siteOrder, heldForWifi, loadSegments, onSelectJob,
            speedPreset, onSpeedPreset, onOpenBrowser, onOpenWaiting, Modifier.weight(1f).fillMaxWidth(),
        )
    }

    if (adding) {
        val links = Links.extract(draft)
        AddLinksDialog(
            initialText = if (links.isEmpty()) draft else links.joinToString("\n"),
            defaultQuality = defaultQuality,
            onDismiss = { adding = false },
            onDownload = { urls, quality ->
                adding = false
                draft = ""
                onAddLinks(urls, quality)
            },
            onFetchPlaylist = { url ->
                adding = false
                draft = ""
                onOpenPlaylistUrl(url)
            },
            look = look,
        )
    }
}

@Composable
private fun RiverPage(
    jobs: List<DownloadJob>,
    focusId: Long?,
    onFocus: (Long?) -> Unit,
    actions: JobActions,
    prompts: JobPrompts,
    siteOrder: List<String>,
    heldForWifi: Boolean,
    loadSegments: suspend (Long) -> List<SegmentEntity>,
    onSelectJob: (DownloadJob) -> Unit,
    speedPreset: String,
    onSpeedPreset: (String) -> Unit,
    onOpenBrowser: () -> Unit,
    onOpenWaiting: () -> Unit,
    modifier: Modifier,
) {
    // A download that was told to run waits a moment in the queue, and a finished one still fills up: both keep their place.
    val settling = remember { mutableStateMapOf<Long, Boolean>() }
    val scope = rememberCoroutineScope()
    val settle = { id: Long, ms: Long ->
        settling[id] = true
        scope.launch {
            delay(ms)
            settling.remove(id)
        }
        Unit
    }
    val before = remember { mutableStateOf(emptySet<Long>()) }
    LaunchedEffect(jobs) {
        val running = jobs.filter { it.status == JobStatus.RUNNING }.mapTo(HashSet()) { it.id }
        if (before.value.isNotEmpty()) {
            jobs.forEach { if (it.status == JobStatus.DONE && it.id in before.value) settle(it.id, 2600) }
        }
        before.value = running
    }
    val hands = remember(actions) {
        JobHands(
            pause = actions.pause,
            resume = { settle(it.id, 5000); actions.resume(it) },
        )
    }

    val cast = Cast.of(jobs, siteOrder, settling.keys.toSet(), focusId)
    val close = cast.all.firstOrNull { it.id == focusId }
    val shown = if (close != null) listOf(close) + cast.all.filter { it.id != close.id } else cast.all

    // When the download being looked at finishes, the page goes back to all of them after a moment.
    LaunchedEffect(close?.id, close?.status) { if (focusId != null && close == null) onFocus(null) }

    BackHandler(enabled = close != null) { onFocus(null) }
    // The list may only not have been read yet.
    var ready by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { delay(500); ready = true }

    val host = rememberRiver()
    val parts = rememberParts(cast.run, loadSegments)
    RiverPictures(host, cast.all) { inkFor(JobList.siteOf(it)) }

    BoxWithConstraints(modifier) {
        val density = LocalDensity.current
        val width = constraints.maxWidth.toFloat()
        val viewport = constraints.maxHeight.toFloat()
        val roles = shown.map { if (it.status == JobStatus.PAUSED || it.status == JobStatus.FAILED) Role.HELD else Role.RUN }
        val more = cast.more > 0
        val layout = remember(width, viewport, density.density, density.fontScale, roles, more, close != null) {
            NowLayout(width, viewport, density.density, density.fontScale, roles, more, close != null)
        }
        val waitingSites = remember(jobs) {
            jobs.asSequence().filter { it.status == JobStatus.QUEUED }.take(60).map(JobList::siteOf).toList()
        }
        val sources = remember(shown, waitingSites) {
            fun sites(role: Role) = shown.filterIndexed { i, _ -> roles[i] == role }.map(JobList::siteOf)
            NowLayout.sources(sites(Role.RUN), sites(Role.HELD), waitingSites)
        }
        val colors = RiverColors(
            GrabbitColors.Bg, GrabbitColors.Text, GrabbitColors.Muted, GrabbitColors.Danger, GrabbitColors.Night,
        )
        val opening = Banks.opening(SpeedLimit.rateFor(speedPreset))
        val flows = shown.mapIndexed { i, job ->
            val site = JobList.siteOf(job)
            val part = parts[job.id]
            Flow(
                job.id, site, inkFor(site), roles[i],
                speed = if (job.status == JobStatus.RUNNING) job.speedBytesPerSec else 0,
                level = when {
                    job.status == JobStatus.DONE -> 1f
                    unknownSize(job) -> 0f
                    else -> (job.progressPercent / 100f).coerceIn(0f, 1f)
                },
                failed = job.status == JobStatus.FAILED,
                done = job.status == JobStatus.DONE,
                parts = part?.first.orEmpty(),
                speeds = part?.second ?: LongArray(0),
            )
        }
        // After every composition, as anything above may have changed; it only takes in what is true now.
        DisposableEffect(jobs, layout, sources, colors, opening, parts.toMap(), settling.size) {
            host.river.show(layout, flows, sources, ::inkFor, colors, opening)
            host.wake()
            onDispose { }
        }

        val scroll = rememberScrollState()
        LaunchedEffect(close?.id) { if (close != null) scroll.animateScrollTo(0) }
        val haptics = LocalHapticFeedback.current
        val onCut by rememberUpdatedState { id: Long ->
            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
            jobs.firstOrNull { it.id == id }?.let(hands.pause)
            Unit
        }
        val step by rememberUpdatedState { by: Int ->
            val at = cast.all.indexOfFirst { it.id == focusId }
            if (at >= 0) cast.all.getOrNull(at + by)?.let { onFocus(it.id) }
            Unit
        }
        Box(
            Modifier.fillMaxSize().verticalScroll(scroll).riverHands(host, close != null, { onCut(it) }, { step(it) })
        ) {
            Box(Modifier.fillMaxWidth().height(with(density) { layout.height.toDp() })) {
                Spacer(
                    Modifier.fillMaxSize().drawBehind {
                        val top = scroll.value.toFloat()
                        host.river.draw(this, top, top + viewport)
                    }
                )
                val speed = jobs.sumOf { if (it.status == JobStatus.RUNNING) it.speedBytesPerSec else 0L }
                SpringNames(sources.map { it.site }, remember(layout, sources) { layout.springs(sources) })
                if (shown.isEmpty() && !ready) Unit
                else if (shown.isEmpty()) Blank(layout, cast.waiting, heldForWifi, onOpenBrowser, onOpenWaiting)
                else Speed(layout, speed)
                Pace(layout, speedPreset, onSpeedPreset)
                Stones(host, layout, speedPreset, opening, onSpeedPreset)
                if (close != null) {
                    Closer(close, layout, parts[close.id]?.first?.size ?: 0, hands, actions, prompts, heldForWifi, { onFocus(null) }) { onSelectJob(close) }
                    val p = layout.places[0]
                    VesselTouch(close, p, host, actions, prompts, "Back to all downloads", { onFocus(null) }) { onSelectJob(close) }
                } else {
                    shown.forEachIndexed { i, job ->
                        val place = layout.places.getOrNull(i) ?: return@forEachIndexed
                        key(job.id) {
                            FileWords(job, place, roles[i], layout, host, hands, actions)
                            VesselTouch(job, place, host, actions, prompts, "${job.title}, look closer", { onFocus(job.id) }) { onSelectJob(job) }
                            if (roles[i] == Role.HELD) LooseEnd(job, host) { hands.resume(job) }
                        }
                    }
                    if (more) {
                        WordButton(
                            "${cast.more} more paused or failed", onOpenWaiting,
                            Modifier.absoluteOffset { IntOffset(layout.margin.roundToInt(), layout.end.roundToInt()) },
                        )
                    }
                }
            }
        }
    }
}

/** What a finger or a button does to a download on this page. */
private class JobHands(val pause: (DownloadJob) -> Unit, val resume: (DownloadJob) -> Unit)

/**
 * A finger on open ground swipes across a stream to cut it; on the water it only stirs. Up and down scrolls. While one
 * file is looked at closely, a swipe goes to the next one.
 */
private fun Modifier.riverHands(host: RiverHost, close: Boolean, onCut: (Long) -> Unit, onStep: (Int) -> Unit): Modifier =
    pointerInput(host, close) {
        val river = host.river
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            val taken = down.isConsumed
            val start = down.position
            val wet = river.onWater(start.x, start.y)
            var across = false
            var cut = 0L
            if (!taken) {
                river.touch(start.x, start.y, down = true)
                host.wake()
            }
            var at = start
            while (true) {
                val event = awaitPointerEvent(PointerEventPass.Main)
                val change = event.changes.firstOrNull { it.id == down.id } ?: break
                if (!change.pressed) break
                if (change.isConsumed && !across) break // a handle is held
                at = change.position
                val dx = at.x - start.x
                val dy = at.y - start.y
                if (!across && abs(dy) > viewConfiguration.touchSlop && abs(dy) >= abs(dx)) break // the page scrolls
                if (!across && abs(dx) > viewConfiguration.touchSlop && abs(dx) > abs(dy)) {
                    across = true
                    if (!close && !wet) river.cut(start.x, start.y, start = true)
                }
                if (across) {
                    if (change.positionChange() != Offset.Zero) change.consume()
                    if (!close && !wet && cut == 0L) {
                        cut = river.cut(at.x, at.y, start = false)
                        if (cut != 0L) onCut(cut)
                    }
                }
                river.touch(at.x, at.y, down = false)
                host.wake()
            }
            river.lift()
            host.wake()
            if (close && across && abs(at.x - start.x) > 64.dp.toPx()) onStep(if (at.x < start.x) 1 else -1)
        }
    }

@Composable
private fun SpringNames(sites: List<String>, places: List<Place>) {
    val density = LocalDensity.current
    val style = MaterialTheme.typography.labelSmall
    sites.forEachIndexed { i, site ->
        val p = places[i]
        Text(
            siteName(site),
            style = style,
            color = GrabbitColors.Text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
            modifier = Modifier
                .absoluteOffset {
                    IntOffset((p.x - p.w / 2).roundToInt(), (p.y - p.h - style.lineHeight.toPx() - 6.dp.toPx()).roundToInt())
                }
                .width(with(density) { p.w.toDp() }),
        )
    }
}

/** The one big number, just left of the narrows. */
@Composable
private fun Speed(layout: NowLayout, bytes: Long) {
    val density = LocalDensity.current
    val (number, unit) = speedWords(bytes)
    val room = layout.speedRight - 10 * density.density
    // 0.55 of its size is about one digit; three of them and a unit above always fit.
    val size = minOf(93f * layout.k, room / (0.56f * number.sumOf { if (it == '.') 5.0 else 10.0 }.toFloat() / 10f))
    val text = with(density) { size.toSp() }
    Column(
        Modifier
            .layout { measurable, limits ->
                val placed = measurable.measure(limits.copy(minWidth = 0))
                layout(0, 0) { placed.place((layout.speedRight - placed.width).roundToInt(), (layout.narrowsY + 26 * layout.k - placed.height).roundToInt()) }
            }
            .clearAndSetSemantics { contentDescription = "Speed $number $unit" },
    ) {
        Text(
            unit,
            style = MaterialTheme.typography.titleMedium,
            color = GrabbitColors.Text,
            // Words never lie on moving water without a patch of paper.
            modifier = Modifier
                .absoluteOffset { IntOffset(0, (18 * layout.k).roundToInt()) }
                .clip(RoundedCornerShape(6.dp)).background(GrabbitColors.Bg).padding(horizontal = 4.dp),
        )
        Text(
            number,
            style = TextStyle(
                fontFamily = GrabbitDisplay, fontWeight = FontWeight.Bold, fontSize = text,
                lineHeight = with(density) { (size * 0.92f).toSp() }, letterSpacing = (-0.045).em, fontFeatureSettings = TABULAR,
            ),
            color = GrabbitColors.Text,
            maxLines = 1,
            softWrap = false,
        )
    }
}

private val PACES = listOf("full" to "Full", "half" to "Half", "quiet" to "Quiet")

/** The same limits as in Settings, and the one that was set with the banks. */
@Composable
private fun Pace(layout: NowLayout, preset: String, onChange: (String) -> Unit) {
    val density = LocalDensity.current
    val limit = SpeedLimit.rateFor(preset)
    val room = with(density) { (layout.speedRight + 6 * layout.k).toDp() } - 4.dp
    val side = ((room - 98.dp * density.fontScale) / 6).coerceIn(3.dp, 11.dp)
    Column(
        Modifier
            .absoluteOffset { IntOffset(4.dp.roundToPx(), (layout.narrowsY + 18 * layout.k).roundToInt()) }
            .width(room),
    ) {
        Row {
            PACES.forEach { (value, label) ->
                val chosen = preset == value
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .defaultMinSize(minHeight = 44.dp)
                        .clip(CircleShape)
                        .background(if (chosen) GrabbitColors.Accent else Color.Transparent)
                        .clickable { onChange(value) }
                        .semantics {
                            role = Kind.RadioButton
                            selected = chosen
                            stateDescription = SpeedLimit.rateFor(value).let { if (it == 0L) "No limit" else "At most ${Categories.formatBytes(it)}/s" }
                        }
                        .padding(horizontal = side),
                ) {
                    Text(
                        label,
                        style = MaterialTheme.typography.labelLarge,
                        color = if (chosen) GrabbitColors.AccentText else GrabbitColors.Text,
                        maxLines = 1,
                    )
                }
            }
        }
        if (limit > 0) {
            Text(
                "At most ${speedWords(limit).let { "${it.first} ${it.second}" }}",
                style = MaterialTheme.typography.labelSmall,
                color = GrabbitColors.Text,
                maxLines = 1,
                modifier = Modifier.padding(start = 12.dp),
            )
        }
    }
}

/** The handles on the two banks. Pushed together they hold the river back: that is the speed limit. */
@Composable
private fun Stones(host: RiverHost, layout: NowLayout, preset: String, opening: Float, onChange: (String) -> Unit) {
    val density = LocalDensity.current
    val haptics = LocalHapticFeedback.current
    val now by rememberUpdatedState(opening)
    val change by rememberUpdatedState(onChange)
    val limit = SpeedLimit.rateFor(preset)
    for (left in listOf(true, false)) {
        val wide = maxOf(44 * density.density, layout.stoneWide + 14 * layout.k)
        Box(
            Modifier
                .absoluteOffset {
                    val river = host.river
                    river.frame
                    val x = if (left) river.bed.bankLeft - layout.stoneWide - 14 * layout.k else river.bed.bankRight - 4 * layout.k
                    IntOffset(x.roundToInt(), (layout.narrowsY - layout.stoneUp).roundToInt())
                }
                .size(with(density) { wide.toDp() }, with(density) { (layout.stoneUp + layout.stoneDown).toDp() })
                .pointerInput(host, layout) {
                    var open = 1f
                    var preset = ""
                    detectHorizontalDragGestures(
                        onDragStart = {
                            open = now
                            preset = Banks.preset(open)
                            host.river.hold()
                        },
                        onDragEnd = {
                            host.river.release(Banks.opening(SpeedLimit.rateFor(Banks.preset(open))))
                            change(Banks.preset(open))
                            host.wake()
                        },
                        onDragCancel = {
                            host.river.release(now)
                            host.wake()
                        },
                    ) { it, dx ->
                        it.consume()
                        open = host.river.squeeze(dx, left)
                        val next = Banks.preset(open)
                        // The limit holds while the finger is still down; the named ones can be felt.
                        if (next != preset && (next in NAMED || preset in NAMED || abs(Banks.opening(SpeedLimit.rateFor(preset)) - open) > 0.03f)) {
                            if (next in NAMED) haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            preset = next
                            change(next)
                        }
                        host.wake()
                    }
                }
                .then(
                    if (!left) Modifier.clearAndSetSemantics { }
                    else Modifier.semantics {
                        contentDescription = "Speed limit"
                        stateDescription = if (limit == 0L) "No limit" else "At most ${Categories.formatBytes(limit)}/s"
                        progressBarRangeInfo = ProgressBarRangeInfo(opening, 0f..1f)
                        setProgress { change(Banks.preset(it)); true }
                    }
                ),
        )
    }
}

private val NAMED = setOf("full", "half", "quiet")

/** The words beside a file. They move with it when it changes its place. */
@Composable
private fun FileWords(
    job: DownloadJob, place: Place, role: Role, layout: NowLayout, host: RiverHost, hands: JobHands, actions: JobActions,
) {
    val density = LocalDensity.current
    val held = role == Role.HELD
    val wide = with(density) { (if (held) layout.width - 2 * layout.margin - place.w - 14 * layout.k else layout.wordsWide).toDp() }
    val at = Modifier
        .absoluteOffset { IntOffset(layout.margin.roundToInt(), place.y.roundToInt()) }
        .graphicsLayer { translationY = host.river.offsetY(job.id) }
        .width(wide)
    if (held) {
        Row(at.heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(job.title, style = MaterialTheme.typography.titleSmall, color = GrabbitColors.Text, maxLines = 1, overflow = TextOverflow.Ellipsis)
                val failed = job.status == JobStatus.FAILED
                Text(
                    if (failed) job.error?.takeIf { it.isNotBlank() } ?: "It failed" else if (unknownSize(job)) "Paused" else "${Words.percent(job)}%, paused",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (failed) GrabbitColors.Danger else GrabbitColors.Muted,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            FlatButton(if (job.status == JobStatus.FAILED) "Try again" else "Resume", { hands.resume(job) }, main = true, padding = 14.dp)
        }
        return
    }
    Column(at) {
        Text(
            job.title,
            style = MaterialTheme.typography.titleSmall.copy(fontSize = 16.sp, lineHeight = 18.sp),
            color = GrabbitColors.Text, maxLines = 2, overflow = TextOverflow.Ellipsis,
        )
        val fine = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Medium, lineHeight = 15.sp)
        // On a narrow screen the two lines beside the number become one below it.
        val narrow = wide < 158.dp * density.fontScale
        Row(verticalAlignment = Alignment.CenterVertically) {
            Percent(job, 28)
            Column(Modifier.weight(1f).padding(start = 8.dp, end = 4.dp)) {
                if (!narrow) stateLines(job).forEach { Text(it, style = fine, color = GrabbitColors.Text, maxLines = 2, overflow = TextOverflow.Ellipsis) }
            }
            if (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED) Round(Icons.Default.Pause, "Pause ${job.title}") { hands.pause(job) }
            else if (job.status == JobStatus.DONE) Round(Icons.Default.PlayArrow, "Open ${job.title}") { actions.open(job) }
        }
        if (narrow) Text(stateLines(job).joinToString(", "), style = fine, color = GrabbitColors.Text, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Two short lines: how fast, and how long it still takes. */
private fun stateLines(job: DownloadJob): List<String> = when {
    job.status == JobStatus.DONE -> listOfNotNull("Done", job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes))
    job.status == JobStatus.QUEUED -> listOf("Starting")
    job.kind == JobKind.WEBVIEW && !job.error.isNullOrBlank() -> listOf(job.error)
    finishing(job) -> listOf("Finishing")
    job.speedBytesPerSec > 0 -> listOfNotNull(
        speedWords(job.speedBytesPerSec).let { "${it.first} ${it.second}" },
        leftWords(job.downloadedBytes, job.totalBytes, job.speedBytesPerSec),
    )
    job.progressPercent > 0 -> listOf("Downloading")
    else -> listOf("Starting")
}

/** How far it is; of a download whose size nobody knows, how much has come. */
@Composable
private fun Percent(job: DownloadJob, size: Int) {
    val style = TextStyle(
        fontFamily = GrabbitDisplay, fontWeight = FontWeight.Bold, fontSize = size.sp, lineHeight = (size + 2).sp,
        letterSpacing = (-0.045).em, fontFeatureSettings = TABULAR,
    )
    val (number, unit) = if (unknownSize(job)) {
        if (job.downloadedBytes <= 0) "0" to "%" else Categories.formatBytes(job.downloadedBytes).split(' ').let { it[0].substringBefore('.') to " ${it[1]}" }
    } else "${Words.percent(job)}" to "%"
    Row(Modifier.clearAndSetSemantics { contentDescription = number + unit }) {
        Text(number, style = style, color = GrabbitColors.Text, maxLines = 1, softWrap = false, modifier = Modifier.alignByBaseline())
        Text(unit, style = style.copy(fontSize = (size * 0.56f).sp, letterSpacing = 0.sp), color = GrabbitColors.Text, maxLines = 1, softWrap = false, modifier = Modifier.alignByBaseline())
    }
}

/** The picture itself is drawn with the river; this is where it is touched. A long press opens everything else. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun VesselTouch(
    job: DownloadJob, place: Place, host: RiverHost, actions: JobActions, prompts: JobPrompts, label: String, onTap: () -> Unit, onSelect: () -> Unit,
) {
    val density = LocalDensity.current
    Box(
        Modifier
            .absoluteOffset { IntOffset(place.x.roundToInt(), place.y.roundToInt()) }
            .graphicsLayer { translationY = host.river.offsetY(job.id) }
    ) {
        JobMenu(job, actions, prompts, onSelect = onSelect, onDetails = { prompts.details = job }) { open ->
            Box(
                Modifier
                    .size(with(density) { place.w.toDp() }, with(density) { place.h.toDp() })
                    .combinedClickable(
                        interactionSource = remember { MutableInteractionSource() }, indication = null,
                        onClickLabel = null, onLongClickLabel = "More", onLongClick = open, onClick = onTap,
                    )
                    .semantics {
                        role = Kind.Button
                        contentDescription = label
                    }
            )
        }
    }
}

/** The loose end of a held stream: pull it down to its file, or tap it, and it joins up again. */
@Composable
private fun LooseEnd(job: DownloadJob, host: RiverHost, onJoin: () -> Unit) {
    if (job.status != JobStatus.PAUSED) return
    val ink = GrabbitColors.Text
    val paper = GrabbitColors.Bg
    val join by rememberUpdatedState(onJoin)
    val haptics = LocalHapticFeedback.current
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier
            .size(48.dp)
            .graphicsLayer {
                val x = host.river.looseX(job.id)
                alpha = if (x.isNaN()) 0f else 1f
                translationX = if (x.isNaN()) -1e5f else x - size.width / 2
                translationY = host.river.looseY(job.id) - size.height / 2
            }
            .pointerInput(job.id) {
                var y = 0f
                var ready = false
                detectDragGestures(
                    onDragStart = { y = host.river.looseY(job.id) },
                    onDragEnd = {
                        host.river.drop(job.id)
                        if (ready) join()
                        host.wake()
                    },
                    onDragCancel = { host.river.drop(job.id); host.wake() },
                ) { change, by ->
                    change.consume()
                    y += by.y
                    val far = host.river.pull(job.id, y)
                    if (far && !ready) haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                    ready = far
                    host.wake()
                }
            }
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { join() }
            .clearAndSetSemantics { }, // the Resume button says it
    ) {
        Box(Modifier.size(22.dp).background(ink, CircleShape).padding(4.dp).background(paper, CircleShape))
    }
}

/** One download, looked at closely, under its picture. */
@Composable
private fun Closer(
    job: DownloadJob, layout: NowLayout, connections: Int, hands: JobHands, actions: JobActions, prompts: JobPrompts,
    heldForWifi: Boolean, onClose: () -> Unit, onSelect: () -> Unit,
) {
    Column(
        Modifier
            .absoluteOffset { IntOffset(0, (layout.end + 12 * layout.k).roundToInt()) }
            .fillMaxWidth()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row {
            Text(
                job.title, style = MaterialTheme.typography.headlineSmall, color = GrabbitColors.Text,
                maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(top = 6.dp),
            )
            Tool(Icons.Default.Close, "Back to all downloads", onClose)
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            if (job.status != JobStatus.FAILED) Percent(job, 32)
            Text(
                if (job.status == JobStatus.RUNNING) stateLines(job).joinToString(", ") else Words.state(job, heldForWifi),
                style = MaterialTheme.typography.titleMedium,
                color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Text,
            )
        }
        Text(
            listOf(JobList.siteOf(job), Words.facts(job, connections)).filter { it.isNotBlank() }.joinToString(", "),
            style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Muted,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
            val main = mainAction(job, actions)
            FlatButton(
                main.label,
                { if (job.status == JobStatus.PAUSED || job.status == JobStatus.FAILED) hands.resume(job) else main.run() },
                icon = main.icon, main = true,
            )
            JobMenu(job, actions, prompts, onSelect = onSelect, onDetails = { prompts.details = job }) { open ->
                FlatButton("More", open, icon = Icons.Default.MoreHoriz, description = "More for ${job.title}")
            }
        }
    }
}

/** Nothing runs. */
@Composable
private fun Blank(layout: NowLayout, waiting: Int, heldForWifi: Boolean, onOpenBrowser: () -> Unit, onOpenWaiting: () -> Unit) {
    val density = LocalDensity.current
    Column(
        Modifier
            .absoluteOffset { IntOffset(layout.margin.roundToInt(), (layout.narrowsY + layout.stoneDown + 24 * layout.k).roundToInt()) }
            .width(with(density) { (layout.width * 0.47f).toDp() }.coerceIn(150.dp, 300.dp)),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text(
            when {
                waiting == 0 -> "Nothing is downloading. Paste a link and the river starts."
                heldForWifi -> if (waiting == 1) "One download waits for Wi-Fi." else "%,d downloads wait for Wi-Fi.".format(java.util.Locale.US, waiting)
                else -> if (waiting == 1) "One download is waiting." else "%,d downloads are waiting.".format(java.util.Locale.US, waiting)
            },
            style = MaterialTheme.typography.headlineSmall, color = GrabbitColors.Text,
        )
        if (waiting == 0) WordButton("Open the Browser", onOpenBrowser) else WordButton("See what waits", onOpenWaiting)
    }
}

@Composable
private fun Round(icon: ImageVector, description: String, onClick: () -> Unit) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier.size(44.dp).clip(CircleShape).background(GrabbitColors.Accent).clickable(role = Kind.Button, onClick = onClick),
    ) { Icon(icon, contentDescription = description, tint = GrabbitColors.AccentText, modifier = Modifier.size(22.dp)) }
}

@Composable
private fun Tool(icon: ImageVector, description: String, onClick: () -> Unit, enabled: Boolean = true) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier.size(48.dp).clip(CircleShape).clickable(enabled = enabled, role = Kind.Button, onClick = onClick),
    ) {
        Icon(icon, contentDescription = description, tint = GrabbitColors.Text.copy(alpha = if (enabled) 1f else 0.35f), modifier = Modifier.size(26.dp))
    }
}

@Composable
private fun Notice(text: String, color: Color) {
    Text(
        text,
        style = MaterialTheme.typography.labelMedium,
        color = color,
        maxLines = 3,
        overflow = TextOverflow.Ellipsis,
        modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp),
    )
}

/** The source: a line to write on. The button adds what is there, or opens the sheet for several links. */
@Composable
private fun LinkField(value: String, onChange: (String) -> Unit, onAdd: () -> Unit, modifier: Modifier = Modifier) {
    val ink = GrabbitColors.Text
    BasicTextField(
        value = value,
        onValueChange = onChange,
        singleLine = true,
        textStyle = MaterialTheme.typography.titleLarge.copy(color = ink, fontWeight = FontWeight.SemiBold),
        cursorBrush = SolidColor(ink),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
        keyboardActions = KeyboardActions(onGo = { onAdd() }),
        modifier = modifier.semantics { contentDescription = "Link to download" },
        decorationBox = { field ->
            Row(
                Modifier.defaultMinSize(minHeight = 48.dp).drawBehind {
                    val y = size.height - 1.dp.toPx()
                    drawLine(ink, Offset(0f, y), Offset(size.width, y), 2.dp.toPx(), StrokeCap.Round)
                },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
                    if (value.isEmpty()) Text("Paste a link", style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.SemiBold), color = ink, maxLines = 1)
                    field()
                }
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier.size(48.dp).clip(CircleShape).clickable(role = Kind.Button, onClick = onAdd),
                ) {
                    val full = value.isNotBlank()
                    Box(
                        Modifier.size(34.dp).background(if (full) ink else Color.Transparent, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) { Icon(Icons.Default.Add, contentDescription = "Add links", tint = if (full) GrabbitColors.Bg else ink) }
                }
            }
        },
    )
}
