package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.ime
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.FormatListBulleted
import androidx.compose.material.icons.filled.MoreHoriz
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.core.Links
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import com.grabbit.android.ui.common.ClipboardBanner
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.OnPaper
import com.grabbit.android.ui.common.Paper
import com.grabbit.android.ui.common.WholeWords
import com.grabbit.android.ui.stage.JobPicture
import com.grabbit.android.ui.stage.Leader
import com.grabbit.android.ui.stage.MosaicImage
import com.grabbit.android.ui.stage.Tiles
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.stage.rememberPicture
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.GrabbitDisplay
import kotlinx.coroutines.delay

/** The job's segment rows, read again whenever its progress moves. */
@Composable
private fun rememberSegments(job: DownloadJob, load: suspend (Long) -> List<SegmentEntity>): List<SegmentEntity> {
    val rows by produceState(emptyList<SegmentEntity>(), job.id, job.downloadedBytes, job.status) {
        value = if (job.kind == JobKind.FILE && job.status != JobStatus.DONE) load(job.id) else emptyList()
    }
    return rows
}

/** The focused download fills the screen and sharpens as it arrives. */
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
    onOpenList: () -> Unit,
    onSelectJob: (DownloadJob) -> Unit,
) {
    val live = remember(jobs, siteOrder) { Words.live(jobs, siteOrder) }
    val job = Words.focus(jobs, live, focusId)
    var draft by rememberSaveable { mutableStateOf("") }
    var adding by rememberSaveable { mutableStateOf(false) }
    val speed = jobs.filter { it.status == JobStatus.RUNNING }.sumOf { it.speedBytesPerSec }
    val compact = LocalConfiguration.current.screenHeightDp < 700
    val short = LocalConfiguration.current.screenHeightDp < 500
    val keyboardUp = WindowInsets.ime.getBottom(LocalDensity.current) > 0

    // When the download being watched finishes, move on to the next one after a moment.
    var watched by remember { mutableStateOf<Long?>(null) }
    val othersLive by rememberUpdatedState(live.any { it.status == JobStatus.RUNNING })
    LaunchedEffect(job?.id, job?.status) {
        if (job?.status == JobStatus.RUNNING) watched = job.id
        else if (job != null && job.status == JobStatus.DONE && watched == job.id) {
            delay(6000)
            if (othersLive) onFocus(null)
        }
    }

    val step by rememberUpdatedState { by: Int ->
        val index = live.indexOfFirst { it.id == job?.id }
        live.getOrNull(if (index < 0) 0 else index + by)?.let { onFocus(it.id) }
        Unit
    }

    Box(Modifier.fillMaxSize().background(GrabbitColors.Bg)) {
        val segments = job?.let { key(it.id) { rememberSegments(it, loadSegments) } }.orEmpty()
        Stage(job, segments)
        Box(
            Modifier.fillMaxSize().background(
                Brush.verticalGradient(
                    0f to Color(0xB80B090E), 0.17f to Color(0x000B090E), 0.24f to Color(0x000B090E),
                    0.42f to Color(0x8C0B090E), 0.56f to Color(0xC70B090E), 0.74f to GrabbitColors.Bg,
                )
            )
        )

        Column(
            Modifier.fillMaxSize().statusBarsPadding().windowInsetsPadding(
                WindowInsets.systemBars.union(WindowInsets.displayCutout).only(WindowInsetsSides.Horizontal)
            )
        ) {
            Row(
                Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Grabbit", style = MaterialTheme.typography.titleLarge, color = GrabbitColors.Text)
                // Short screens have no height to spare: the field moves up here, above any keyboard too.
                if (short) LinkField(draft, { draft = it }, { adding = true }, Modifier.weight(1f))
                else Spacer(Modifier.weight(1f))
                if (speed > 0) {
                    Text(
                        "${Categories.formatBytes(speed)}/s",
                        style = MaterialTheme.typography.titleSmall.copy(fontFeatureSettings = "tnum"),
                        color = GrabbitColors.Text,
                    )
                }
                FlatButton("List", onOpenList, icon = Icons.Default.FormatListBulleted, description = "All downloads")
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

            BoxWithConstraints(
                Modifier.weight(1f).fillMaxWidth().pointerInput(Unit) {
                    var moved = 0f
                    detectHorizontalDragGestures(
                        onDragStart = { moved = 0f },
                        onDragEnd = { if (moved < -64.dp.toPx()) step(1) else if (moved > 64.dp.toPx()) step(-1) },
                    ) { _, by -> moved += by }
                }
            ) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .heightIn(min = maxHeight)
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalArrangement = Arrangement.Bottom,
                ) {
                    if (job == null) {
                        Text("Nothing on yet", style = MaterialTheme.typography.displaySmall, color = GrabbitColors.Text)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Paste a link and it plays out up here.",
                            style = MaterialTheme.typography.bodyLarge,
                            color = GrabbitColors.Text,
                        )
                        Spacer(Modifier.height(8.dp))
                    } else {
                        Focus(job, segments, actions, prompts, heldForWifi, compact, short, onSelectJob)
                    }
                }
            }

            // A short screen (landscape, or the keyboard up) keeps the room for the download and the field.
            if (!short && !keyboardUp) Strip(live, job?.id, onFocus)
            if (!short) {
                LinkField(
                    draft, { draft = it }, { adding = true },
                    Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp),
                )
            }
        }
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
        )
    }
}

/** The picture behind everything, cut into tiles that follow the file's bytes. */
@Composable
private fun Stage(job: DownloadJob?, segments: List<SegmentEntity>) {
    if (job == null) {
        val context = LocalContext.current
        val leader = remember { Leader.of(context, "grabbit", "", 720, 1280, 0.3f) }
        MosaicImage(leader, Tiles.WHOLE, Modifier.fillMaxSize())
        return
    }
    key(job.id) {
        val picture = rememberPicture(job, small = false, leaderSize = IntSize(720, 1280), leaderCentre = 0.3f)
        // Fit, not cover: the whole thumbnail shows, desktop-shaped or not. Set a little high, so a long title below does not cover it.
        MosaicImage(picture, Tiles.filled(job, segments), Modifier.fillMaxSize(), flash = true, fit = true, centreY = 0.3f)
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
        modifier = Modifier
            .padding(start = 16.dp, end = 16.dp, top = 6.dp)
            .background(Color(0xE60B090E), MaterialTheme.shapes.extraSmall)
            .padding(horizontal = 8.dp, vertical = 4.dp),
    )
}

@Composable
private fun Focus(
    job: DownloadJob,
    segments: List<SegmentEntity>,
    actions: JobActions,
    prompts: JobPrompts,
    heldForWifi: Boolean,
    compact: Boolean,
    short: Boolean,
    onSelectJob: (DownloadJob) -> Unit,
) {
    val site = JobList.siteOf(job)
    if (site.isNotEmpty()) {
        Text(site, style = MaterialTheme.typography.titleSmall, color = GrabbitColors.Text)
        Spacer(Modifier.height(4.dp))
    }
    WholeWords(
        job.title,
        if (compact) MaterialTheme.typography.headlineMedium else MaterialTheme.typography.displaySmall,
        GrabbitColors.Text,
        maxLines = 3,
    )
    Spacer(Modifier.height(if (compact) 4.dp else 8.dp))
    Text(
        Words.state(job, heldForWifi),
        style = MaterialTheme.typography.bodyLarge.copy(
            fontFeatureSettings = "tnum",
            fontWeight = if (job.status == JobStatus.FAILED) FontWeight.Bold else FontWeight.Normal,
        ),
        color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Text,
        maxLines = 3,
        overflow = TextOverflow.Ellipsis,
    )
    Spacer(Modifier.height(if (compact) 8.dp else 14.dp))

    Row(verticalAlignment = Alignment.Bottom) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 10.dp)) {
            val buttons: @Composable () -> Unit = {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    val main = mainAction(job, actions)
                    FlatButton(main.label, main.run, icon = main.icon, main = true)
                    JobMenu(job, actions, prompts, onSelect = { onSelectJob(job) }, onDetails = { prompts.details = job }) { open ->
                        FlatButton(null, open, icon = Icons.Default.MoreHoriz, description = "More for ${job.title}")
                    }
                }
            }
            val facts: @Composable () -> Unit = {
                Text(
                    Words.unbroken(Words.facts(job, segments.size)),
                    style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                    color = GrabbitColors.Text,
                )
            }
            if (short) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    buttons()
                    facts()
                }
            } else {
                buttons()
                facts()
            }
        }
        Row(Modifier.padding(start = 8.dp)) {
            val number = if (compact) 48.sp else 62.sp
            Text(
                "${Words.percent(job)}",
                fontFamily = GrabbitDisplay,
                fontWeight = FontWeight.Bold,
                fontSize = number,
                lineHeight = number,
                letterSpacing = (-2).sp,
                color = GrabbitColors.Text,
                maxLines = 1,
                modifier = Modifier.alignByBaseline(),
            )
            Text(
                "%",
                fontFamily = GrabbitDisplay,
                fontWeight = FontWeight.Bold,
                fontSize = if (compact) 18.sp else 22.sp,
                color = GrabbitColors.Text,
                modifier = Modifier.alignByBaseline(),
            )
        }
    }
    Spacer(Modifier.height(if (compact) 8.dp else 12.dp))
    Parts(job, segments)
}

/** One bar per connection, or one for the whole file. */
@Composable
private fun Parts(job: DownloadJob, segments: List<SegmentEntity>) {
    val shares = if (job.status != JobStatus.DONE && segments.isNotEmpty() && job.totalBytes > 0) {
        segments.sortedBy { it.startByte }.map {
            val length = (it.stopByte ?: job.totalBytes) - it.startByte
            if (length <= 0) 1f else (it.doneBytes.toFloat() / length).coerceIn(0f, 1f)
        }
    } else listOf(Words.percent(job) / 100f)
    Row(
        Modifier.fillMaxWidth().height(8.dp).semantics { contentDescription = "Each part is one connection" },
        horizontalArrangement = Arrangement.spacedBy(if (shares.size > 24) 1.dp else 4.dp),
    ) {
        shares.forEach { share ->
            Box(Modifier.weight(1f).fillMaxHeight().background(Color(0x38FFFFFF))) {
                if (share > 0f) Box(Modifier.fillMaxHeight().fillMaxWidth(share).background(GrabbitColors.Accent))
            }
        }
    }
}

/** Small pictures of everything that is not finished. */
@Composable
private fun Strip(live: List<DownloadJob>, focused: Long?, onFocus: (Long) -> Unit) {
    if (live.isEmpty()) return
    val state = rememberLazyListState()
    val index = live.indexOfFirst { it.id == focused }
    LaunchedEffect(focused) {
        if (index >= 0 && state.layoutInfo.visibleItemsInfo.none { it.index == index }) state.animateScrollToItem(index)
    }
    val compact = LocalConfiguration.current.screenHeightDp < 700
    val width = if (compact) 104.dp else 124.dp
    LazyRow(
        state = state,
        contentPadding = PaddingValues(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
    ) {
        items(live, key = { it.id }) { job ->
            val chosen = job.id == focused
            Box(
                Modifier
                    .size(width, width * 9 / 16)
                    .clip(MaterialTheme.shapes.extraSmall)
                    .clickable { onFocus(job.id) }
                    .semantics {
                        selected = chosen
                        contentDescription = job.title
                    }
            ) {
                JobPicture(
                    job,
                    Tiles.filled(job, emptyList()),
                    Modifier.fillMaxSize(),
                    grey = job.status == JobStatus.PAUSED,
                )
                if (chosen) Box(Modifier.fillMaxSize().border(3.dp, Paper, MaterialTheme.shapes.extraSmall))
                Text(
                    Words.tag(job),
                    style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                    color = if (job.status == JobStatus.FAILED) GrabbitColors.Danger else GrabbitColors.Text,
                    modifier = Modifier
                        .align(Alignment.BottomStart)
                        .padding(5.dp)
                        .background(Color(0xE00B090E), MaterialTheme.shapes.extraSmall)
                        .padding(horizontal = 6.dp),
                )
            }
        }
    }
}

@Composable
private fun LinkField(value: String, onChange: (String) -> Unit, onAdd: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier
            .fillMaxWidth()
            .background(Paper, MaterialTheme.shapes.small)
            .padding(4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        BasicTextField(
            value = value,
            onValueChange = onChange,
            singleLine = true,
            textStyle = MaterialTheme.typography.bodyLarge.copy(color = OnPaper),
            cursorBrush = SolidColor(OnPaper),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
            keyboardActions = KeyboardActions(onGo = { onAdd() }),
            modifier = Modifier.weight(1f).defaultMinSize(minHeight = 48.dp).padding(horizontal = 10.dp),
            decorationBox = { field ->
                Box(Modifier.defaultMinSize(minHeight = 48.dp), contentAlignment = Alignment.CenterStart) {
                    if (value.isEmpty()) {
                        Text("Paste a link", style = MaterialTheme.typography.bodyLarge, color = Color(0xFF645D6D))
                    }
                    field()
                }
            },
        )
        FlatButton("Add", onAdd, main = true, description = "Add links")
    }
}
