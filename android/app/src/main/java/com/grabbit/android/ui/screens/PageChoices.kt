package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.browser.GeckoEngine
import com.grabbit.android.browser.HiddenPage
import com.grabbit.android.browser.ReadablePage
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.PageProbe
import com.grabbit.android.core.PastedLink
import com.grabbit.android.ui.common.InkButton
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.Ink
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.mozilla.geckoview.GeckoView

/** Queues the one quality picked from a page: the video, the page's address and the browser's User-Agent. */
class PagePick(val queue: (KvsPage.Item, String, String?) -> Unit)

/** Null where pages are not to be read. */
val LocalPagePick = staticCompositionLocalOf<PagePick?> { null }

/** One link's page being read: what the dialog shows. */
internal class PageRead(
    private val link: String,
    val quiet: Boolean,
    private val quality: Int,
    private val scope: CoroutineScope,
    private val newPage: (String) -> ReadablePage = ::HiddenPage,
    private val tick: suspend () -> Unit = { delay(1000) },
) {
    var page by mutableStateOf<ReadablePage?>(null)
        private set
    var step by mutableStateOf(PageProbe.Step.READING)
        private set
    var found by mutableStateOf<KvsPage.Item?>(null)
        private set
    var selected by mutableIntStateOf(0)
    var shown by mutableStateOf(false)
    /** Bumped to read the page again. */
    var attempt by mutableIntStateOf(0)
        private set
    private var foundAt = ""
    private var sending = false

    fun close() {
        shown = false
        page?.close()
        page = null
    }

    fun again() {
        close()
        found = null
        step = PageProbe.Step.READING
        attempt++
    }

    /** Loads the page and watches it until it has a video, fails or has had long enough. */
    suspend fun run() {
        if (found != null) return
        val current = newPage(link)
        page = current
        current.open()
        var total = 0
        var hidden = 0
        var sinceLoad: Int? = null
        var asking = 0
        var showed = false
        while (true) {
            tick()
            total++
            if (!current.loaded) sinceLoad = null
            if (!shown) {
                hidden++
                if (current.loaded) sinceLoad = (sinceLoad ?: -1) + 1
            }
            val at = current.url
            if (at != null && PastedLink.samePage(link, at)) {
                val video = PastedLink.video(current.ask("single") as? String, at)
                if (video != null) {
                    foundAt = at
                    selected = KvsResolver.pick(PageProbe.choices(video), quality.takeIf { it > 0 })
                        ?.let { PageProbe.choices(video).indexOf(it) } ?: 0
                    shown = false
                    found = video // the page stays, to read the link again when it is picked
                    return
                }
            }
            asking = if (PageProbe.asks(at, current.ask("page") as? String)) asking + 1 else 0
            step = PageProbe.step(total, hidden, sinceLoad, asking, current.failed)
            // Once only: a page the user has put away stays away.
            if (step == PageProbe.Step.ASKS && !quiet && !showed) {
                showed = true
                shown = true
            }
            if (step == PageProbe.Step.FAILED || step == PageProbe.Step.TIMED_OUT) return close()
        }
    }

    fun download(pick: PagePick, done: () -> Unit) {
        val video = found ?: return
        if (sending) return
        sending = true
        scope.launch {
            val chosen = PageProbe.choices(video)[selected]
            val fresh = PastedLink.video(page?.ask("single") as? String, foundAt)
            pick.queue(PageProbe.picked(video, chosen, fresh), foundAt, page?.userAgent)
            done()
        }
    }
}

/** Reads [link]'s page for as long as this is on screen. */
@Composable
internal fun rememberPageRead(link: String, quiet: Boolean, quality: Int): PageRead {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val read = remember(link) {
        GeckoEngine.runtime(context)
        PageRead(link, quiet, quality, scope)
    }
    DisposableEffect(read) { onDispose { read.close() } }
    LaunchedEffect(read, read.attempt) { read.run() }
    return read
}

/** The page's qualities, or a word on why there are none yet. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PageChoices(read: PageRead, ink: Ink) {
    val video = read.found
    if (video != null) {
        if (video.title.isNotBlank()) {
            Text(video.title, style = MaterialTheme.typography.titleSmall, color = ink.on, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(8.dp))
        }
        FlowRow(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            PageProbe.choices(video).forEachIndexed { index, variant ->
                val here = index == read.selected
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .defaultMinSize(minWidth = 48.dp, minHeight = 48.dp)
                        .clip(CircleShape)
                        .background(if (here) ink.on else Color.Transparent)
                        .clickable { read.selected = index }
                        .semantics { role = Role.RadioButton; selected = here }
                        .padding(horizontal = 14.dp),
                ) {
                    Text(
                        PastedLink.label(variant), style = MaterialTheme.typography.titleSmall,
                        color = if (!here) ink.on else if (ink.on == Color.White) ink.deep else Color.White,
                    )
                }
            }
        }
        Spacer(Modifier.height(18.dp))
        return
    }
    val ended = read.page == null && read.step != PageProbe.Step.READING
    // A link that downloads as it is gets no complaint when its page offers no choice.
    if (read.quiet && read.step != PageProbe.Step.READING) return
    Text(
        when (read.step) {
            PageProbe.Step.READING -> "Reading the page for its qualities…"
            PageProbe.Step.ASKS -> "The site asks for something first. Answer it on its page."
            PageProbe.Step.NOTHING -> "No video found on this page. If something on it is in the way, show the page."
            PageProbe.Step.TIMED_OUT -> "The page took too long."
            PageProbe.Step.FAILED -> "The page did not load."
        },
        style = MaterialTheme.typography.titleSmall, color = ink.on,
    )
    Spacer(Modifier.height(8.dp))
    if (ended) InkButton(ink, "Try again", read::again)
    else if (!read.quiet) InkButton(ink, "Show the page", { read.shown = true })
    Spacer(Modifier.height(18.dp))
    val page = read.page as? HiddenPage
    if (read.shown && page != null) ShownPage(page) { read.shown = false }
}

/** The page on screen, for what only the user can answer. Its site is named above it. */
@Composable
private fun ShownPage(page: HiddenPage, onHide: () -> Unit) {
    Dialog(onDismissRequest = onHide, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.fillMaxSize().background(GrabbitColors.Bg).safeDrawingPadding()) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(start = 16.dp, end = 4.dp)) {
                Text(
                    BrowserCompat.hostOf(page.url) ?: "Loading…",
                    style = MaterialTheme.typography.titleMedium, color = GrabbitColors.Text,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onHide) { Icon(Icons.Default.Close, "Hide the page", tint = GrabbitColors.Text) }
            }
            AndroidView(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                factory = {
                    GeckoView(it).apply {
                        setViewBackend(GeckoView.BACKEND_TEXTURE_VIEW)
                        coverUntilFirstPaint(android.graphics.Color.WHITE)
                        setSession(page.session)
                    }
                },
                onRelease = { it.releaseSession() },
            )
        }
    }
}
