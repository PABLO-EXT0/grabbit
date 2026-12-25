package com.grabbit.android.ui.screens

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.os.Build
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.grabbit.android.browser.AddOns
import com.grabbit.android.browser.BrowserEvents
import com.grabbit.android.browser.GeckoEngine
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.BrowserOptions
import com.grabbit.android.core.ExtensionMessage
import com.grabbit.android.core.HeldAction
import com.grabbit.android.core.PageFile
import com.grabbit.android.core.PageLinks
import com.grabbit.android.core.VideoBridge
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.Page
import com.grabbit.android.core.PageVideos
import com.grabbit.android.core.SniffFilter
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.prefs.BrowserState
import com.grabbit.android.ui.MainViewModel
import com.grabbit.android.ui.SniffedMedia
import com.grabbit.android.ui.common.Ask
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.Square
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.SheetShape
import org.mozilla.geckoview.GeckoSession
import org.mozilla.geckoview.GeckoView

/** A download a page asked for that waits for the user's OK. */
private class PendingDownload(val title: String, val text: String, val confirm: () -> Unit)

/** Process-wide buffer shown by "Copy diagnostics" / "Share diagnostics" in the browser menu. */
private val diagnostics = GeckoEngine.diagnostics
private val kvsDiag = GeckoEngine.kvsDiagnostics

private fun kvsDiagnosticsText(): String {
    val pageUrl = GeckoEngine.tabs.active?.url
    return kvsDiag.render(pageUrl, GeckoEngine.pageMedia.forTap(pageUrl).map { it.url }) +
        com.grabbit.android.core.DirectDiagnostics.render()
}

private fun diagnosticsHeader(context: Context): String {
    val version = runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }
        .getOrNull().orEmpty()
    return "Grabbit $version | Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT}) | " +
        "${Build.MANUFACTURER} ${Build.MODEL} | GeckoView ${org.mozilla.geckoview.BuildConfig.MOZ_APP_VERSION} | " +
        "desktopSite=${BrowserOptions.desktopSite} videoButtons=${BrowserOptions.videoButtons} " +
        "requestSniffer=${BrowserOptions.requestSniffer}"
}

private fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

private fun copyDiagnostics(context: Context) {
    val text = diagnostics.dump(diagnosticsHeader(context), kvsDiagnosticsText())
    val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    clipboard.setPrimaryClip(ClipData.newPlainText("Grabbit diagnostics", text))
    Toast.makeText(context, "Diagnostics copied (${diagnostics.size()} lines)", Toast.LENGTH_SHORT).show()
}

private fun shareDiagnostics(context: Context) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, "Grabbit diagnostics")
        putExtra(Intent.EXTRA_TEXT, diagnostics.dump(diagnosticsHeader(context), kvsDiagnosticsText()))
    }
    val chooser = Intent.createChooser(send, "Share diagnostics").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(chooser) }
        .onFailure { Toast.makeText(context, "Cannot share diagnostics", Toast.LENGTH_SHORT).show() }
}

/** The page itself. Touches are only watched, never consumed: the Download button needs a real tap. */
private fun newGeckoView(context: Context, gate: (() -> TapGate)?): GeckoView = GeckoView(context).apply {
    // A SurfaceView would show through the app's other tabs, which only make this one transparent.
    setViewBackend(GeckoView.BACKEND_TEXTURE_VIEW)
    coverUntilFirstPaint(android.graphics.Color.WHITE)
    if (gate != null) {
        setOnTouchListener { _, ev ->
            val tapGate = gate()
            val now = android.os.SystemClock.uptimeMillis()
            when (ev.actionMasked) {
                android.view.MotionEvent.ACTION_DOWN -> tapGate.down(ev.x, ev.y, now)
                android.view.MotionEvent.ACTION_MOVE -> tapGate.move(ev.x, ev.y)
                android.view.MotionEvent.ACTION_UP -> tapGate.up(ev.x, ev.y, now)
                android.view.MotionEvent.ACTION_POINTER_DOWN,
                android.view.MotionEvent.ACTION_CANCEL -> tapGate.cancel()
            }
            false
        }
    }
}

private fun GeckoView.show(next: GeckoSession?) {
    if (session === next) return
    if (session != null) releaseSession()
    if (next != null) setSession(next)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BrowserSnifferScreen(
    currentUrl: String,
    currentTitle: String,
    sniffedMedia: List<SniffedMedia>,
    onPageChanged: (url: String, title: String?) -> Unit,
    onMediaSniffed: (mediaUrl: String, pageUrl: String, pageTitle: String, cookies: String?, ua: String?, headers: Map<String, String>, fromPrimaryView: Boolean) -> Unit,
    onDownloadSniffed: (SniffedMedia) -> Unit,
    onDownloadCurrentPage: (url: String, title: String) -> Unit,
    onDownloadVideo: (plan: BrowserCompat.VideoTapPlan, pageUrl: String, pageTitle: String, ua: String?, onResult: (String) -> Unit) -> Unit,
    onDownloadKvs: (items: List<KvsPage.Item>, pageUrl: String, pageTitle: String, ua: String?) -> Unit,
    onGetPlaylistFromPage: (url: String) -> Unit,
    /** A file link or a held element; [kind] null lets the queue work it out. */
    onDownloadLink: (url: String, name: String, kind: JobKind?, pageUrl: String?, ua: String?) -> Unit,
    onLinkCopied: (url: String) -> Unit,
    onClearSniffed: () -> Unit,
    onNukeSession: () -> Unit,
    browser: BrowserState,
    onVisit: (url: String, title: String) -> Unit,
    onToggleBookmark: (Page) -> Unit,
    onSetStartPage: (url: String) -> Unit,
    onClearHistory: () -> Unit,
    /** False while another tab is on top: the page stays alive underneath, its sheets and dialogs stay away. */
    visible: Boolean = true,
    /** Bumped when another tab asks this one to open [currentUrl]. */
    navToken: Int = 0,
    /** A pasted link opened here: ask for its quality once the page shows its video. */
    pastedLink: String? = null,
    onPastedDone: (downloaded: Boolean) -> Unit = {}
) {
    val context = LocalContext.current
    val runtime = remember { GeckoEngine.runtime(context) }
    // The first tab opens whatever the app last had here.
    remember(runtime) { if (GeckoEngine.tabs.tabs.isEmpty()) GeckoEngine.newTab(currentUrl) }
    val tabs = GeckoEngine.tabs
    val active = tabs.active
    val activeUrl = active?.url.orEmpty()
    val activeTitle = active?.title.orEmpty()
    val fullscreen = GeckoEngine.fullscreenTab != null
    val pageButtons = GeckoEngine.pageButtons[tabs.activeId]
    val videos = PageVideos.onPage(sniffedMedia, activeUrl, SniffedMedia::url, SniffedMedia::pageUrl)

    var addressInput by remember(tabs.activeId, activeUrl) {
        mutableStateOf(activeUrl.takeUnless { it == GeckoEngine.BLANK }.orEmpty())
    }
    var showSniffedSheet by remember { mutableStateOf(false) }
    var showMenu by remember { mutableStateOf(false) }
    var showBookmarks by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }
    var showTabs by remember { mutableStateOf(false) }
    var showAddOns by remember { mutableStateOf(false) }
    var confirmClear by remember { mutableStateOf(false) }
    // An off-site download the page asked for: nothing is queued until the user confirms (null = no dialog).
    var pending by remember { mutableStateOf<PendingDownload?>(null) }
    // The last real tap on each tab's page (main thread); every download a page asks for needs one.
    val tapGates = remember { HashMap<Long, TapGate>() }
    fun tapGate(tab: Long) =
        tapGates.getOrPut(tab) { TapGate(android.view.ViewConfiguration.get(context).scaledTouchSlop.toFloat()) }
    // Videos each tab's page has queued since it loaded.
    val kvsQueued = remember { HashMap<Long, Int>() }
    var videoButtonsOn by remember { mutableStateOf(BrowserOptions.videoButtons) }
    var desktopSite by remember { mutableStateOf(BrowserOptions.desktopSite) }
    var sniffer by remember { mutableStateOf(BrowserOptions.requestSniffer) }
    var autoplayTap by remember { mutableStateOf(BrowserOptions.autoplayNeedsTap) }
    val bookmarked = browser.bookmarks.any { it.url == activeUrl }
    val keyboard = LocalSoftwareKeyboardController.current

    // The engine outlives the screen; it must always call the newest callbacks.
    val visit by rememberUpdatedState(onVisit)
    val mediaSniffed by rememberUpdatedState(onMediaSniffed)
    val downloadVideo by rememberUpdatedState(onDownloadVideo)
    val downloadKvsItems by rememberUpdatedState(onDownloadKvs)
    val downloadLink by rememberUpdatedState(onDownloadLink)

    DisposableEffect(Unit) {
        GeckoEngine.events = object : BrowserEvents {
            override fun onVisit(url: String, title: String) = visit(url, title)

            override fun onMedia(media: ExtensionMessage.Media, userAgent: String?) {
                if (!BrowserOptions.requestSniffer || !SniffFilter.isMediaUrl(media.url)) return
                val title = GeckoEngine.tabs.tabs.firstOrNull { it.url == media.pageUrl }?.title
                mediaSniffed(
                    media.url, media.pageUrl, title ?: media.pageTitle, media.header("Cookie"), userAgent,
                    media.headers, true
                )
            }

            override fun onFile(tab: Long, file: PageFile, pageUrl: String?, userAgent: String?) {
                val tapped = tapGate(tab).consumeForFile(android.os.SystemClock.uptimeMillis())
                val kind = fileKind(file.url)
                val queue = { downloadLink(file.url, file.name, kind, pageUrl, userAgent) }
                if (!fileNeedsConfirm(file.url, file.name, pageUrl, tapped)) {
                    queue()
                } else if (pending == null) {
                    pending = PendingDownload(
                        "Download this file?",
                        "${file.name.ifBlank { "A file" }} from ${BrowserCompat.hostOf(file.url) ?: "an unknown address"}",
                        queue
                    )
                } else {
                    diagnostics.log("file", "ignored: dialog pending")
                }
            }

            override fun tappedForFile(tab: Long): Boolean =
                tapGate(tab).consumeForFile(android.os.SystemClock.uptimeMillis())

            override fun onPageStart(tab: Long) {
                tapGate(tab).reset()
                kvsQueued.remove(tab)
            }

            override fun onKvs(tab: Long, json: String, pageUrl: String, pageTitle: String, userAgent: String?) {
                val gate = tapGate(tab)
                val now = android.os.SystemClock.uptimeMillis()
                if (!gate.tappedWithin(now, BRIDGE_BATCH_WINDOW_MS)) {
                    diagnostics.log("kvs", "ignored: no tap on this page")
                    return
                }
                val parsed = KvsPage.parse(json, pageUrl)
                val room = KvsPage.MAX_ITEMS - (kvsQueued[tab] ?: 0)
                val items = parsed.take(maxOf(room, 0))
                diagnostics.log("kvs", "request items=${parsed.size} room=$room page=${BrowserCompat.hostOf(pageUrl)}")
                kvsDiag.recordTap('a', "in-page videos items=${parsed.size} (flashvars or page media)")
                if (parsed.size <= 1 && !gate.consume(now)) {
                    diagnostics.log("kvs", "single ignored: no recent tap")
                    return
                }
                if (parsed.isEmpty()) {
                    Toast.makeText(context, "No downloadable video found on this page.", Toast.LENGTH_LONG).show()
                    return
                }
                if (items.isEmpty()) {
                    Toast.makeText(context, "Download limit for this page reached. Reload the page to add more.", Toast.LENGTH_LONG).show()
                    return
                }
                val requested = GeckoEngine.pageMedia.forTap(pageUrl).map { it.url }
                val offSite = items.flatMap { it.variants }.map { it.url }
                    .filter { needsConfirm(it, pageUrl, requested) }
                    .mapNotNull { BrowserCompat.hostOf(it) }.distinct()
                val queue = {
                    val left = KvsPage.MAX_ITEMS - (kvsQueued[tab] ?: 0)
                    val chosen = items.take(maxOf(left, 0))
                    if (chosen.isNotEmpty()) {
                        kvsQueued[tab] = (kvsQueued[tab] ?: 0) + chosen.size
                        downloadKvsItems(chosen, pageUrl, pageTitle, userAgent)
                    }
                }
                if (parsed.size == 1 && offSite.isEmpty()) {
                    queue()
                } else if (pending == null) {
                    val what = if (items.size == 1) "this video" else "${items.size} videos"
                    val from = if (offSite.isEmpty()) BrowserCompat.hostOf(pageUrl) ?: "this site"
                    else offSite.take(3).joinToString(", ")
                    pending = PendingDownload(
                        if (items.size == 1) "Download from another site?" else "Download videos?",
                        "Download $what from $from?",
                        queue
                    )
                } else {
                    diagnostics.log("kvs", "ignored: dialog pending")
                }
            }

            override fun onTap(tap: ExtensionMessage.Tap, pageUrl: String, pageTitle: String, userAgent: String?) {
                if (!tapGate(GeckoEngine.tabs.activeId).consume(android.os.SystemClock.uptimeMillis())) {
                    diagnostics.log("videobtn", "ignored: no recent tap")
                    return
                }
                val entries = GeckoEngine.pageMedia.forTap(pageUrl)
                val recorded = entries.map { it.url }
                val decision = BrowserCompat.decideTap(
                    tap.src, pageUrl, tap.permalink, tap.candidates, recorded, kvsDiag.isKvsPage(),
                    entries.mapNotNull { e -> e.size?.let { e.url to it } }.toMap()
                )
                val plan = decision.plan
                kvsDiag.recordTap(decision.step, decision.why)
                diagnostics.log("videobtn", "decision ${decision.step} ${decision.why}")
                if (BrowserCompat.isFacebookFamilyHost(BrowserCompat.hostOf(pageUrl))) {
                    val chosen = (plan as? BrowserCompat.VideoTapPlan.Page)?.url
                    diagnostics.videoPick(chosen, listOfNotNull(tap.permalink) + tap.candidates + pageUrl)
                }
                if (plan is BrowserCompat.VideoTapPlan.Unresolved) {
                    Toast.makeText(
                        context,
                        "Couldn't tell which video this is. Tap the video to open it, then try again.",
                        Toast.LENGTH_LONG
                    ).show()
                    return
                }
                // The page title of a Facebook feed is just "Facebook"; the video's own label is better.
                val title = tap.label.ifBlank { pageTitle.takeUnless { it.startsWith("Facebook") }.orEmpty() }
                    .ifBlank { pageTitle }
                val queue = {
                    try {
                        downloadVideo(plan, pageUrl, title, userAgent) { diagnostics.log("videobtn", "result $it") }
                    } catch (e: Exception) {
                        diagnostics.log("videobtn", "enqueue error ${e::class.simpleName} ${e.message}")
                        Toast.makeText(context, "Download failed: ${e.message}", Toast.LENGTH_LONG).show()
                    }
                }
                val target = when (plan) {
                    is BrowserCompat.VideoTapPlan.Direct -> plan.url
                    is BrowserCompat.VideoTapPlan.Page -> plan.url
                    else -> null
                }
                val requested = if (plan is BrowserCompat.VideoTapPlan.Direct) recorded else emptyList()
                if (target == null || !needsConfirm(target, pageUrl, requested)) {
                    queue()
                } else if (pending == null) {
                    pending = PendingDownload(
                        "Download from another site?",
                        "This page asks to download from ${BrowserCompat.hostOf(target) ?: "an unknown address"}.",
                        queue
                    )
                }
            }
        }
        onDispose { GeckoEngine.events = null }
    }

    // The rest of the app reads the address and title of the tab on screen from the view model.
    LaunchedEffect(tabs.activeId, activeUrl, activeTitle) {
        if (activeUrl.isNotBlank() && activeUrl != GeckoEngine.BLANK) {
            onPageChanged(activeUrl, activeTitle.ifBlank { null })
        }
    }
    var handledNavToken by remember { mutableIntStateOf(navToken) }
    LaunchedEffect(navToken) {
        if (navToken != handledNavToken) {
            handledNavToken = navToken
            GeckoEngine.load(GeckoEngine.tabs.activeId, currentUrl)
        }
    }

    BackHandler(enabled = visible && active?.canGoBack == true) { GeckoEngine.activeSession?.goBack() }
    BackHandler(enabled = visible && fullscreen) { GeckoEngine.activeSession?.exitFullScreen() }
    // A full-screen video also hides the system bars.
    LaunchedEffect(fullscreen, visible) {
        val window = context.findActivity()?.window ?: return@LaunchedEffect
        val bars = WindowCompat.getInsetsController(window, window.decorView)
        if (fullscreen && visible) {
            bars.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            bars.hide(WindowInsetsCompat.Type.systemBars())
        } else {
            bars.show(WindowInsetsCompat.Type.systemBars())
        }
    }

    fun navigateTo(raw: String) {
        val trimmed = raw.trim()
        val url = when {
            trimmed.startsWith("http://") || trimmed.startsWith("https://") -> trimmed
            "." in trimmed && " " !in trimmed -> "https://$trimmed"
            else -> "https://duckduckgo.com/?q=${android.net.Uri.encode(trimmed)}"
        }
        addressInput = url
        onPageChanged(url, null)
        GeckoEngine.load(GeckoEngine.tabs.activeId, url)
        keyboard?.hide()
    }

    val home = browser.startPage ?: MainViewModel.DEFAULT_BROWSER_URL

    fun nukeBrowserData() {
        GeckoEngine.clearData()
        onClearSniffed()
        onClearHistory()
        onNukeSession()
        Toast.makeText(context, "Browser data cleared", Toast.LENGTH_SHORT).show()
    }

    fun toggle(name: String, value: Any, apply: () -> Unit) {
        apply()
        diagnostics.log("option", "$name=$value")
        GeckoEngine.settingsChanged()
    }

    BigPage {
        Column(Modifier.fillMaxSize()) {
            if (!fullscreen) {
                BrowserBar(
                    address = addressInput,
                    onAddressChange = { addressInput = it },
                    onGo = { navigateTo(addressInput) },
                    progress = active?.progress ?: 0,
                    canGoBack = active?.canGoBack == true,
                    canGoForward = active?.canGoForward == true,
                    onBack = { GeckoEngine.activeSession?.goBack() },
                    onForward = { GeckoEngine.activeSession?.goForward() },
                    onReload = { GeckoEngine.activeSession?.reload() },
                    bookmarked = bookmarked,
                    onBookmark = { onToggleBookmark(Page(activeUrl, activeTitle)) },
                    tabCount = tabs.tabs.size,
                    onTabs = {
                        keyboard?.hide()
                        showTabs = true
                    },
                    menu = BrowserMenu(
                        expanded = showMenu,
                        onExpand = { showMenu = it },
                        page = listOf(
                            "Videos on this page (${videos.size})" to { showSniffedSheet = true },
                            "Choose from this playlist" to { onGetPlaylistFromPage(activeUrl) }
                        ),
                        places = listOf(
                            "New tab" to { GeckoEngine.newTab(home) },
                            "Add-ons" to { showAddOns = true },
                            "Home" to { navigateTo(home) },
                            "Set as start page" to { onSetStartPage(activeUrl) },
                            "Bookmarks" to { showBookmarks = true },
                            "History" to { showHistory = true }
                        ),
                        tools = listOf(
                            "Clear browser data…" to { confirmClear = true },
                            "Copy diagnostics" to { copyDiagnostics(context) },
                            "Share diagnostics" to { shareDiagnostics(context) }
                        ),
                        // Read when the menu is drawn, so each label shows the current value.
                        settings = listOf(
                            "Video buttons: ${BrowserOptions.onOff(videoButtonsOn)}" to {
                                videoButtonsOn = !videoButtonsOn
                                toggle("videoButtons", videoButtonsOn) { BrowserOptions.videoButtons = videoButtonsOn }
                            },
                            "Desktop site: ${BrowserOptions.onOff(desktopSite)}" to {
                                desktopSite = !desktopSite
                                toggle("desktopSite", desktopSite) { BrowserOptions.desktopSite = desktopSite }
                            },
                            "Request sniffer: ${BrowserOptions.onOff(sniffer)}" to {
                                sniffer = !sniffer
                                toggle("requestSniffer", sniffer) { BrowserOptions.requestSniffer = sniffer }
                            },
                            "Autoplay needs tap: ${BrowserOptions.onOff(autoplayTap)}" to {
                                autoplayTap = !autoplayTap
                                toggle("autoplayNeedsTap", autoplayTap) { BrowserOptions.autoplayNeedsTap = autoplayTap }
                            }
                        )
                    )
                )
            }
            Box(Modifier.weight(1f).fillMaxWidth().clipToBounds()) {
                AndroidView(
                    modifier = Modifier.fillMaxSize(),
                    factory = { newGeckoView(it) { tapGate(GeckoEngine.tabs.activeId) } },
                    update = { view -> view.show(GeckoEngine.session(tabs.activeId)) },
                    onRelease = { it.show(null) }
                )
            }
            // One download button per page: where the page draws its own, the app adds none.
            if (videos.isNotEmpty() && pageButtons == null && !fullscreen) {
                VideosButton(videos.size) { showSniffedSheet = true }
            }
        }
    }

    @Composable
    fun sheet(onDismiss: () -> Unit, content: @Composable () -> Unit) {
        ModalBottomSheet(
            onDismissRequest = onDismiss,
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = GrabbitColors.Bg,
            contentColor = GrabbitColors.Text,
            scrimColor = GrabbitColors.Scrim,
            shape = SheetShape
        ) { content() }
    }

    GeckoEngine.held?.takeIf { visible }?.let { element ->
        sheet({ GeckoEngine.held = null }) {
            HeldSheet(PageLinks.actions(element)) { action ->
                GeckoEngine.held = null
                val tab = GeckoEngine.tabs.activeId
                when (action.kind) {
                    HeldAction.Kind.DOWNLOAD_LINK ->
                        downloadLink(action.url, "", heldLinkKind(action.url), activeUrl, GeckoEngine.userAgent())
                    HeldAction.Kind.DOWNLOAD_MEDIA -> downloadLink(
                        action.url, PageLinks.fileName(action.url, null), fileKind(action.url), activeUrl,
                        GeckoEngine.userAgent()
                    )
                    HeldAction.Kind.OPEN -> GeckoEngine.newTab(action.url, opener = tab)
                    HeldAction.Kind.COPY -> {
                        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        clipboard.setPrimaryClip(ClipData.newPlainText("Link", action.url))
                        onLinkCopied(action.url)
                        Toast.makeText(context, "Link copied", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
    }

    if (visible && showTabs) {
        sheet({ showTabs = false }) {
            TabSheet(
                tabs,
                onSelect = {
                    GeckoEngine.select(it)
                    showTabs = false
                },
                onClose = GeckoEngine::close,
                onNew = {
                    GeckoEngine.newTab(home)
                    showTabs = false
                }
            )
        }
    }

    if (visible && showAddOns) {
        sheet({ showAddOns = false }) {
            AddOnSheet(
                GeckoEngine.addOns,
                onBrowse = {
                    showAddOns = false
                    GeckoEngine.newTab(AddOns.STORE_URL)
                },
                onDismiss = { showAddOns = false }
            )
        }
    }

    if (visible && showBookmarks) {
        PageListSheet(
            title = "Bookmarks",
            pages = browser.bookmarks,
            emptyText = "Tap the star to keep a page here.",
            onOpen = { navigateTo(it.url) },
            onRemove = onToggleBookmark,
            onDismiss = { showBookmarks = false }
        )
    }

    if (visible && showHistory) {
        PageListSheet(
            title = "History",
            pages = browser.history,
            emptyText = "Pages you visit show up here.",
            onOpen = { navigateTo(it.url) },
            onRemove = null,
            onDismiss = { showHistory = false }
        )
    }

    PastedQualities(pastedLink, { GeckoEngine.activePage }, visible) { chosen, url ->
        if (chosen != null) downloadKvsItems(listOf(chosen), url, GeckoEngine.tabs.active?.title.orEmpty(), GeckoEngine.userAgent())
        onPastedDone(chosen != null)
    }

    pending?.takeIf { visible }?.let { asked ->
        Ask(
            asked.title,
            yes = "Download",
            onYes = {
                pending = null
                asked.confirm()
            },
            onClose = { pending = null }
        ) { Text(asked.text) }
    }

    if (visible && confirmClear) {
        Ask(
            "Clear browser data?",
            yes = "Clear data",
            onYes = {
                confirmClear = false
                nukeBrowserData()
            },
            onClose = { confirmClear = false }
        ) { Text("Removes history, cookies and site data, and closes the tabs, so you are signed out of sites. Bookmarks, add-ons and downloads stay.") }
    }

    // A page's alert or list, and the question before an add-on is installed.
    GeckoEngine.prompt?.takeIf { visible }?.let { PromptDialog(it) { GeckoEngine.prompt = null } }

    val popup = GeckoEngine.addOns.popup
    if (visible && popup != null) {
        Dialog(
            onDismissRequest = GeckoEngine.addOns::closePopup,
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                color = GrabbitColors.Bg,
                shape = Square,
                modifier = Modifier.fillMaxWidth(0.95f).fillMaxHeight(0.85f)
            ) {
                Column(modifier = Modifier.fillMaxSize()) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp)
                    ) {
                        Text(
                            "Add-on",
                            style = MaterialTheme.typography.titleSmall,
                            color = GrabbitColors.Text,
                            modifier = Modifier.weight(1f)
                        )
                        IconButton(onClick = GeckoEngine.addOns::closePopup) {
                            Icon(Icons.Default.Close, contentDescription = "Close add-on", tint = GrabbitColors.Muted)
                        }
                    }
                    AndroidView(
                        factory = { newGeckoView(it, null) },
                        update = { it.show(popup) },
                        onRelease = { it.show(null) },
                        modifier = Modifier.fillMaxSize()
                    )
                }
            }
        }
    }

    if (visible && showSniffedSheet) {
        ModalBottomSheet(
            onDismissRequest = { showSniffedSheet = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = GrabbitColors.Bg,
            contentColor = GrabbitColors.Text,
            scrimColor = GrabbitColors.Scrim,
            shape = SheetShape,
            dragHandle = null
        ) {
            VideoSheet(
                videos = videos.map { item ->
                    FoundVideo(
                        media = item,
                        title = item.title.ifBlank { BrowserCompat.hostOf(item.url).orEmpty().ifBlank { "Detected video" } },
                        format = sniffedFormatLabel(item),
                        quality = sniffedQualityLabel(item.url),
                        host = BrowserCompat.hostOf(item.url).orEmpty()
                    )
                },
                site = BrowserCompat.hostOf(activeUrl).orEmpty(),
                onDownload = {
                    onDownloadSniffed(it)
                    showSniffedSheet = false
                },
                // A list of videos is not one video: only "Choose from this playlist" fits it.
                onDownloadPage = if (pageButtons?.contains("listing") == true) null else {
                    {
                        onDownloadCurrentPage(activeUrl, activeTitle)
                        showSniffedSheet = false
                    }
                },
                onPlaylist = {
                    showSniffedSheet = false
                    onGetPlaylistFromPage(activeUrl)
                },
                onClear = onClearSniffed,
                onClose = { showSniffedSheet = false }
            )
        }
    }
}

/** A playlist address is a stream; anything else a page hands over is a plain file. */
private fun fileKind(url: String): JobKind {
    val ext = SniffFilter.extOf(url)
    return if (ext == "m3u8" || ext == "mpd") JobKind.STREAM else JobKind.FILE
}

/** A held link may be a web page, which the queue reads for its video; a known file is fetched as it is. */
private fun heldLinkKind(url: String): JobKind? =
    if (SniffFilter.extOf(url) in VideoBridge.MEDIA_EXTENSIONS) fileKind(url) else null

private val QUALITY_REGEX = Regex("""(?:^|[^0-9])(2160|1440|1080|720|540|480|360|240)p?(?:[^0-9a-zA-Z]|$)""")

private fun sniffedFormatLabel(item: SniffedMedia): String {
    val lower = item.url.lowercase().substringBefore('?').substringBefore('#')
    return when {
        lower.endsWith(".m3u8") -> "HLS"
        lower.endsWith(".mpd") -> "DASH"
        lower.endsWith(".mp4") -> "MP4"
        lower.endsWith(".webm") -> "WEBM"
        lower.endsWith(".mov") -> "MOV"
        lower.endsWith(".mkv") -> "MKV"
        lower.endsWith(".m4v") -> "M4V"
        item.kind == JobKind.STREAM -> "STREAM"
        item.kind == JobKind.FILE -> "FILE"
        item.kind == JobKind.WEBVIEW -> "WEB"
        else -> "PAGE"
    }
}

private fun sniffedQualityLabel(url: String): String? {
    val lower = url.lowercase()
    if (Regex("""(?:^|[^a-z0-9])4k(?:[^a-z0-9]|$)""").containsMatchIn(lower)) return "4K"
    val match = QUALITY_REGEX.find(lower) ?: return null
    val height = match.groupValues[1]
    return "${height}p"
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PageListSheet(
    title: String,
    pages: List<Page>,
    emptyText: String,
    onOpen: (Page) -> Unit,
    onRemove: ((Page) -> Unit)?,
    onDismiss: () -> Unit
) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Bg,
        contentColor = GrabbitColors.Text,
        scrimColor = GrabbitColors.Scrim,
        shape = SheetShape
    ) {
        PageList(title, pages, emptyText, onOpen = {
            onOpen(it)
            onDismiss()
        }, onRemove = onRemove)
    }
}
