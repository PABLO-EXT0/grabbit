package com.grabbit.android.ui.screens

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Build
import android.os.Message
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebStorage
import android.webkit.WebView
import android.webkit.WebViewClient
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.GrabbitBridge
import com.grabbit.android.core.NavDecision
import com.grabbit.android.core.NavigationPolicy
import android.widget.Toast
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.StarBorder
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.core.Page
import com.grabbit.android.core.VideoBridge
import com.grabbit.android.data.prefs.BrowserState
import com.grabbit.android.ui.MainViewModel
import com.grabbit.android.ui.SniffedMedia
import com.grabbit.android.ui.theme.GrabbitColors

private val SNIFF_EXTENSIONS = VideoBridge.MEDIA_EXTENSIONS

/**
 * Settings shared by the main and popup WebViews. Facebook and similar sites render black or blank for
 * the default embedded-WebView user agent, and a dark app theme can make the system darken pages.
 */
@SuppressLint("SetJavaScriptEnabled")
@Suppress("DEPRECATION")
private fun configureWebView(webView: WebView) {
    webView.setBackgroundColor(Color.WHITE)
    webView.settings.apply {
        javaScriptEnabled = true
        domStorageEnabled = true
        databaseEnabled = true
        mediaPlaybackRequiresUserGesture = false
        setSupportMultipleWindows(true)
        javaScriptCanOpenWindowsAutomatically = true
        mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        userAgentString = BrowserCompat.chromeMobileUserAgent(WebSettings.getDefaultUserAgent(webView.context))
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

private fun injectVideoButtons(view: WebView?, script: String?) {
    if (view == null || script == null || !NavigationPolicy.isWebUrl(view.url)) return
    // The script guards itself with a window flag, so repeated injection is harmless.
    view.evaluateJavascript(script, null)
}

@OptIn(ExperimentalMaterial3Api::class)
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun BrowserSnifferScreen(
    currentUrl: String,
    currentTitle: String,
    sniffedMedia: List<SniffedMedia>,
    onPageChanged: (url: String, title: String?) -> Unit,
    onMediaSniffed: (mediaUrl: String, pageUrl: String, pageTitle: String, cookies: String?, ua: String?, headers: Map<String, String>) -> Unit,
    onDownloadSniffed: (SniffedMedia) -> Unit,
    onDownloadCurrentPage: (url: String, title: String) -> Unit,
    onDownloadVideo: (src: String?, pageUrl: String, pageTitle: String, ua: String?) -> Unit,
    onGetPlaylistFromPage: (url: String) -> Unit,
    onClearSniffed: () -> Unit,
    onNukeSession: () -> Unit,
    browser: BrowserState,
    onVisit: (url: String, title: String) -> Unit,
    onToggleBookmark: (Page) -> Unit,
    onSetStartPage: (url: String) -> Unit,
    onClearHistory: () -> Unit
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
    val bookmarked = browser.bookmarks.any { it.url == currentUrl }
    val keyboard = LocalSoftwareKeyboardController.current
    val context = LocalContext.current
    // The WebView factory runs once; without these its callbacks keep the first page's URL and title.
    val pageUrl by rememberUpdatedState(currentUrl)
    val pageTitle by rememberUpdatedState(currentTitle)
    val visit by rememberUpdatedState(onVisit)
    val downloadVideo by rememberUpdatedState(onDownloadVideo)

    fun navigateTo(raw: String) {
        val trimmed = raw.trim()
        val url = when {
            trimmed.startsWith("http://") || trimmed.startsWith("https://") -> trimmed
            "." in trimmed && " " !in trimmed -> "https://$trimmed"
            else -> "https://duckduckgo.com/?q=${android.net.Uri.encode(trimmed)}"
        }
        addressInput = url
        onPageChanged(url, null)
        webViewRef?.loadUrl(url)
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

    Scaffold(
        containerColor = GrabbitColors.Bg,
        topBar = {
            Column(modifier = Modifier.fillMaxWidth().padding(8.dp)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    IconButton(onClick = { webViewRef?.goBack() }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = GrabbitColors.Text)
                    }
                    OutlinedTextField(
                        value = addressInput,
                        onValueChange = { addressInput = it },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                        keyboardActions = KeyboardActions(onGo = { navigateTo(addressInput) }),
                        modifier = Modifier.weight(1f)
                    )
                    IconButton(onClick = { webViewRef?.reload() }) {
                        Icon(Icons.Default.Refresh, contentDescription = "Reload", tint = GrabbitColors.Text)
                    }
                    IconButton(onClick = { onToggleBookmark(Page(currentUrl, currentTitle)) }) {
                        Icon(
                            if (bookmarked) Icons.Default.Star else Icons.Default.StarBorder,
                            contentDescription = if (bookmarked) "Remove bookmark" else "Bookmark this page",
                            tint = if (bookmarked) GrabbitColors.Accent else GrabbitColors.Text
                        )
                    }
                    Box {
                        IconButton(onClick = { showMenu = true }) {
                            Icon(Icons.Default.MoreVert, contentDescription = "Browser menu", tint = GrabbitColors.Text)
                        }
                        DropdownMenu(expanded = showMenu, onDismissRequest = { showMenu = false }) {
                            listOf<Pair<String, () -> Unit>>(
                                "Home" to { navigateTo(browser.startPage ?: MainViewModel.DEFAULT_BROWSER_URL) },
                                "Set as start page" to { onSetStartPage(currentUrl) },
                                "Bookmarks" to { showBookmarks = true },
                                "History" to { showHistory = true },
                                "Playlist from this page" to { onGetPlaylistFromPage(currentUrl) },
                                "Clear browser data…" to { confirmClear = true }
                            ).forEach { (label, action) ->
                                DropdownMenuItem(
                                    text = { Text(label) },
                                    onClick = {
                                        showMenu = false
                                        action()
                                    }
                                )
                            }
                        }
                    }
                }
                if (loadProgress in 1..99) {
                    Spacer(Modifier.height(4.dp))
                    LinearProgressIndicator(
                        progress = { loadProgress / 100f },
                        modifier = Modifier.fillMaxWidth().height(2.dp),
                        color = GrabbitColors.Accent,
                        trackColor = GrabbitColors.Surface
                    )
                }
            }
        }
    ) { padding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { ctx ->
                    WebView(ctx).apply {
                        configureWebView(this)
                        val ua = settings.userAgentString
                        val videoScript = loadVideoButtonScript(ctx)
                        val webView = this
                        // Runs on a JavaBridge thread; hop to the main thread and trust only the WebView's own URL.
                        addJavascriptInterface(
                            GrabbitBridge { src ->
                                webView.post {
                                    val url = webView.url
                                    if (NavigationPolicy.isWebUrl(url)) {
                                        downloadVideo(src, url!!, webView.title.orEmpty(), ua)
                                    }
                                }
                            },
                            VideoBridge.INTERFACE_NAME
                        )

                        webChromeClient = object : WebChromeClient() {
                            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                                loadProgress = newProgress
                                if (newProgress >= 30) injectVideoButtons(view, videoScript)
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
                                val transport = resultMsg?.obj as? WebView.WebViewTransport ?: return false
                                val child = WebView(ctx).apply {
                                    configureWebView(this)
                                    webChromeClient = object : WebChromeClient() {
                                        override fun onCloseWindow(window: WebView?) {
                                            popupWebView?.destroy()
                                            popupWebView = null
                                        }
                                    }
                                    webViewClient = object : WebViewClient() {
                                        override fun shouldOverrideUrlLoading(v: WebView?, request: WebResourceRequest?): Boolean {
                                            val target = request?.url?.toString() ?: return false
                                            return when (val d = NavigationPolicy.decide(target)) {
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
                                            val ext = reqUrl.substringBefore('?').substringBefore('#')
                                                .substringAfterLast('.', "").lowercase()
                                            if (ext in SNIFF_EXTENSIONS) {
                                                val cookies = runCatching {
                                                    CookieManager.getInstance().getCookie(reqUrl)
                                                }.getOrNull()
                                                onMediaSniffed(reqUrl, pageUrl, pageTitle, cookies, ua, req.requestHeaders.orEmpty())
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
                                return when (val d = NavigationPolicy.decide(target)) {
                                    NavDecision.Allow -> false
                                    NavDecision.Block -> true
                                    is NavDecision.Redirect -> {
                                        view?.loadUrl(d.url)
                                        true
                                    }
                                }
                            }

                            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                                if (NavigationPolicy.isWebUrl(url)) {
                                    onPageChanged(url!!, null)
                                    addressInput = url
                                }
                            }

                            override fun onPageFinished(view: WebView?, url: String?) {
                                injectVideoButtons(view, videoScript)
                            }

                            // Also fires for in-page navigation, which never "starts" a page.
                            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                                if (url == null || !NavigationPolicy.isWebUrl(url)) return
                                onPageChanged(url, null)
                                addressInput = url
                                visit(url, "")
                            }

                            override fun shouldInterceptRequest(
                                view: WebView?,
                                request: WebResourceRequest?
                            ): WebResourceResponse? {
                                val reqUrl = request?.url?.toString() ?: return null
                                val ext = reqUrl.substringBefore('?').substringBefore('#')
                                    .substringAfterLast('.', "").lowercase()
                                if (ext in SNIFF_EXTENSIONS) {
                                    val cookies = runCatching {
                                        CookieManager.getInstance().getCookie(reqUrl)
                                    }.getOrNull()
                                    onMediaSniffed(reqUrl, pageUrl, pageTitle, cookies, ua, request.requestHeaders.orEmpty())
                                }
                                return super.shouldInterceptRequest(view, request)
                            }
                        }
                        loadUrl(pageUrl)
                        webViewRef = this
                    }
                }
            )
            FloatingActionButton(
                onClick = { showSniffedSheet = true },
                containerColor = GrabbitColors.Accent,
                contentColor = GrabbitColors.AccentText,
                modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp)
            ) {
                BadgedBox(
                    badge = {
                        if (sniffedMedia.isNotEmpty()) {
                            Badge(containerColor = GrabbitColors.Surface) {
                                Text("${sniffedMedia.size}", color = GrabbitColors.Text)
                            }
                        }
                    }
                ) {
                    Icon(Icons.Default.Download, contentDescription = "Detected media")
                }
            }
        }
    }

    if (showBookmarks) {
        PageListSheet(
            title = "Bookmarks",
            pages = browser.bookmarks,
            emptyText = "Tap the star to keep a page here.",
            onOpen = { navigateTo(it.url) },
            onRemove = onToggleBookmark,
            onDismiss = { showBookmarks = false }
        )
    }

    if (showHistory) {
        PageListSheet(
            title = "History",
            pages = browser.history,
            emptyText = "Pages you visit show up here.",
            onOpen = { navigateTo(it.url) },
            onRemove = null,
            onDismiss = { showHistory = false }
        )
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            containerColor = GrabbitColors.Surface,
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

    if (popupWebView != null) {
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
                border = BorderStroke(1.dp, GrabbitColors.Border),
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

    if (showSniffedSheet) {
        ModalBottomSheet(
            onDismissRequest = { showSniffedSheet = false },
            containerColor = GrabbitColors.Surface
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        "Detected Media & Page",
                        style = MaterialTheme.typography.titleMedium,
                        color = GrabbitColors.Text,
                        modifier = Modifier.weight(1f)
                    )
                    if (sniffedMedia.isNotEmpty()) {
                        TextButton(onClick = onClearSniffed) {
                            Text("Clear", color = GrabbitColors.Muted)
                        }
                    }
                }

                Spacer(Modifier.height(8.dp))

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = {
                            onDownloadCurrentPage(currentUrl, currentTitle)
                            showSniffedSheet = false
                        },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        ),
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("Download Page Video")
                    }
                    Button(
                        onClick = {
                            showSniffedSheet = false
                            onGetPlaylistFromPage(currentUrl)
                        },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Hover,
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
                        modifier = Modifier.padding(bottom = 24.dp)
                    )
                } else {
                    LazyColumn(
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        contentPadding = PaddingValues(bottom = 24.dp),
                        modifier = Modifier.height(260.dp)
                    ) {
                        items(sniffedMedia, key = { it.url }) { item ->
                            Card(
                                colors = CardDefaults.cardColors(containerColor = GrabbitColors.Bg),
                                border = BorderStroke(1.dp, GrabbitColors.Border),
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    modifier = Modifier.padding(10.dp)
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            item.title,
                                            style = MaterialTheme.typography.bodyMedium,
                                            color = GrabbitColors.Text,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                        Text(
                                            "${item.kind.name} · ${item.url}",
                                            style = MaterialTheme.typography.labelSmall,
                                            color = GrabbitColors.Muted,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                    }
                                    Spacer(Modifier.width(8.dp))
                                    IconButton(onClick = {
                                        onDownloadSniffed(item)
                                        showSniffedSheet = false
                                    }) {
                                        Icon(Icons.Default.Download, contentDescription = "Download", tint = GrabbitColors.Accent)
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
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = GrabbitColors.Surface) {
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
