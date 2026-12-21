package com.grabbit.android.ui.screens

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Build
import android.os.Message
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.ContextWrapper
import android.app.Activity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.activity.compose.BackHandler
import android.view.ContextThemeWrapper
import android.webkit.ConsoleMessage
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebStorage
import android.webkit.WebView
import android.webkit.WebViewClient
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.Cookies
import com.grabbit.android.core.BrowserDiagnostics
import com.grabbit.android.core.BrowserOptions
import com.grabbit.android.core.UserAgentMode
import com.grabbit.android.core.NavDecision
import com.grabbit.android.core.NavigationPolicy
import android.widget.Toast
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.StarBorder
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.BottomSheetDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.getValue
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.core.KvsDiagnostics
import com.grabbit.android.core.KvsPage
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.engine.BrowserHandle
import com.grabbit.android.engine.InBrowserDownloader
import com.grabbit.android.core.PageMediaLog
import com.grabbit.android.core.SniffFilter
import com.grabbit.android.core.Page
import com.grabbit.android.core.VideoBridge
import com.grabbit.android.data.prefs.BrowserState
import com.grabbit.android.ui.MainViewModel
import com.grabbit.android.ui.SniffedMedia
import com.grabbit.android.ui.theme.GlowProgress
import com.grabbit.android.ui.theme.GrabbitColors

/**
 * Settings shared by the main and popup WebViews. Facebook and similar sites render black or blank for
 * the default embedded-WebView user agent, and a dark app theme can make the system darken pages.
 */
@SuppressLint("SetJavaScriptEnabled")
@Suppress("DEPRECATION")
private fun configureWebView(webView: WebView) {
    webView.setBackgroundColor(Color.WHITE)
    // Keep the renderer at full priority while the Browser tab is covered or the app is in the background,
    // so an in-browser download is not starved.
    webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false)
    if (!BrowserOptions.hardwareAcceleration) webView.setLayerType(View.LAYER_TYPE_SOFTWARE, null)
    val defaultUa = WebSettings.getDefaultUserAgent(webView.context)
    webView.settings.apply {
        javaScriptEnabled = true
        domStorageEnabled = true
        databaseEnabled = true
        mediaPlaybackRequiresUserGesture = BrowserOptions.autoplayNeedsTap
        setSupportMultipleWindows(true)
        javaScriptCanOpenWindowsAutomatically = true
        mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        userAgentString = BrowserCompat.userAgentFor(BrowserOptions.userAgentMode, defaultUa)
        val wide = BrowserCompat.usesWideViewport(BrowserOptions.userAgentMode)
        useWideViewPort = wide
        loadWithOverviewMode = wide
        if (Build.VERSION.SDK_INT >= 33) {
            isAlgorithmicDarkeningAllowed = false
        } else if (Build.VERSION.SDK_INT >= 29) {
            forceDark = WebSettings.FORCE_DARK_OFF
        }
    }
    CookieManager.getInstance().apply {
        setAcceptCookie(true)
        setAcceptThirdPartyCookies(webView, true)
    }
}

/**
 * Applies the effective user agent for [url] to [view]. Returns true when it changed (the caller then
 * reloads once). Stateless: it compares against the WebView's current string, so it cannot loop.
 */
/** The user agent last applied, readable from any thread (WebSettings is main-thread only). */
@Volatile private var currentUa: String? = null

private fun syncUserAgent(view: WebView, url: String?): Boolean {
    val mode = BrowserCompat.effectiveUserAgentMode(BrowserOptions.userAgentMode, url)
    val wanted = BrowserCompat.userAgentFor(mode, WebSettings.getDefaultUserAgent(view.context))
    currentUa = wanted
    val wide = BrowserCompat.usesWideViewport(mode)
    view.settings.useWideViewPort = wide
    view.settings.loadWithOverviewMode = wide
    if (view.settings.userAgentString == wanted) return false
    view.settings.userAgentString = wanted
    diagnostics.log("ua", "switched to ${mode.label} for ${BrowserCompat.hostOf(url)}")
    return true
}

/** Loads [url] with the right user agent already applied. */
private fun loadWithUserAgent(view: WebView, url: String) {
    syncUserAgent(view, url)
    view.loadUrl(url)
}

/**
 * window.GrabbitBridge for the per-video button. Called on a JavaBridge thread; every call is logged
 * and answered (toast), never dropped silently.
 */
private const val KVS_TAP_WINDOW_MS = 3_000L

/** The Browser tab's WebView for [InBrowserDownloader]: top-frame URL kept current from the page callbacks. */
private class WebViewHandle(private val webView: WebView) : BrowserHandle {
    @Volatile var top: String? = null
    @Volatile override var alive = true
    override fun topUrl(): String? = top

    override fun keepRunning() {
        webView.post {
            if (!alive) return@post
            runCatching { webView.onResume(); webView.resumeTimers() }
        }
    }

    override suspend fun eval(js: String): String? = kotlinx.coroutines.suspendCancellableCoroutine { cont ->
        webView.post {
            if (!alive) { cont.resumeWith(Result.success(null)); return@post }
            try {
                webView.evaluateJavascript(js) { if (cont.isActive) cont.resumeWith(Result.success(it)) }
            } catch (e: Exception) {
                if (cont.isActive) cont.resumeWith(Result.success(null))
            }
        }
    }
}

private class PendingKvs(val items: List<KvsPage.Item>, val pageUrl: String, val title: String)

private class VideoTapBridge(
    private val webView: WebView,
    private val onKvs: (json: String) -> Unit,
    private val onTap: (src: String?, permalink: String?, candidates: List<String>, label: String) -> Unit
) {
    private var lastCall = 0L
    private var lastKvs = 0L

    /**
     * KVS videos the page decoded itself (assets/kvs_page.js): JSON `{items:[{title, referer, variants:[{url,height}]}]}`.
     * Untrusted; [KvsPage.parse] checks it against the WebView's own URL on the main thread.
     */
    @android.webkit.JavascriptInterface
    fun downloadKvs(json: String?) {
        val now = android.os.SystemClock.elapsedRealtime()
        val tooSoon = synchronized(this) {
            val early = lastKvs != 0L && now - lastKvs < 800L
            if (!early) lastKvs = now
            early
        }
        diagnostics.log("kvs", "bridge call bytes=${json?.length ?: 0} throttled=$tooSoon")
        if (tooSoon || json.isNullOrBlank() || json.length > KvsPage.MAX_JSON) return
        webView.post { onKvs(json) }
    }

    // ---- in-browser download (kvs_page.js __grabbitDl): every call is checked against a session Kotlin opened ----

    @android.webkit.JavascriptInterface
    fun dlBegin(jobId: Long, nonce: String?, url: String?, status: Int, total: Long, offset: Long, contentType: String?): String =
        InBrowserDownloader.onBegin(jobId, nonce, url, status, total, offset)

    @android.webkit.JavascriptInterface
    fun dlStage(jobId: Long, nonce: String?, stage: String?) = InBrowserDownloader.onStage(jobId, nonce, stage)

    @android.webkit.JavascriptInterface
    fun dlResolved(jobId: Long, nonce: String?, url: String?, error: String?) =
        InBrowserDownloader.onResolved(jobId, nonce, url, error)

    @android.webkit.JavascriptInterface
    fun dlChunk(jobId: Long, nonce: String?, offset: Long, b64: String?, total: Long, done: Boolean, ackId: Int) =
        InBrowserDownloader.onChunk(jobId, nonce, offset, b64, total, done, ackId)

    @android.webkit.JavascriptInterface
    fun dlEnd(jobId: Long, nonce: String?, status: Int, stage: String?, error: String?, chunks: Int, bytes: Double) =
        InBrowserDownloader.onEnd(jobId, nonce, status, stage, error, chunks, bytes.toLong())

    /** kvs_page.js reports what it saw on the page (JSON, redacted again here) for the diagnostics KVS section. */
    @android.webkit.JavascriptInterface
    fun kvsState(json: String?) {
        kvsDiag.updatePage(json)
    }

    @android.webkit.JavascriptInterface
    fun report(msg: String?) {
        diagnostics.log("videobtn", "js: ${msg.orEmpty().take(120)}")
    }

    @android.webkit.JavascriptInterface
    fun downloadVideo(src: String?) = downloadVideoPage(src, null)

    @android.webkit.JavascriptInterface
    fun downloadVideoPage(src: String?, permalink: String?) = downloadVideoCandidates(src, permalink, null, null)

    /** [candidatesJson] is a JSON array of URL strings and [label] the video's name, both from the page. */
    @android.webkit.JavascriptInterface
    fun downloadVideoCandidates(src: String?, permalink: String?, candidatesJson: String?, label: String?) {
        val now = android.os.SystemClock.elapsedRealtime()
        val tooSoon = synchronized(this) {
            val early = lastCall != 0L && now - lastCall < 800L
            if (!early) lastCall = now
            early
        }
        diagnostics.log("videobtn", "bridge call srcHost=${BrowserCompat.hostOf(src) ?: src?.take(5).orEmpty()} throttled=$tooSoon")
        if (tooSoon) return
        val candidates = parseCandidates(candidatesJson)
        webView.post { onTap(VideoBridge.cleanSrc(src), permalink, candidates, label.orEmpty().trim().take(200)) }
    }

    /** Untrusted page input: at most 60 strings of at most 2048 chars; anything malformed gives an empty list. */
    private fun parseCandidates(json: String?): List<String> {
        if (json.isNullOrBlank() || json.length > 100_000) return emptyList()
        return try {
            val arr = org.json.JSONArray(json)
            (0 until minOf(arr.length(), 60)).mapNotNull { i ->
                (arr.opt(i) as? String)?.takeIf { it.length <= 2048 }
            }
        } catch (e: Exception) {
            emptyList()
        }
    }
}

/** Process-wide buffer shown by "Copy diagnostics" / "Share diagnostics" in the browser menu. */
private val diagnostics = BrowserDiagnostics()

/** Media requests the primary WebView made, per page; feeds the tap choice and the KVS diagnostics. */
private val pageMedia = PageMediaLog()
private val kvsDiag = KvsDiagnostics()
@Volatile private var recordPageUrl: String? = null

/** Records a media request for tap purposes. Never blocks or alters the request, whatever BrowserOptions says. */
private fun recordMediaRequest(reqUrl: String) {
    runCatching { pageMedia.record(recordPageUrl, reqUrl) }
}

private fun kvsDiagnosticsText(pageUrl: String?): String =
    kvsDiag.render(pageUrl, pageMedia.forTap(pageUrl).map { it.url }) +
        com.grabbit.android.core.DirectDiagnostics.render()

/**
 * A WebView's prefers-color-scheme follows the theme of the context it is created with. The app theme
 * is dark, which makes Facebook serve a dark (black) layout, so build WebViews with a light theme
 * unless the "Page theme: Dark" switch is on.
 */
private fun newWebView(context: Context): WebView {
    val theme = if (BrowserOptions.darkPageTheme) android.R.style.Theme_Material else android.R.style.Theme_Material_Light
    // Lets chrome://inspect on a PC show this page's DOM and console.
    WebView.setWebContentsDebuggingEnabled(true)
    return WebView(ContextThemeWrapper(context, theme))
}

private fun mainThreadLog(view: WebView?, label: String) {
    if (view == null) return
    diagnostics.log(
        "view",
        "$label size=${view.width}x${view.height} visibility=${view.visibility} alpha=${view.alpha} " +
            "attached=${view.isAttachedToWindow} url=${view.url}"
    )
}

/** Logs the page summary now-ish and again after the page has had time to render. */
private fun logPageSummary(view: WebView?, label: String) {
    if (view == null) return
    mainThreadLog(view, label)
    view.evaluateJavascript(BrowserDiagnostics.SUMMARY_SCRIPT) { result ->
        diagnostics.log("summary.$label", result.orEmpty(), BrowserDiagnostics.MAX_SUMMARY_LINE)
    }
}

private fun diagnosticsHeader(context: Context): String {
    val version = runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }
        .getOrNull().orEmpty()
    val webViewVersion = runCatching { WebView.getCurrentWebViewPackage()?.versionName }.getOrNull().orEmpty()
    return "Grabbit $version | Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT}) | " +
        "${Build.MANUFACTURER} ${Build.MODEL} | WebView $webViewVersion | " +
        BrowserOptions.summary()
}

private fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/**
 * Shows a WebChromeClient custom view (HTML5 fullscreen video) full-screen above everything by adding
 * it to the activity's decor view. Main thread only.
 */
private class FullscreenHolder {
    private var container: FrameLayout? = null
    private var callback: WebChromeClient.CustomViewCallback? = null
    var active by mutableStateOf(false)
        private set

    fun show(context: Context, view: View, cb: WebChromeClient.CustomViewCallback?): Boolean {
        val decor = context.findActivity()?.window?.decorView as? ViewGroup
        if (decor == null) {
            cb?.onCustomViewHidden()
            return false
        }
        hide()
        val frame = FrameLayout(context).apply {
            setBackgroundColor(Color.BLACK)
            isClickable = true
            addView(
                view,
                FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            )
        }
        decor.addView(
            frame,
            FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        )
        container = frame
        callback = cb
        active = true
        return true
    }

    fun hide() {
        val frame = container
        val cb = callback
        container = null
        callback = null
        active = false
        if (frame != null) {
            frame.removeAllViews()
            (frame.parent as? ViewGroup)?.removeView(frame)
        }
        cb?.onCustomViewHidden()
    }
}

private fun copyDiagnostics(context: Context) {
    val text = diagnostics.dump(diagnosticsHeader(context), kvsDiagnosticsText(recordPageUrl))
    val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    clipboard.setPrimaryClip(ClipData.newPlainText("Grabbit diagnostics", text))
    Toast.makeText(context, "Diagnostics copied (${diagnostics.size()} lines)", Toast.LENGTH_SHORT).show()
}

private fun shareDiagnostics(context: Context) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, "Grabbit diagnostics")
        putExtra(Intent.EXTRA_TEXT, diagnostics.dump(diagnosticsHeader(context), kvsDiagnosticsText(recordPageUrl)))
    }
    val chooser = Intent.createChooser(send, "Share diagnostics").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(chooser) }
        .onFailure { Toast.makeText(context, "Cannot share diagnostics", Toast.LENGTH_SHORT).show() }
}

/** Reads the per-video button script once; null if the asset is missing. */
private var videoButtonScript: String? = null

private fun loadVideoButtonScript(context: android.content.Context): String? {
    videoButtonScript?.let { return it }
    val text = runCatching {
        context.assets.open("video_button.js").bufferedReader().use { it.readText() }
    }.getOrNull()
    videoButtonScript = text
    return text
}

/** kvs.js + kvs_page.js, read once. */
private var kvsScript: String? = null

private fun loadKvsScript(context: android.content.Context): String? {
    kvsScript?.let { return it }
    val text = runCatching {
        listOf("kvs.js", "kvs_page.js").joinToString("\n;\n") { name ->
            context.assets.open(name).bufferedReader().use { it.readText() }
        }
    }.getOrNull()
    kvsScript = text
    return text
}

private fun injectKvs(view: WebView?, script: String?) {
    if (view == null || script == null || !NavigationPolicy.isWebUrl(view.url)) return
    val wrapped = "(function(){try{\n$script\n;return 'ok';}catch(e){return 'ERR '+e;}})()"
    view.evaluateJavascript(wrapped) { result ->
        if (result != null && result.contains("ERR")) diagnostics.scriptError("kvs_page.js", result)
    }
}

private fun injectVideoButtons(view: WebView?, script: String?) {
    if (!BrowserOptions.videoButtons) return
    if (view == null || script == null || !NavigationPolicy.isWebUrl(view.url)) return
    // The script guards itself with a window flag, so repeated injection is harmless.
    // The wrapper reports a synchronous throw instead of swallowing it.
    val wrapped = "(function(){try{\n$script\n;return 'ok';}catch(e){return 'ERR '+e;}})()"
    view.evaluateJavascript(wrapped) { result ->
        if (result != null && result.contains("ERR")) diagnostics.scriptError("video_button.js", result)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@SuppressLint("SetJavaScriptEnabled")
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
    onClearSniffed: () -> Unit,
    onNukeSession: () -> Unit,
    browser: BrowserState,
    onVisit: (url: String, title: String) -> Unit,
    onToggleBookmark: (Page) -> Unit,
    onSetStartPage: (url: String) -> Unit,
    onClearHistory: () -> Unit,
    /** False while another tab is on top: the page stays alive underneath, its sheets and dialogs stay away. */
    visible: Boolean = true,
    /** Bumped when another tab asks this one to open [currentUrl] (the WebView is not rebuilt on tab switches). */
    navToken: Int = 0
) {
    var addressInput by remember(currentUrl) { mutableStateOf(currentUrl) }
    var loadProgress by remember { mutableIntStateOf(0) }
    var webViewRef by remember { mutableStateOf<WebView?>(null) }
    var popupWebView by remember { mutableStateOf<WebView?>(null) }
    var showSniffedSheet by remember { mutableStateOf(false) }
    var showMenu by remember { mutableStateOf(false) }
    var showBookmarks by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }
    var confirmClear by remember { mutableStateOf(false) }
    // A batch of KVS videos the page asked for: nothing is queued until the user confirms (null = no dialog).
    var pendingKvs by remember { mutableStateOf<PendingKvs?>(null) }
    // Items queued since the current page started loading (main thread only).
    val kvsQueued = remember { IntArray(1) }
    // Time of the last real finger-up on the WebView (main thread); gates single-video taps.
    val lastTouchUp = remember { LongArray(1) }
    var webViewGeneration by remember { mutableIntStateOf(0) }
    var videoButtonsOn by remember { mutableStateOf(BrowserOptions.videoButtons) }
    var uaMode by remember { mutableStateOf(BrowserOptions.userAgentMode) }
    var darkTheme by remember { mutableStateOf(BrowserOptions.darkPageTheme) }
    var hwAccel by remember { mutableStateOf(BrowserOptions.hardwareAcceleration) }
    var sniffer by remember { mutableStateOf(BrowserOptions.requestSniffer) }
    var autoplayTap by remember { mutableStateOf(BrowserOptions.autoplayNeedsTap) }
    val fullscreen = remember { FullscreenHolder() }
    var rendererCrashes by remember { mutableIntStateOf(0) }
    val bookmarked = browser.bookmarks.any { it.url == currentUrl }
    val keyboard = LocalSoftwareKeyboardController.current
    val context = LocalContext.current
    // The WebView factory runs once; without these its callbacks keep the first page's URL and title.
    val pageUrl by rememberUpdatedState(currentUrl)
    val pageTitle by rememberUpdatedState(currentTitle)
    val visit by rememberUpdatedState(onVisit)
    val downloadVideo by rememberUpdatedState(onDownloadVideo)
    val downloadKvsItems by rememberUpdatedState(onDownloadKvs)

    BackHandler(enabled = fullscreen.active) {
        diagnostics.log("fullscreen", "back pressed, hiding custom view")
        fullscreen.hide()
    }
    DisposableEffect(Unit) { onDispose { fullscreen.hide() } }

    var canGoBack by remember { mutableStateOf(false) }
    var canGoForward by remember { mutableStateOf(false) }
    BackHandler(enabled = visible && canGoBack) { webViewRef?.goBack() }
    var handledNavToken by remember { mutableIntStateOf(navToken) }
    LaunchedEffect(navToken) {
        if (navToken != handledNavToken) {
            handledNavToken = navToken
            webViewRef?.let { loadWithUserAgent(it, pageUrl) }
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
        webViewRef?.let { loadWithUserAgent(it, url) }
        keyboard?.hide()
    }

    fun nukeBrowserData() {
        CookieManager.getInstance().removeAllCookies(null)
        CookieManager.getInstance().flush()
        WebStorage.getInstance().deleteAllData()
        webViewRef?.apply {
            clearHistory()
            clearCache(true)
            clearFormData()
        }
        popupWebView?.destroy()
        popupWebView = null
        onClearSniffed()
        onClearHistory()
        onNukeSession()
        webViewRef?.loadUrl("about:blank")
        Toast.makeText(context, "Browser data cleared", Toast.LENGTH_SHORT).show()
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(GrabbitColors.Bg)
    ) {
        // Changing a switch bumps the generation, which rebuilds the WebView (the theme is fixed at
        // construction) and reloads the current page.
        key(webViewGeneration) {
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                onRelease = {
                    (it.tag as? WebViewHandle)?.let { h -> h.alive = false; InBrowserDownloader.unregister(h) }
                    fullscreen.hide()
                    it.destroy()
                },
                factory = { ctx ->
                    newWebView(ctx).apply {
                        configureWebView(this)
                        diagnostics.log("webview", "created ${diagnosticsHeader(ctx)}")
                        val videoScript = loadVideoButtonScript(ctx)
                        val kvsScriptText = loadKvsScript(ctx)
                        val webView = this
                        val dlHandle = WebViewHandle(webView)
                        tag = dlHandle
                        InBrowserDownloader.register(dlHandle)
                        // Observe only (never consume): the time of the user's last real touch release.
                        setOnTouchListener { _, ev ->
                            if (ev.actionMasked == android.view.MotionEvent.ACTION_UP) {
                                lastTouchUp[0] = android.os.SystemClock.uptimeMillis()
                            }
                            false
                        }
                        // Runs on a JavaBridge thread; the bridge hops to the main thread. Trust only the WebView's own URL.
                        addJavascriptInterface(
                            VideoTapBridge(webView, onKvs = { json ->
                                val url = webView.url.orEmpty()
                                val parsed = KvsPage.parse(json, url)
                                val room = KvsPage.MAX_ITEMS - kvsQueued[0]
                                val items = parsed.take(maxOf(room, 0))
                                diagnostics.log("kvs", "request items=${parsed.size} room=$room page=${BrowserCompat.hostOf(url)}")
                                kvsDiag.recordTap('a', "in-page videos items=${parsed.size} (flashvars or page media)")
                                if (parsed.isEmpty()) {
                                    Toast.makeText(context, "No downloadable video found on this page.", Toast.LENGTH_LONG).show()
                                } else if (items.isEmpty()) {
                                    Toast.makeText(context, "Download limit for this page reached. Reload the page to add more.", Toast.LENGTH_LONG).show()
                                } else if (items.size > 1) {
                                    // A page script can call the bridge: only the user's own OK queues a batch, one dialog at a time.
                                    if (pendingKvs == null) {
                                        pendingKvs = PendingKvs(items, url, webView.title.orEmpty())
                                    } else {
                                        diagnostics.log("kvs", "batch ignored: dialog pending")
                                    }
                                } else {
                                    val sinceTouch = android.os.SystemClock.uptimeMillis() - lastTouchUp[0]
                                    if (lastTouchUp[0] == 0L || sinceTouch > KVS_TAP_WINDOW_MS) {
                                        diagnostics.log("kvs", "single ignored: no recent touch (${sinceTouch}ms)")
                                    } else {
                                        kvsQueued[0] += 1
                                        downloadKvsItems(items, url, webView.title.orEmpty(), currentUa)
                                    }
                                }
                            }) { src, permalink, candidates, label ->
                                val url = webView.url
                                val entries = pageMedia.forTap(url)
                                val recorded = entries.map { it.url }
                                val sizes = entries.mapNotNull { e -> e.size?.let { e.url to it } }.toMap()
                                val decision = BrowserCompat.decideTap(src, url, permalink, candidates, recorded, kvsDiag.isKvsPage(), sizes)
                                val plan = decision.plan
                                kvsDiag.recordTap(decision.step, decision.why)
                                diagnostics.log("videobtn", "decision ${decision.step} ${decision.why}")
                                if (plan is BrowserCompat.VideoTapPlan.Direct) {
                                    // A direct download needs the user's own touch just before, like the KVS single download.
                                    val sinceTouch = android.os.SystemClock.uptimeMillis() - lastTouchUp[0]
                                    if (lastTouchUp[0] == 0L || sinceTouch > KVS_TAP_WINDOW_MS) {
                                        diagnostics.log("videobtn", "direct ignored: no recent touch (${sinceTouch}ms)")
                                        kvsDiag.recordTap(decision.step, "ignored, no recent touch")
                                        return@VideoTapBridge
                                    }
                                }
                                val pageTitle = webView.title.orEmpty()
                                if (BrowserCompat.isFacebookFamilyHost(BrowserCompat.hostOf(url))) {
                                    val chosen = (plan as? BrowserCompat.VideoTapPlan.Page)?.url
                                    diagnostics.videoPick(chosen, listOfNotNull(permalink) + candidates + listOfNotNull(url))
                                }
                                if (plan is BrowserCompat.VideoTapPlan.Unresolved) {
                                    Toast.makeText(
                                        context,
                                        "Couldn't tell which video this is. Tap the video to open it, then try again.",
                                        Toast.LENGTH_LONG
                                    ).show()
                                    return@VideoTapBridge
                                }
                                // The page title of a Facebook feed is just "Facebook"; the video's own label is better.
                                val title = label.ifBlank { pageTitle.takeUnless { it.startsWith("Facebook") }.orEmpty() }.ifBlank { pageTitle }
                                val liveUa = currentUa
                                try {
                                    downloadVideo(plan, url.orEmpty(), title, liveUa) { result ->
                                        diagnostics.log("videobtn", "result $result")
                                    }
                                } catch (e: Exception) {
                                    diagnostics.log("videobtn", "enqueue error ${e::class.simpleName} ${e.message}")
                                    Toast.makeText(context, "Download failed: ${e.message}", Toast.LENGTH_LONG).show()
                                }
                            },
                            VideoBridge.INTERFACE_NAME
                        )

                        webChromeClient = object : WebChromeClient() {
                            override fun onConsoleMessage(cm: ConsoleMessage?): Boolean {
                                if (cm != null) {
                                    diagnostics.console(cm.messageLevel().name, cm.message(), cm.sourceId(), cm.lineNumber())
                                }
                                return false
                            }

                            override fun onShowCustomView(view: View?, cb: WebChromeClient.CustomViewCallback?) {
                                diagnostics.log("fullscreen", "onShowCustomView view=${view?.javaClass?.simpleName}")
                                if (view == null) {
                                    cb?.onCustomViewHidden()
                                    return
                                }
                                val shown = fullscreen.show(ctx, view, cb)
                                if (!shown) diagnostics.log("fullscreen", "no activity decor view, custom view rejected")
                            }

                            override fun onHideCustomView() {
                                diagnostics.log("fullscreen", "onHideCustomView")
                                fullscreen.hide()
                            }

                            // A 1x1 transparent poster replaces the default grey play-icon poster.
                            override fun getDefaultVideoPoster(): Bitmap? {
                                diagnostics.log("fullscreen", "getDefaultVideoPoster")
                                return Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888)
                            }

                            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                                loadProgress = newProgress
                                if (newProgress >= 30) {
                                    injectVideoButtons(view, videoScript)
                                    injectKvs(view, kvsScriptText)
                                }
                            }

                            override fun onReceivedTitle(view: WebView?, title: String?) {
                                val url = view?.url ?: pageUrl
                                if (title.isNullOrBlank() || url == "about:blank") return
                                onPageChanged(url, title)
                                visit(url, title)
                            }

                            override fun onCreateWindow(
                                view: WebView?,
                                isDialog: Boolean,
                                isUserGesture: Boolean,
                                resultMsg: Message?
                            ): Boolean {
                                diagnostics.createWindow(isDialog, isUserGesture)
                                val transport = resultMsg?.obj as? WebView.WebViewTransport ?: return false
                                val child = newWebView(ctx).apply {
                                    configureWebView(this)
                                    webChromeClient = object : WebChromeClient() {
                                        override fun onConsoleMessage(cm: ConsoleMessage?): Boolean {
                                            if (cm != null) {
                                                diagnostics.console(
                                                    "popup." + cm.messageLevel().name, cm.message(), cm.sourceId(), cm.lineNumber()
                                                )
                                            }
                                            return false
                                        }

                                        override fun onCloseWindow(window: WebView?) {
                                            popupWebView?.destroy()
                                            popupWebView = null
                                        }
                                    }
                                    webViewClient = object : WebViewClient() {
                                        override fun shouldOverrideUrlLoading(v: WebView?, request: WebResourceRequest?): Boolean {
                                            val target = request?.url?.toString() ?: return false
                                            val d = NavigationPolicy.decide(target)
                                            diagnostics.navigation(target, "popup ${d::class.simpleName}")
                                            return when (d) {
                                                NavDecision.Allow -> false
                                                NavDecision.Block -> true
                                                is NavDecision.Redirect -> {
                                                    v?.loadUrl(d.url)
                                                    true
                                                }
                                            }
                                        }

                                        override fun shouldInterceptRequest(
                                            v: WebView?,
                                            req: WebResourceRequest?
                                        ): WebResourceResponse? {
                                            val reqUrl = req?.url?.toString() ?: return null
                                            InBrowserDownloader.onRequestSeen(reqUrl) // observe only; never proxied or blocked
                                            if (!BrowserOptions.requestSniffer) return super.shouldInterceptRequest(v, req)
                                            if (SniffFilter.isMediaUrl(reqUrl)) {
                                                val cookies = Cookies.forUrl(reqUrl)
                                                onMediaSniffed(reqUrl, pageUrl, pageTitle, cookies, currentUa, req.requestHeaders.orEmpty(), false)
                                            }
                                            return super.shouldInterceptRequest(v, req)
                                        }
                                    }
                                }
                                transport.webView = child
                                resultMsg.sendToTarget()
                                popupWebView = child
                                return true
                            }

                            override fun onCloseWindow(window: WebView?) {
                                popupWebView?.destroy()
                                popupWebView = null
                            }
                        }

                        webViewClient = object : WebViewClient() {
                            // Keep deep links (fb://, intent://, market://) from replacing the page with
                            // an ERR_UNKNOWN_URL_SCHEME error; stay on the current http(s) page instead.
                            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                                val target = request?.url?.toString() ?: return false
                                val d = NavigationPolicy.decide(target)
                                if (request.isForMainFrame) {
                                    diagnostics.navigation(target, "main ${d::class.simpleName}")
                                }
                                return when (d) {
                                    NavDecision.Allow -> {
                                        // Switch the user agent before the request goes out, then load once with it.
                                        if (view != null && request.isForMainFrame && request.method == "GET" && NavigationPolicy.isWebUrl(target) &&
                                            syncUserAgent(view, target)
                                        ) {
                                            view.loadUrl(target)
                                            true
                                        } else false
                                    }
                                    NavDecision.Block -> true
                                    is NavDecision.Redirect -> {
                                        view?.let { loadWithUserAgent(it, d.url) }
                                        true
                                    }
                                }
                            }

                            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                                diagnostics.log("page", "started $url")
                                dlHandle.top = url
                                canGoBack = view?.canGoBack() == true
                                canGoForward = view?.canGoForward() == true
                                if (NavigationPolicy.isWebUrl(url)) recordPageUrl = url
                                kvsQueued[0] = 0
                                // Server redirects and back/forward skip shouldOverrideUrlLoading; fix the UA and reload once.
                                if (view != null && NavigationPolicy.isWebUrl(url) && syncUserAgent(view, url)) {
                                    view.stopLoading()
                                    view.loadUrl(url!!)
                                    return
                                }
                                if (NavigationPolicy.isWebUrl(url)) {
                                    onPageChanged(url!!, null)
                                    addressInput = url
                                }
                            }

                            override fun onPageFinished(view: WebView?, url: String?) {
                                diagnostics.log("page", "finished $url")
                                dlHandle.top = url ?: dlHandle.top
                                canGoBack = view?.canGoBack() == true
                                canGoForward = view?.canGoForward() == true
                                injectVideoButtons(view, videoScript)
                                injectKvs(view, kvsScriptText)
                                logPageSummary(view, "finished")
                                // A switch or crash may have destroyed the view by then; a destroyed WebView must not be touched.
                                view?.postDelayed({ if (view.isAttachedToWindow) logPageSummary(view, "after3s") }, 3000)
                                view?.postDelayed({ if (view.isAttachedToWindow) logPageSummary(view, "after8s") }, 8000)
                            }

                            override fun onReceivedError(
                                view: WebView?,
                                request: WebResourceRequest?,
                                error: WebResourceError?
                            ) {
                                InBrowserDownloader.onRequestSeen(request?.url?.toString())
                                diagnostics.receivedError(
                                    request?.isForMainFrame == true,
                                    request?.url?.toString(),
                                    error?.errorCode ?: 0,
                                    error?.description?.toString()
                                )
                            }

                            override fun onReceivedHttpError(
                                view: WebView?,
                                request: WebResourceRequest?,
                                errorResponse: WebResourceResponse?
                            ) {
                                InBrowserDownloader.onRequestSeen(request?.url?.toString())
                                diagnostics.httpError(
                                    request?.isForMainFrame == true,
                                    errorResponse?.statusCode ?: 0,
                                    request?.url?.toString()
                                )
                            }

                            // Without this a renderer crash kills the whole app. Rebuild the WebView, but
                            // give up after a few crashes so a page that always crashes cannot loop.
                            override fun onRenderProcessGone(view: WebView?, detail: RenderProcessGoneDetail?): Boolean {
                                diagnostics.renderProcessGone(
                                    detail?.didCrash() == true,
                                    detail?.rendererPriorityAtExit() ?: -1
                                )
                                if (rendererCrashes < 3) {
                                    rendererCrashes++
                                    webViewGeneration++
                                }
                                return true
                            }

                            // Also fires for in-page navigation, which never "starts" a page.
                            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                                if (url == null || !NavigationPolicy.isWebUrl(url)) return
                                diagnostics.log("nav", "history url=$url reload=$isReload")
                                dlHandle.top = url
                                canGoBack = view?.canGoBack() == true
                                canGoForward = view?.canGoForward() == true
                                recordPageUrl = url
                                onPageChanged(url, null)
                                addressInput = url
                                visit(url, "")
                            }

                            override fun shouldInterceptRequest(
                                view: WebView?,
                                request: WebResourceRequest?
                            ): WebResourceResponse? {
                                val reqUrl = request?.url?.toString() ?: return null
                                // Always remember media requests for the tap button (URL only), even with the sniffer off.
                                recordMediaRequest(reqUrl)
                                InBrowserDownloader.onRequestSeen(reqUrl) // observe only; storage hosts and media are never proxied
                                if (!BrowserOptions.requestSniffer) return super.shouldInterceptRequest(view, request)
                                if (SniffFilter.isMediaUrl(reqUrl)) {
                                    val cookies = Cookies.forUrl(reqUrl)
                                    onMediaSniffed(reqUrl, pageUrl, pageTitle, cookies, currentUa, request.requestHeaders.orEmpty(), true)
                                }
                                return super.shouldInterceptRequest(view, request)
                            }
                        }
                        loadWithUserAgent(this, pageUrl)
                        webViewRef = this
                    }
                }
            )
        }

        Column(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .imePadding()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            AnimatedVisibility(
                visible = visible && sniffedMedia.isNotEmpty() && !showSniffedSheet && !showBookmarks && !showHistory,
                enter = fadeIn() + slideInVertically { it / 2 },
                exit = fadeOut() + slideOutVertically { it / 2 }
            ) {
                Surface(
                    onClick = { showSniffedSheet = true },
                    shape = RoundedCornerShape(50),
                    color = GrabbitColors.Accent,
                    contentColor = GrabbitColors.AccentText,
                    shadowElevation = 6.dp,
                    border = BorderStroke(1.dp, GrabbitColors.AccentHover.copy(alpha = 0.65f))
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp)
                    ) {
                        Icon(
                            Icons.Default.Download,
                            contentDescription = "Detected videos",
                            modifier = Modifier.size(16.dp)
                        )
                        Text(
                            text = "${sniffedMedia.size} ${if (sniffedMedia.size == 1) "video" else "videos"} detected",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
            }

            Surface(
                shape = RoundedCornerShape(28.dp),
                color = GrabbitColors.Surface.copy(alpha = 0.92f),
                shadowElevation = 10.dp,
                border = BorderStroke(1.dp, GrabbitColors.Edge),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(modifier = Modifier.fillMaxWidth()) {
                    if (loadProgress in 1..99) {
                        GlowProgress(
                            progress = loadProgress / 100f,
                            fill = GrabbitColors.Accent,
                            track = GrabbitColors.Border.copy(alpha = 0.45f),
                            modifier = Modifier.fillMaxWidth(),
                            barHeight = 2.dp
                        )
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 6.dp, vertical = 6.dp)
                    ) {
                        IconButton(
                            onClick = { webViewRef?.goBack() },
                            enabled = canGoBack,
                            modifier = Modifier.size(36.dp)
                        ) {
                            Icon(
                                Icons.AutoMirrored.Filled.ArrowBack,
                                contentDescription = "Back",
                                tint = if (canGoBack) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.4f),
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        IconButton(
                            onClick = { webViewRef?.goForward() },
                            enabled = canGoForward,
                            modifier = Modifier.size(36.dp)
                        ) {
                            Icon(
                                Icons.AutoMirrored.Filled.ArrowForward,
                                contentDescription = "Forward",
                                tint = if (canGoForward) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.4f),
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        Box(
                            contentAlignment = Alignment.CenterStart,
                            modifier = Modifier
                                .weight(1f)
                                .height(38.dp)
                                .clip(RoundedCornerShape(19.dp))
                                .background(GrabbitColors.Elevated.copy(alpha = 0.85f))
                                .border(1.dp, GrabbitColors.Border.copy(alpha = 0.7f), RoundedCornerShape(19.dp))
                                .padding(horizontal = 12.dp)
                        ) {
                            if (addressInput.isEmpty()) {
                                Text(
                                    text = "Search or enter URL",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = GrabbitColors.Muted,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                            BasicTextField(
                                value = addressInput,
                                onValueChange = { addressInput = it },
                                singleLine = true,
                                textStyle = MaterialTheme.typography.bodySmall.copy(color = GrabbitColors.Text),
                                cursorBrush = SolidColor(GrabbitColors.Accent),
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                                keyboardActions = KeyboardActions(onGo = { navigateTo(addressInput) }),
                                modifier = Modifier.fillMaxWidth()
                            )
                        }
                        IconButton(
                            onClick = { webViewRef?.reload() },
                            modifier = Modifier.size(36.dp)
                        ) {
                            Icon(
                                Icons.Default.Refresh,
                                contentDescription = "Reload",
                                tint = GrabbitColors.Text,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        IconButton(
                            onClick = { onToggleBookmark(Page(currentUrl, currentTitle)) },
                            modifier = Modifier.size(36.dp)
                        ) {
                            Icon(
                                if (bookmarked) Icons.Default.Star else Icons.Default.StarBorder,
                                contentDescription = if (bookmarked) "Remove bookmark" else "Bookmark this page",
                                tint = if (bookmarked) GrabbitColors.Accent else GrabbitColors.Text,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        Box {
                            IconButton(
                                onClick = { showMenu = true },
                                modifier = Modifier.size(36.dp)
                            ) {
                                Icon(
                                    Icons.Default.MoreVert,
                                    contentDescription = "Browser menu",
                                    tint = GrabbitColors.Text,
                                    modifier = Modifier.size(18.dp)
                                )
                            }
                            DropdownMenu(
                                expanded = showMenu,
                                onDismissRequest = { showMenu = false },
                                containerColor = GrabbitColors.Elevated
                            ) {
                                listOf<Pair<String, () -> Unit>>(
                                    "Detected media (${sniffedMedia.size})" to { showSniffedSheet = true },
                                    "Home" to { navigateTo(browser.startPage ?: MainViewModel.DEFAULT_BROWSER_URL) },
                                    "Set as start page" to { onSetStartPage(currentUrl) },
                                    "Bookmarks" to { showBookmarks = true },
                                    "History" to { showHistory = true },
                                    "Playlist from this page" to { onGetPlaylistFromPage(currentUrl) },
                                    "Clear browser data…" to { confirmClear = true },
                                    "Copy diagnostics" to { copyDiagnostics(context) },
                                    "Share diagnostics" to { shareDiagnostics(context) },
                                    "Video buttons: ${if (videoButtonsOn) "on" else "off"}" to {
                                        videoButtonsOn = !videoButtonsOn
                                        BrowserOptions.videoButtons = videoButtonsOn
                                        diagnostics.log("option", "videoButtons=$videoButtonsOn")
                                        webViewGeneration++
                                    },
                                    "User agent: ${uaMode.label}" to {
                                        uaMode = uaMode.next()
                                        BrowserOptions.userAgentMode = uaMode
                                        diagnostics.log("option", "userAgent=${uaMode.label}")
                                        webViewGeneration++
                                    },
                                    "Page theme: ${if (darkTheme) "Dark" else "Light"}" to {
                                        darkTheme = !darkTheme
                                        BrowserOptions.darkPageTheme = darkTheme
                                        diagnostics.log("option", "darkPageTheme=$darkTheme")
                                        webViewGeneration++
                                    },
                                    "Hardware acceleration: ${BrowserOptions.onOff(hwAccel)}" to {
                                        hwAccel = !hwAccel
                                        BrowserOptions.hardwareAcceleration = hwAccel
                                        diagnostics.log("option", "hardwareAcceleration=$hwAccel")
                                        webViewGeneration++
                                    },
                                    "Request sniffer: ${BrowserOptions.onOff(sniffer)}" to {
                                        sniffer = !sniffer
                                        BrowserOptions.requestSniffer = sniffer
                                        diagnostics.log("option", "requestSniffer=$sniffer")
                                        webViewGeneration++
                                    },
                                    "Autoplay needs tap: ${BrowserOptions.onOff(autoplayTap)}" to {
                                        autoplayTap = !autoplayTap
                                        BrowserOptions.autoplayNeedsTap = autoplayTap
                                        diagnostics.log("option", "autoplayNeedsTap=$autoplayTap")
                                        webViewGeneration++
                                    }
                                ).forEach { (label, action) ->
                                    DropdownMenuItem(
                                        text = { Text(label, color = GrabbitColors.Text) },
                                        onClick = {
                                            showMenu = false
                                            action()
                                        }
                                    )
                                }
                            }
                        }
                    }
                }
            }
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

    pendingKvs?.takeIf { visible }?.let { pending ->
        AlertDialog(
            onDismissRequest = { pendingKvs = null },
            containerColor = GrabbitColors.Glass,
            title = { Text("Download videos?") },
            text = { Text("Download ${pending.items.size} videos from ${BrowserCompat.hostOf(pending.pageUrl) ?: "this site"}?") },
            confirmButton = {
                TextButton(onClick = {
                    pendingKvs = null
                    val room = KvsPage.MAX_ITEMS - kvsQueued[0]
                    val items = pending.items.take(maxOf(room, 0))
                    if (items.isNotEmpty()) {
                        kvsQueued[0] += items.size
                        downloadKvsItems(items, pending.pageUrl, pending.title, currentUa)
                    }
                }) { Text("Download", color = GrabbitColors.AccentInk) }
            },
            dismissButton = {
                TextButton(onClick = { pendingKvs = null }) { Text("Cancel", color = GrabbitColors.Muted) }
            }
        )
    }

    if (visible && confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            containerColor = GrabbitColors.Glass,
            title = { Text("Clear browser data?") },
            text = { Text("Removes history, cookies and site data, so you are signed out of sites. Bookmarks and downloads stay.") },
            confirmButton = {
                TextButton(onClick = {
                    confirmClear = false
                    nukeBrowserData()
                }) { Text("Clear data", color = GrabbitColors.Danger) }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) { Text("Cancel", color = GrabbitColors.Muted) }
            }
        )
    }

    if (visible && popupWebView != null) {
        Dialog(
            onDismissRequest = {
                popupWebView?.destroy()
                popupWebView = null
            },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                color = GrabbitColors.Bg,
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, GrabbitColors.Edge),
                modifier = Modifier
                    .fillMaxWidth(0.95f)
                    .fillMaxHeight(0.85f)
            ) {
                Column(modifier = Modifier.fillMaxSize()) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 12.dp, vertical = 6.dp)
                    ) {
                        Text(
                            "Popup Window",
                            style = MaterialTheme.typography.titleSmall,
                            color = GrabbitColors.Text,
                            modifier = Modifier.weight(1f)
                        )
                        IconButton(onClick = {
                            popupWebView?.destroy()
                            popupWebView = null
                        }) {
                            Icon(Icons.Default.Close, contentDescription = "Close popup", tint = GrabbitColors.Muted)
                        }
                    }
                    AndroidView(
                        factory = { popupWebView!! },
                        modifier = Modifier.fillMaxSize()
                    )
                }
            }
        }
    }

    if (visible && showSniffedSheet) {
        ModalBottomSheet(
            onDismissRequest = { showSniffedSheet = false },
            containerColor = GrabbitColors.Surface.copy(alpha = 0.96f),
            contentColor = GrabbitColors.Text,
            scrimColor = GrabbitColors.Bg.copy(alpha = 0.62f),
            shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
            dragHandle = {
                BottomSheetDefaults.DragHandle(color = GrabbitColors.Border)
            }
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 4.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        "Detected Videos",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = GrabbitColors.Text
                    )
                    if (sniffedMedia.isNotEmpty()) {
                        Surface(
                            shape = RoundedCornerShape(50),
                            color = GrabbitColors.AccentSoft,
                            border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.35f))
                        ) {
                            Text(
                                text = "${sniffedMedia.size}",
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = GrabbitColors.AccentInk,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                    Spacer(Modifier.weight(1f))
                    if (sniffedMedia.isNotEmpty()) {
                        TextButton(onClick = onClearSniffed) {
                            Text("Clear", color = GrabbitColors.Muted)
                        }
                    }
                }

                Spacer(Modifier.height(10.dp))

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = {
                            onDownloadCurrentPage(currentUrl, currentTitle)
                            showSniffedSheet = false
                        },
                        shape = RoundedCornerShape(50),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        ),
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("Download Page", fontWeight = FontWeight.SemiBold)
                    }
                    Button(
                        onClick = {
                            showSniffedSheet = false
                            onGetPlaylistFromPage(currentUrl)
                        },
                        shape = RoundedCornerShape(50),
                        border = BorderStroke(1.dp, GrabbitColors.Edge),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Elevated,
                            contentColor = GrabbitColors.Text
                        ),
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("List Playlist")
                    }
                }

                Spacer(Modifier.height(12.dp))

                if (sniffedMedia.isEmpty()) {
                    Text(
                        "Play a video on the page to sniff direct .mp4, .m3u8 (HLS), or .mpd (DASH) streams.",
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted,
                        modifier = Modifier.padding(bottom = 28.dp)
                    )
                } else {
                    LazyColumn(
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        contentPadding = PaddingValues(bottom = 28.dp),
                        modifier = Modifier.heightIn(max = 320.dp)
                    ) {
                        items(sniffedMedia, key = { it.url }) { item ->
                            val formatLabel = sniffedFormatLabel(item)
                            val qualityLabel = sniffedQualityLabel(item.url)
                            val host = BrowserCompat.hostOf(item.url).orEmpty()
                            Card(
                                shape = RoundedCornerShape(14.dp),
                                colors = CardDefaults.cardColors(containerColor = GrabbitColors.Elevated.copy(alpha = 0.85f)),
                                border = BorderStroke(1.dp, GrabbitColors.Edge),
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp)
                                ) {
                                    Column(
                                        verticalArrangement = Arrangement.spacedBy(6.dp),
                                        modifier = Modifier.weight(1f)
                                    ) {
                                        Text(
                                            item.title.ifBlank { host.ifBlank { "Detected video" } },
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = FontWeight.Medium,
                                            color = GrabbitColors.Text,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                                        ) {
                                            Surface(
                                                shape = RoundedCornerShape(6.dp),
                                                color = GrabbitColors.AccentSoft,
                                                border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.3f))
                                            ) {
                                                Text(
                                                    text = formatLabel,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    fontWeight = FontWeight.SemiBold,
                                                    color = GrabbitColors.AccentInk,
                                                    modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                                                )
                                            }
                                            if (qualityLabel != null) {
                                                Surface(
                                                    shape = RoundedCornerShape(6.dp),
                                                    color = GrabbitColors.Bg.copy(alpha = 0.85f),
                                                    border = BorderStroke(1.dp, GrabbitColors.Border)
                                                ) {
                                                    Text(
                                                        text = qualityLabel,
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = GrabbitColors.Text,
                                                        modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                                                    )
                                                }
                                            }
                                            if (host.isNotBlank()) {
                                                Text(
                                                    text = host,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = GrabbitColors.Muted,
                                                    maxLines = 1,
                                                    overflow = TextOverflow.Ellipsis
                                                )
                                            }
                                        }
                                    }
                                    Spacer(Modifier.width(10.dp))
                                    Surface(
                                        onClick = {
                                            onDownloadSniffed(item)
                                            showSniffedSheet = false
                                        },
                                        shape = CircleShape,
                                        color = GrabbitColors.Accent,
                                        contentColor = GrabbitColors.AccentText,
                                        modifier = Modifier.size(38.dp)
                                    ) {
                                        Box(contentAlignment = Alignment.Center) {
                                            Icon(
                                                Icons.Default.Download,
                                                contentDescription = "Download",
                                                modifier = Modifier.size(18.dp)
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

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
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = GrabbitColors.Glass) {
        Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, color = GrabbitColors.Text)
            Spacer(Modifier.height(8.dp))
            if (pages.isEmpty()) {
                Text(
                    emptyText,
                    style = MaterialTheme.typography.bodySmall,
                    color = GrabbitColors.Muted,
                    modifier = Modifier.padding(bottom = 24.dp)
                )
            }
            LazyColumn(contentPadding = PaddingValues(bottom = 24.dp)) {
                items(pages, key = { it.url }) { page ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                onOpen(page)
                                onDismiss()
                            }
                            .padding(vertical = 8.dp)
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                page.title.ifBlank { page.url },
                                style = MaterialTheme.typography.bodyMedium,
                                color = GrabbitColors.Text,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                page.url,
                                style = MaterialTheme.typography.labelSmall,
                                color = GrabbitColors.Muted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        if (onRemove != null) {
                            IconButton(onClick = { onRemove(page) }) {
                                Icon(Icons.Default.Delete, contentDescription = "Remove", tint = GrabbitColors.Muted)
                            }
                        }
                    }
                }
            }
        }
    }
}
