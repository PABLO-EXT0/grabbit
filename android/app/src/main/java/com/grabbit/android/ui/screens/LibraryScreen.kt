package com.grabbit.android.ui.screens

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.core.Files
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.Choice
import com.grabbit.android.ui.common.Drift
import com.grabbit.android.ui.common.InkButton
import com.grabbit.android.ui.common.JobThumb
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.PaperItem
import com.grabbit.android.ui.common.PaperMenu
import com.grabbit.android.ui.common.Puddle
import com.grabbit.android.ui.common.Rope
import com.grabbit.android.ui.common.WordButton
import com.grabbit.android.ui.common.rememberDrift
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.Ink
import com.grabbit.android.ui.theme.inkFor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.sin
import kotlin.math.sqrt

internal enum class LibraryType(val label: String) {
    ALL("All"), VIDEO("Videos"), AUDIO("Music"), ARCHIVE("Archives"), DOCUMENT("Documents"), OTHER("Other");

    fun matches(category: String): Boolean = when (this) {
        ALL -> true
        VIDEO -> category == "Video"
        AUDIO -> category == "Audio"
        ARCHIVE -> category == "Archives"
        DOCUMENT -> category == "Documents"
        OTHER -> entries.none { it != ALL && it != OTHER && it.matches(category) }
    }
}

internal enum class LibraryOrder(val label: String) { NEWEST("Newest first"), NAME("By name"), LARGEST("Largest first") }

/** How many finished files each type has, in the order of the chips. */
internal fun libraryCounts(done: List<DownloadJob>): Map<LibraryType, Int> {
    val byCategory = done.groupingBy(JobList::categoryOf).eachCount()
    return LibraryType.entries.associateWith { type ->
        byCategory.entries.sumOf { (category, n) -> if (type.matches(category)) n else 0 }
    }
}

/** Finished files for the library, filtered and ordered. */
internal fun libraryJobs(
    jobs: List<DownloadJob>,
    type: LibraryType,
    site: String?,
    query: String,
    order: LibraryOrder,
): List<DownloadJob> {
    val needle = query.trim()
    val found = jobs.filter {
        it.status == JobStatus.DONE && type.matches(JobList.categoryOf(it)) &&
            (site == null || JobList.siteOf(it) == site) &&
            (needle.isEmpty() || it.title.contains(needle, true) || it.url.contains(needle, true) ||
                it.pageUrl?.contains(needle, true) == true)
    }
    return when (order) {
        LibraryOrder.NEWEST -> found.sortedByDescending { it.createdAt }
        LibraryOrder.NAME -> found.sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it.title })
        LibraryOrder.LARGEST -> found.sortedByDescending { it.totalBytes }
    }
}

/* The library's measures, in dp: the page's margin, between two files, and above a row. */
private const val SIDE = 16
private const val GAP = 12
private const val ABOVE = 22

/** Finished files afloat: every row is a rope of water with the files that lie on it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LibraryScreen(
    jobs: List<DownloadJob>,
    actions: JobActions,
    prompts: JobPrompts,
    onSelectJob: (DownloadJob) -> Unit,
    compressStatus: Map<Long, String> = emptyMap(),
    compressed: Set<String> = emptySet(),
    onCompress: ((List<DownloadJob>, CompressMode) -> Unit)? = null,
) {
    var type by rememberSaveable { mutableStateOf(LibraryType.ALL) }
    var order by rememberSaveable { mutableStateOf(LibraryOrder.NEWEST) }
    var site by rememberSaveable { mutableStateOf<String?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    var openId by rememberSaveable { mutableStateOf<Long?>(null) }
    // A running download renews the job list many times a second; the finished ones rarely change.
    val finished = settled(remember(jobs) { jobs.filter { it.status == JobStatus.DONE || it.status == JobStatus.CANCELLED } })
    val done = remember(finished) { finished.filter { it.status == JobStatus.DONE } }
    val counts = remember(done) { libraryCounts(done) }
    val sites = remember(done) { done.map(JobList::siteOf).filter { it.isNotEmpty() }.distinct().sorted() }
    val bytes = remember(done) { done.sumOf { it.totalBytes.coerceAtLeast(0) } }
    val shown = remember(done, type, site, query, order) { libraryJobs(done, type, site, query, order) }
    val drift = rememberDrift()
    val list = rememberLazyListState()
    LaunchedEffect(drift, list) {
        snapshotFlow { list.firstVisibleItemIndex to list.firstVisibleItemScrollOffset }.collect { drift.wake() }
    }

    BigPage {
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val columns = ((maxWidth.value - 2 * SIDE + GAP) / (160 + GAP)).toInt().coerceAtLeast(2)
            val width = (maxWidth - (2 * SIDE).dp - (GAP * (columns - 1)).dp) / columns
            LazyColumn(state = list, contentPadding = PaddingValues(bottom = 24.dp), modifier = Modifier.fillMaxSize()) {
                item(key = "head") {
                    Column(Modifier.padding(top = 12.dp, bottom = 4.dp)) {
                        PageTitle(
                            "Library",
                            plural(done.size, "file") + if (bytes > 0) ", ${Categories.formatBytes(bytes)}" else "",
                            Modifier.padding(horizontal = SIDE.dp),
                        )
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .horizontalScroll(rememberScrollState())
                                .selectableGroup()
                                .padding(start = 4.dp, end = SIDE.dp, top = 6.dp),
                        ) {
                            LibraryType.entries.forEach { t ->
                                val n = counts[t] ?: 0
                                if (n > 0 || t == LibraryType.ALL || t == type) Choice(t.label, t == type, count = n) { type = t }
                            }
                        }
                        LineField(
                            query, { query = it }, "Search",
                            Modifier.fillMaxWidth().padding(horizontal = SIDE.dp),
                            icon = Icons.Default.Search, clearable = true,
                        )
                        FlowRow(
                            Modifier.fillMaxWidth().padding(horizontal = SIDE.dp).padding(top = 4.dp),
                            horizontalArrangement = Arrangement.spacedBy(20.dp),
                        ) {
                            Picker(site ?: "All sites") { close ->
                                PaperItem("All sites") { site = null; close() }
                                sites.forEach { name -> PaperItem(name) { site = name; close() } }
                            }
                            Picker(order.label) { close ->
                                LibraryOrder.entries.forEach { o -> PaperItem(o.label) { order = o; close() } }
                            }
                            WordButton("Clear list", { prompts.remove(finished, clearing = true) }, enabled = finished.isNotEmpty())
                        }
                    }
                }
                if (shown.isEmpty()) {
                    item(key = "none") {
                        Text(
                            if (done.isEmpty()) "Nothing here yet. Finished downloads drift down to this place."
                            else "Nothing here matches.",
                            style = MaterialTheme.typography.headlineSmall,
                            color = GrabbitColors.Text,
                            modifier = Modifier.padding(horizontal = SIDE.dp, vertical = 32.dp),
                        )
                    }
                }
                items((shown.size + columns - 1) / columns, key = { row -> shown[row * columns].id }) { row ->
                    val here = shown.subList(row * columns, minOf(shown.size, (row + 1) * columns))
                    Afloat(row, here, width, drift, actions, prompts, compressStatus, onSelectJob) { openId = it.id }
                }
            }
        }
    }

    done.firstOrNull { it.id == openId }?.let { job ->
        LibraryPuddle(job, actions, prompts, compressStatus[job.id], compressed, onCompress, onSelectJob) { openId = null }
    }
}

/** [value], but the earlier list as long as the new one says the same. */
@Composable
private fun <T> settled(value: List<T>): List<T> {
    val held = remember { arrayOf(value) }
    if (held[0] != value) held[0] = value
    return held[0]
}

@Composable
private fun Picker(label: String, items: @Composable (close: () -> Unit) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        WordButton("$label \u25BE", { open = true })
        PaperMenu(open, { open = false }) { items { open = false } }
    }
}

/** A rope of water and the files that float on it. */
@Composable
private fun Afloat(
    row: Int,
    jobs: List<DownloadJob>,
    width: Dp,
    drift: Drift,
    actions: JobActions,
    prompts: JobPrompts,
    compressStatus: Map<Long, String>,
    onSelectJob: (DownloadJob) -> Unit,
    onOpen: (DownloadJob) -> Unit,
) {
    val rope = remember(row) { Rope(row) }
    val high = width * 9 / 16
    val inks = remember(jobs) { jobs.map { inkFor(JobList.siteOf(it)) }.distinct() }
    val glint = if (GrabbitColors.Night) Color.White.copy(alpha = 0.8f) else Color.White
    Row(
        horizontalArrangement = Arrangement.spacedBy(GAP.dp),
        modifier = Modifier
            .fillMaxWidth()
            .drawBehind { with(rope) { draw(drift.seconds.value, (ABOVE.dp + high - 6.dp).toPx(), inks, glint) } }
            .padding(start = SIDE.dp, end = SIDE.dp, top = ABOVE.dp, bottom = 10.dp),
    ) {
        jobs.forEachIndexed { column, job ->
            Boat(
                job, column, row, width, rope, drift, actions, prompts, compressStatus[job.id],
                onSelect = { onSelectJob(job) },
                onOpen = { onOpen(job) },
            )
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Boat(
    job: DownloadJob,
    column: Int,
    row: Int,
    width: Dp,
    rope: Rope,
    drift: Drift,
    actions: JobActions,
    prompts: JobPrompts,
    compressing: String?,
    onSelect: () -> Unit,
    onOpen: () -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    val touch = remember { MutableInteractionSource() }
    val pressed by touch.collectIsPressedAsState()
    val size by animateFloatAsState(if (pressed) 0.95f else 1f, spring(dampingRatio = 0.45f, stiffness = 420f), label = "press")
    val left = SIDE + column * (width.value + GAP)
    LaunchedEffect(pressed) {
        if (pressed) {
            drift.wake()
            rope.push(left + width.value / 2, drift.seconds.value)
        }
    }
    Column(
        Modifier
            .width(width)
            .combinedClickable(
                interactionSource = touch,
                indication = null,
                role = Role.Button,
                onClick = onOpen,
                onClickLabel = "Look closer",
                onLongClick = { menu = true },
                onLongClickLabel = "More",
            ),
    ) {
        Box {
            JobThumb(
                job,
                Modifier.fillMaxWidth().aspectRatio(16f / 9f).graphicsLayer {
                    val now = drift.seconds.value
                    val at = left + width.value / 2
                    translationY = (bob(job.id, column, row, now) + rope.sway(at, now) * 0.7f).dp.toPx()
                    val lean = rope.sway(at + width.value / 2, now) - rope.sway(at - width.value / 2, now)
                    rotationZ = (lean * 0.12f).coerceIn(-3f, 3f) + sin(job.id * 7.3f) * 1.1f
                    scaleX = size
                    scaleY = size
                },
            )
            JobMenu(
                job, actions, prompts,
                onSelect = onSelect,
                onDetails = { prompts.details = job },
                open = menu,
                onOpenChange = { menu = it },
            ) { }
        }
        // Room for the water, which the words stay clear of.
        Text(
            job.title,
            style = MaterialTheme.typography.titleSmall,
            color = GrabbitColors.Text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(top = 30.dp),
        )
        Text(
            if (compressing == "Waiting\u2026" || compressing == "Compressing\u2026") "Making it smaller"
            else listOfNotNull(Words.quality(job), job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes)).joinToString(", "),
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.Medium,
            color = GrabbitColors.Muted,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

/** A file's own rocking, in dp: slow, small, and out of step with its neighbours. */
internal fun bob(id: Long, column: Int, row: Int, seconds: Float): Float =
    2.6f * sin(seconds * 0.9f + column * 1.3f + row) + 4.5f * sin(id * 4.7f)

/** One finished file held in a pool of its site's ink. */
@Composable
private fun LibraryPuddle(
    job: DownloadJob,
    actions: JobActions,
    prompts: JobPrompts,
    compressing: String?,
    compressed: Set<String>,
    onCompress: ((List<DownloadJob>, CompressMode) -> Unit)?,
    onSelectJob: (DownloadJob) -> Unit,
    onClose: () -> Unit,
) {
    val ink = remember(job.url, job.pageUrl) { inkFor(JobList.siteOf(job)) }
    val context = LocalContext.current
    val there by produceState(true, job.id, job.filePath) {
        value = withContext(Dispatchers.IO) { job.filePath?.let { Files.exists(context, it) } ?: false }
    }
    Puddle(ink, job.title, onClose) {
        LibraryDetail(job, ink, there, actions, prompts, compressing, compressed, onCompress, onSelectJob, onClose)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ColumnScope.LibraryDetail(
    job: DownloadJob,
    ink: Ink,
    there: Boolean,
    actions: JobActions,
    prompts: JobPrompts,
    compressing: String?,
    compressed: Set<String>,
    onCompress: ((List<DownloadJob>, CompressMode) -> Unit)?,
    onSelectJob: (DownloadJob) -> Unit,
    onClose: () -> Unit,
) {
    var choosing by remember(job.id) { mutableStateOf(false) }
    val busy = compressing == "Waiting\u2026" || compressing == "Compressing\u2026"
    JobThumb(
        job,
        Modifier.padding(end = 44.dp).fillMaxWidth(if (choosing) 0.7f else 1f).aspectRatio(16f / 9f),
        small = false,
    )
    Spacer(Modifier.height(14.dp))
    Text(job.title, style = MaterialTheme.typography.headlineSmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
    Text(
        listOfNotNull(
            job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes),
            Words.quality(job),
            JobList.siteOf(job).takeIf { it.isNotEmpty() }?.let { "from $it" },
        ).joinToString(", "),
        style = MaterialTheme.typography.titleSmall,
        modifier = Modifier.padding(top = 5.dp),
    )
    job.filePath?.let {
        Text(
            it.substringAfterLast('/'),
            style = MaterialTheme.typography.bodySmall,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(top = 3.dp),
        )
    }
    if (compressing != null) {
        Text(
            compressStateLine(compressing, job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes) ?: "size not known"),
            style = MaterialTheme.typography.titleSmall,
            modifier = Modifier.padding(top = 8.dp),
        )
    }
    if (!there) {
        Text(
            "The file is no longer on this phone.",
            style = MaterialTheme.typography.titleMedium,
            modifier = Modifier.padding(top = 8.dp),
        )
    }
    Spacer(Modifier.height(16.dp))
    if (choosing && onCompress != null) {
        SmallerChoice(ink, onStart = { onCompress(listOf(job), it); choosing = false }, onBack = { choosing = false })
        return
    }
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        if (there) {
            InkButton(ink, "Open", { actions.open(job) }, main = true)
            InkButton(ink, "Send to", { prompts.sending = listOf(job) })
            InkButton(ink, "Share", { actions.share(listOf(job)) })
            if (onCompress != null && !busy && DownloadRules.compressCandidates(listOf(job), compressed) { true }.isNotEmpty()) {
                InkButton(ink, "Make smaller", { choosing = true })
            }
        } else {
            InkButton(ink, "Download again", { onClose(); actions.redownload(job) }, main = true)
        }
        WordButton(
            "Remove",
            { onClose(); prompts.remove(listOf(job)) },
            Modifier.padding(horizontal = 8.dp),
            color = ink.on,
        )
        JobMenu(job, actions, prompts, onSelect = { onClose(); onSelectJob(job) }, onDetails = { prompts.details = job }) { open ->
            WordButton("More", open, Modifier.padding(horizontal = 8.dp), color = ink.on)
        }
    }
}

private val SMALLER = listOf(
    CompressMode.LIGHT to "Looks the same",
    CompressMode.BALANCED to "Hardly any difference",
    CompressMode.SMALL to "Softer picture",
)

/** How much smaller: a drop for each choice, as big as its share of the picture's data. */
@Composable
private fun SmallerChoice(ink: Ink, onStart: (CompressMode) -> Unit, onBack: () -> Unit) {
    var pick by remember { mutableStateOf(CompressMode.BALANCED) }
    Row(Modifier.fillMaxWidth().selectableGroup(), verticalAlignment = Alignment.Bottom) {
        SMALLER.forEach { (mode, words) ->
            val on = mode == pick
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                modifier = Modifier
                    .weight(1f)
                    .clip(MaterialTheme.shapes.medium)
                    .selectable(selected = on, role = Role.RadioButton) { pick = mode }
                    .padding(vertical = 8.dp, horizontal = 2.dp),
            ) {
                val across = (72 * sqrt(mode.bitsPerPixel / CompressMode.LIGHT.bitsPerPixel)).dp
                Box(
                    Modifier.size(across).clip(CircleShape).background(if (on) ink.on else Color.Transparent)
                        .border(3.dp, ink.on, CircleShape),
                )
                Text(
                    mode.label,
                    style = MaterialTheme.typography.titleMedium,
                    textDecoration = if (on) TextDecoration.Underline else null,
                    modifier = Modifier.padding(top = 8.dp),
                )
                Text(words, style = MaterialTheme.typography.labelSmall, textAlign = TextAlign.Center)
            }
        }
    }
    Text(
        "Uses battery and takes a while. The file is only replaced if it shrinks.",
        style = MaterialTheme.typography.bodySmall,
        modifier = Modifier.padding(vertical = 8.dp),
    )
    Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        InkButton(ink, "Make it smaller", { onStart(pick) }, main = true)
        WordButton("Back", onBack, color = ink.on)
    }
}
