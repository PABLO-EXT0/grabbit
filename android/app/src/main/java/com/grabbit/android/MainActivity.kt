package com.grabbit.android

import android.Manifest
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Compress
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Insights
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.invisibleToUser
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.grabbit.android.core.Links
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.ui.MainViewModel
import com.grabbit.android.ui.UpdateViewModel
import com.grabbit.android.ui.screens.ActivityScreen
import com.grabbit.android.ui.screens.AddLinksDialog
import com.grabbit.android.ui.screens.BrowserSnifferScreen
import com.grabbit.android.ui.screens.CompressScreen
import com.grabbit.android.ui.screens.DownloadsScreen
import com.grabbit.android.ui.screens.JobActions
import com.grabbit.android.ui.screens.PlaylistDialog
import com.grabbit.android.ui.screens.SettingsScreen
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.GrabbitTheme
import com.grabbit.android.ui.theme.glowBackground

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()
    private val updates: UpdateViewModel by viewModels()

    private val notificationPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { _ -> }

    // Android 8 and 9: without it, finished downloads cannot be saved to Downloads.
    private val storagePermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { _ -> }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        if (StorageHelper.needsStoragePermission() && !StorageHelper.canWriteDownloads(this)) {
            // Android stops showing the dialog itself once the user picks "Don't ask again".
            storagePermissionLauncher.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
        }

        handleShareIntent(intent)

        setContent {
            val themeMode by viewModel.settings.collectAsState()
            GrabbitTheme(themeMode.themeMode) {
                val jobs by viewModel.jobs.collectAsState()
                val settings by viewModel.settings.collectAsState()
                val ytDlpReady by viewModel.ytDlpReady.collectAsState()
                val ytDlpInitError by viewModel.ytDlpInitError.collectAsState()
                val heldForWifi by viewModel.heldForWifi.collectAsState()
                val compressedPaths by viewModel.compressedPaths.collectAsState()
                val compressStatus by viewModel.compressStatus.collectAsState()
                val listPrefs by viewModel.listPrefs.collectAsState()
                val clipboardBannerUrl by viewModel.clipboardBannerUrl.collectAsState()
                val pendingIncomingUrl by viewModel.pendingIncomingUrl.collectAsState()
                val playlistState by viewModel.playlistState.collectAsState()
                val sniffedMedia by viewModel.sniffedMedia.collectAsState()
                val browserUrl by viewModel.browserUrl.collectAsState()
                val browserTitle by viewModel.browserTitle.collectAsState()
                val ytDlpUpdateStatus by viewModel.ytDlpUpdateStatus.collectAsState()
                val cookieStatus by viewModel.cookieStatus.collectAsState()
                val update by updates.state.collectAsState()

                var currentTab by remember { mutableStateOf("downloads") }
                var browserNavToken by remember { mutableIntStateOf(0) }
                var playlistDialogUrl by remember { mutableStateOf<String?>(null) }
                var playlistFromBrowser by remember { mutableStateOf(false) }
                val browser by viewModel.browser.collectAsState()

                val activeCount = jobs.count { it.status == com.grabbit.android.data.model.JobStatus.RUNNING }
                val keepOn = com.grabbit.android.core.shouldKeepScreenOn(settings.keepAwake, activeCount)
                androidx.compose.runtime.DisposableEffect(keepOn) {
                    if (keepOn) window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    onDispose { window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
                }

                Scaffold(
                    modifier = Modifier.background(glowBackground()),
                    containerColor = Color.Transparent,
                    bottomBar = {
                        val navItemColors = NavigationBarItemDefaults.colors(
                            selectedIconColor = GrabbitColors.Accent,
                            selectedTextColor = GrabbitColors.AccentInk,
                            indicatorColor = GrabbitColors.AccentSoft,
                            unselectedIconColor = GrabbitColors.Muted,
                            unselectedTextColor = GrabbitColors.Muted
                        )
                        Column(modifier = Modifier.fillMaxWidth()) {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(1.dp)
                                    .background(GrabbitColors.Edge)
                            )
                            NavigationBar(
                                containerColor = GrabbitColors.Glass,
                                tonalElevation = 0.dp
                            ) {
                                NavigationBarItem(
                                    selected = currentTab == "downloads",
                                    onClick = { currentTab = "downloads" },
                                    icon = { Icon(Icons.Default.Download, contentDescription = null) },
                                    label = { Text("Downloads", maxLines = 1, softWrap = false, fontSize = 11.sp) },
                                    colors = navItemColors
                                )
                                NavigationBarItem(
                                    selected = currentTab == "browser",
                                    onClick = { currentTab = "browser" },
                                    icon = { Icon(Icons.Default.Language, contentDescription = null) },
                                    label = { Text("Browser", maxLines = 1, softWrap = false, fontSize = 11.sp) },
                                    colors = navItemColors
                                )
                                NavigationBarItem(
                                    selected = currentTab == "compress",
                                    onClick = { currentTab = "compress" },
                                    icon = { Icon(Icons.Default.Compress, contentDescription = null) },
                                    label = { Text("Compress", maxLines = 1, softWrap = false, fontSize = 11.sp) },
                                    colors = navItemColors
                                )
                                NavigationBarItem(
                                    selected = currentTab == "activity",
                                    onClick = { currentTab = "activity" },
                                    icon = { Icon(Icons.Default.Insights, contentDescription = null) },
                                    label = { Text("Activity", maxLines = 1, softWrap = false, fontSize = 11.sp) },
                                    colors = navItemColors
                                )
                                NavigationBarItem(
                                    selected = currentTab == "settings",
                                    onClick = { currentTab = "settings" },
                                    icon = { Icon(Icons.Default.Settings, contentDescription = null) },
                                    label = { Text("Settings", maxLines = 1, softWrap = false, fontSize = 11.sp) },
                                    colors = navItemColors
                                )
                            }
                        }
                    }
                ) { innerPadding ->
                    // Consumed, or the screens' own top bars would pad for the status bar a second time.
                    androidx.compose.foundation.layout.Box(
                        modifier = Modifier.padding(innerPadding).consumeWindowInsets(innerPadding)
                    ) {
                        // The Browser tab stays composed under the others: its WebView (page, cookies, running
                        // in-browser downloads) must survive tab switches. Hidden = transparent and swallowing touches.
                        val browserVisible = currentTab == "browser"
                        androidx.compose.foundation.layout.Box(
                            modifier = Modifier
                                .fillMaxSize()
                                .graphicsLayer { alpha = if (browserVisible) 1f else 0f }
                                .then(if (browserVisible) Modifier else Modifier.pointerInput(Unit) {
                                    awaitPointerEventScope {
                                        while (true) awaitPointerEvent(PointerEventPass.Initial).changes.forEach { it.consume() }
                                    }
                                })
                                .semantics { if (!browserVisible) invisibleToUser() }
                        ) {
                                BrowserSnifferScreen(
                                    currentUrl = browserUrl,
                                    currentTitle = browserTitle,
                                    sniffedMedia = sniffedMedia,
                                    onPageChanged = viewModel::updateBrowserPage,
                                    onMediaSniffed = viewModel::onMediaSniffed,
                                    onDownloadSniffed = { media ->
                                        viewModel.enqueueSingle(
                                            url = media.url,
                                            title = media.title,
                                            kind = media.kind,
                                            headersJson = media.headersJson,
                                            pageUrl = media.pageUrl
                                        )
                                        currentTab = "downloads"
                                    },
                                    onDownloadCurrentPage = { url, title ->
                                        viewModel.downloadBrowserPage(url, title)
                                        currentTab = "downloads"
                                    },
                                    onDownloadVideo = { plan, pageUrl, title, ua, onResult ->
                                        viewModel.downloadVideoFromPage(plan, pageUrl, title, ua, onResult)
                                    },
                                    onDownloadKvs = { items, pageUrl, title, ua ->
                                        viewModel.downloadKvsFromPage(items, pageUrl, title, ua)
                                    },
                                    onGetPlaylistFromPage = { url ->
                                        playlistFromBrowser = true
                                        playlistDialogUrl = url
                                    },
                                    browser = browser,
                                    onVisit = { url, title -> viewModel.recordVisit(url, title) },
                                    onToggleBookmark = { viewModel.toggleBookmark(it) },
                                    onSetStartPage = viewModel::setStartPage,
                                    onClearHistory = { viewModel.clearHistory() },
                                    onClearSniffed = viewModel::clearSniffedMedia,
                                    onNukeSession = viewModel::resetBrowserUrl,
                                    visible = currentTab == "browser",
                                    navToken = browserNavToken
                                )
                        }
                        when (currentTab) {
                            "downloads" -> DownloadsScreen(
                                jobs = jobs,
                                heldForWifi = heldForWifi,
                                prefs = listPrefs,
                                onPrefsChange = { viewModel.setListPrefs(it) },
                                ytDlpReady = ytDlpReady,
                                ytDlpInitError = ytDlpInitError,
                                defaultQuality = settings.maxHeight,
                                clipboardBannerUrl = clipboardBannerUrl,
                                onDismissClipboard = viewModel::dismissClipboardBanner,
                                onAddLinks = viewModel::addLinks,
                                onOpenPlaylistUrl = { url ->
                                    playlistFromBrowser = false
                                    playlistDialogUrl = url
                                },
                                keepAwake = settings.keepAwake,
                                onKeepAwakeChange = viewModel::setKeepAwake,
                                onPauseAll = viewModel::pauseAll,
                                onResumeAll = viewModel::resumeAll,
                                onShare = viewModel::shareFiles,
                                onDelete = viewModel::deleteJobs,
                                compressedPaths = compressedPaths,
                                compressStatus = compressStatus,
                                compressPreset = settings.compressTab ?: settings.compress,
                                onCompress = viewModel::compressLater,
                                siteOrder = settings.siteOrder,
                                siteConcurrency = settings.siteConcurrency,
                                onSetSiteConcurrency = viewModel::setSiteConcurrency,
                                onMoveSitePriority = viewModel::moveSitePriority,
                                onResumeOnlySite = viewModel::resumeOnlySite,
                                onPauseExceptSite = viewModel::pauseExceptSite,
                                onPauseSelected = viewModel::pauseSelected,
                                onResumeSelected = viewModel::resumeSelected,
                                onRetryAllFailed = viewModel::retryAllFailed,
                                actions = JobActions(
                                    pause = { viewModel.pauseJob(it.id) },
                                    resume = { viewModel.resumeJob(it.id) },
                                    cancel = { viewModel.cancelJob(it.id) },
                                    open = viewModel::openFile,
                                    redownload = viewModel::redownload,
                                    changeQueuedQuality = viewModel::changeQueuedQuality,
                                    editSettings = viewModel::editDownloadSettings,
                                    redownloadWithQuality = viewModel::redownloadWithQuality,
                                    linkCopied = viewModel::onLinkCopied,
                                    openPage = { url ->
                                        viewModel.updateBrowserPage(url)
                                        browserNavToken++
                                        currentTab = "browser"
                                    },
                                    rename = viewModel::renameFile
                                )
                            )
                            "compress" -> CompressScreen(
                                jobs = jobs,
                                compressed = compressedPaths,
                                status = compressStatus,
                                defaultPreset = settings.compressTab ?: settings.compress,
                                onCompress = viewModel::compressLater,
                                onQueuedPreset = viewModel::setQueuedCompressPreset,
                                onCancelCompress = viewModel::cancelCompress,
                                onBack = { currentTab = "downloads" }
                            )
                            "activity" -> ActivityScreen(
                                jobs = jobs,
                                siteOrder = settings.siteOrder,
                                siteConcurrency = settings.siteConcurrency,
                                onSetSiteConcurrency = viewModel::setSiteConcurrency,
                                cookieStatus = cookieStatus,
                                heldForWifi = heldForWifi,
                                onResumeOnlySite = viewModel::resumeOnlySite,
                                onPauseExceptSite = viewModel::pauseExceptSite,
                                onRetryAllFailed = viewModel::retryAllFailed
                            )
                            "settings" -> SettingsScreen(
                                settings = settings,
                                ytDlpUpdateStatus = ytDlpUpdateStatus,
                                onSegmentsChange = viewModel::updateSegments,
                                onMaxConcurrentChange = viewModel::updateMaxConcurrent,
                                onMaxHeightChange = viewModel::updateMaxHeight,
                                onCategorizeChange = viewModel::updateCategorize,
                                onClipboardDetectChange = viewModel::updateClipboardDetect,
                                onUpdateYtDlp = viewModel::updateYtDlp,
                                onCompressChange = viewModel::updateCompress,
                                onCompressTabChange = viewModel::updateCompressTab,
                                onWifiOnlyChange = { viewModel.updateWifiOnly(it) },
                                onPlaylistLimitChange = { viewModel.updatePlaylistLimit(it) },
                                update = update,
                                onCheckUpdate = { updates.check() },
                                onInstallUpdate = updates::install,
                                onCheckUpdatesChange = { viewModel.updateCheckUpdates(it) },
                                onThemeModeChange = viewModel::updateThemeMode,
                                cookieStatus = cookieStatus,
                                onImportCookies = viewModel::importCookies,
                                onClearCookies = viewModel::clearCookies,
                                speedPreset = settings.speedPreset,
                                onSpeedPresetChange = viewModel::setSpeedPreset,
                                defaultSiteConcurrent = settings.defaultSiteConcurrent,
                                onDefaultSiteConcurrentChange = viewModel::setDefaultSiteConcurrent
                            )
                        }
                    }
                }

                // A newer release found at startup
                update.release?.takeIf { update.prompt }?.let { release ->
                    AlertDialog(
                        onDismissRequest = updates::dismiss,
                        containerColor = GrabbitColors.Surface,
                        title = { Text("Grabbit ${release.version} is available") },
                        text = { Text("Installing it stops running downloads; resume them afterwards.") },
                        confirmButton = {
                            TextButton(onClick = {
                                updates.install()
                                currentTab = "settings" // where the progress shows
                            }) { Text("Install") }
                        },
                        dismissButton = { TextButton(onClick = updates::dismiss) { Text("Later") } }
                    )
                }

                // Incoming Share Sheet URL dialog
                if (pendingIncomingUrl != null) {
                    AddLinksDialog(
                        initialText = pendingIncomingUrl!!,
                        defaultQuality = settings.maxHeight,
                        onDismiss = { viewModel.setIncomingUrl(null) },
                        onDownload = { urls, quality ->
                            viewModel.setIncomingUrl(null)
                            viewModel.addLinks(urls, quality)
                            currentTab = "downloads"
                        },
                        onFetchPlaylist = { url ->
                            viewModel.setIncomingUrl(null)
                            playlistFromBrowser = false
                            playlistDialogUrl = url
                        }
                    )
                }

                // Playlist / Channel / Page-links picker dialog
                if (playlistDialogUrl != null) {
                    PlaylistDialog(
                        initialUrl = playlistDialogUrl!!,
                        defaultLimit = settings.playlistLimit,
                        defaultMaxHeight = settings.maxHeight,
                        state = playlistState,
                        onFetch = { url, limit -> viewModel.fetchPlaylist(url, limit, playlistFromBrowser) },
                        onToggleEntry = viewModel::togglePlaylistEntry,
                        onSelectAll = viewModel::setAllPlaylistSelected,
                        onSelectFirst = viewModel::selectFirstPlaylistEntries,
                        onSelectWithinBudget = viewModel::selectPlaylistEntriesWithinBudget,
                        onDownloadSelected = { numbered, quality ->
                            viewModel.downloadSelectedPlaylist(numbered, quality)
                            playlistDialogUrl = null
                            currentTab = "downloads"
                        },
                        onDismiss = {
                            viewModel.clearPlaylistState()
                            playlistDialogUrl = null
                        }
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShareIntent(intent)
    }

    // An in-browser download runs JS in the Browser tab's WebView: don't let it freeze when the screen locks.
    override fun onPause() {
        super.onPause()
        com.grabbit.android.engine.InBrowserDownloader.keepAwake()
    }

    override fun onStop() {
        super.onStop()
        com.grabbit.android.engine.InBrowserDownloader.keepAwake()
    }

    override fun onResume() {
        super.onResume()
        com.grabbit.android.engine.InBrowserDownloader.keepAwake()
        checkClipboardForUrl()
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
            val links = webLinks(shared)
            if (links.isNotEmpty()) viewModel.setIncomingUrl(links.joinToString("\n"))
        }
    }

    private fun checkClipboardForUrl() {
        if (!viewModel.settings.value.clipboardAutoDetect) return
        val clipboard = getSystemService(ClipboardManager::class.java) ?: return
        val clip = clipboard.primaryClip ?: return
        if (clip.itemCount == 0) return
        val text = clip.getItemAt(0).text?.toString() ?: return
        val url = webLinks(text).firstOrNull() ?: return
        viewModel.onClipboardUrlDetected(url)
    }

    /** Only links written out in full: other apps' text is full of things that merely look like domains. */
    private fun webLinks(text: String): List<String> = Links.extract(text).filter { it in text }
}
