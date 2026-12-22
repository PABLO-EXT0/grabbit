package com.grabbit.android

import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.imePadding
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.BottomBar
import com.grabbit.android.ui.screens.DownloadsTab
import com.grabbit.android.ui.screens.JobDialogs
import com.grabbit.android.ui.screens.LibraryScreen
import com.grabbit.android.ui.screens.MorePage
import com.grabbit.android.ui.screens.NowScreen
import com.grabbit.android.ui.screens.rememberJobPrompts
import com.grabbit.android.ui.stage.Pictures
import android.Manifest
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.awaitCancellation
import android.content.ClipboardManager
import kotlinx.coroutines.launch
import com.grabbit.android.ui.clipboardText
import com.grabbit.android.ui.ClipboardCheck
import androidx.lifecycle.lifecycleScope
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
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
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.invisibleToUser
import androidx.compose.ui.semantics.semantics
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

class MainActivity : ComponentActivity() {

    private val clipboardCheck = ClipboardCheck()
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
        // Now draws its picture behind the status bar.
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.parseColor("#0B090E"))
        )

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

                var currentTab by rememberSaveable { mutableStateOf("downloads") }
                // Now has a list view behind a button; these say how it was asked for.
                var listOpen by rememberSaveable { mutableStateOf(false) }
                var listTab by remember { mutableStateOf<DownloadsTab?>(null) }
                var listSelect by remember { mutableStateOf<Long?>(null) }
                var focusId by rememberSaveable { mutableStateOf<Long?>(null) }
                var compressFrom by rememberSaveable { mutableStateOf("more") }
                // The list opened from More goes back there.
                var listFromMore by rememberSaveable { mutableStateOf(false) }
                val prompts = rememberJobPrompts()
                val goNow = { listOpen = false; currentTab = "downloads" }
                val closeList = {
                    listOpen = false
                    if (listFromMore) currentTab = "more"
                }
                val selectInList = { job: DownloadJob ->
                    listSelect = job.id
                    listFromMore = false
                    listOpen = true
                    currentTab = "downloads"
                }

                var browserNavToken by remember { mutableIntStateOf(0) }
                var playlistDialogUrl by remember { mutableStateOf<String?>(null) }
                var playlistFromBrowser by remember { mutableStateOf(false) }
                val browser by viewModel.browser.collectAsState()
                val tabs = rememberSaveableStateHolder()

                val activeCount = jobs.count { it.status == JobStatus.RUNNING }
                val keepOn = com.grabbit.android.core.shouldKeepScreenOn(settings.keepAwake, activeCount)
                androidx.compose.runtime.DisposableEffect(keepOn) {
                    if (keepOn) window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    onDispose { window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
                }

                // A newly added download takes the stage.
                var newest by rememberSaveable { mutableStateOf<Long?>(null) }
                LaunchedEffect(jobs) {
                    val known = newest
                    val max = jobs.maxOfOrNull { it.id } ?: return@LaunchedEffect
                    if (known != null && max > known) focusId = jobs.filter { it.id > known }.minOf { it.id }
                    newest = maxOf(max, known ?: 0L)
                }

                // Pictures: ask a site only while its download runs; drop those of removed entries.
                val pictures = remember { Pictures.of(this@MainActivity) }
                val nowShown = currentTab == "downloads" && !listOpen
                LaunchedEffect(jobs, heldForWifi, settings.wifiOnly, nowShown) {
                    if (!nowShown) return@LaunchedEffect
                    // Cancelled when the page changes, the app goes to the background or the jobs move on.
                    repeatOnLifecycle(Lifecycle.State.STARTED) {
                        try {
                            pictures.watch(
                                jobs.filter { it.status == JobStatus.RUNNING }, heldForWifi, settings.wifiOnly
                            )
                            awaitCancellation()
                        } finally {
                            pictures.watch(emptyList(), heldForWifi, settings.wifiOnly)
                        }
                    }
                }
                var tidied by remember { mutableStateOf(false) }
                LaunchedEffect(jobs.isEmpty()) {
                    if (jobs.isNotEmpty() && !tidied) {
                        tidied = true
                        pictures.forgetExcept(jobs)
                    }
                }

                val actions = JobActions(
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
                    rename = viewModel::renameFile,
                    share = viewModel::shareFiles
                )

                // Back: list view to where it was opened (Now, or More's Playlists), More's pages to More, the rest to Now. Screens' own handlers win.
                BackHandler(enabled = currentTab != "downloads" || listOpen) {
                    when (currentTab) {
                        "downloads" -> closeList()
                        "compress" -> currentTab = compressFrom
                        "activity", "settings" -> currentTab = "more"
                        else -> goNow()
                    }
                }

                Scaffold(
                    containerColor = GrabbitColors.Bg,
                    contentWindowInsets = WindowInsets.systemBars.union(WindowInsets.displayCutout),
                    bottomBar = {
                        BottomBar(currentTab) { route ->
                            if (route == "downloads") listOpen = false
                            currentTab = route
                        }
                    }
                ) { innerPadding ->
                    androidx.compose.foundation.layout.Box(modifier = Modifier.fillMaxSize()) {
                        // The Browser tab stays composed under the others: its WebView (page, cookies, running
                        // in-browser downloads) must survive tab switches. Hidden = transparent and swallowing touches.
                        val browserVisible = currentTab == "browser"
                        androidx.compose.foundation.layout.Box(
                            modifier = Modifier
                                .fillMaxSize()
                                // Consumed, or the screens' own top bars would pad for the status bar a second time.
                                .padding(innerPadding)
                                .consumeWindowInsets(innerPadding)
                                .imePadding()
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
                                        goNow()
                                    },
                                    onDownloadCurrentPage = { url, title ->
                                        viewModel.downloadBrowserPage(url, title)
                                        goNow()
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
                        // Now draws behind the status bar; every other page starts below it.
                        val immersive = currentTab == "downloads" && !listOpen
                        val pagePadding = if (immersive) {
                            // The picture runs under the status bar and any side cutout; Now pads its own words.
                            PaddingValues(bottom = innerPadding.calculateBottomPadding())
                        } else innerPadding
                        androidx.compose.foundation.layout.Box(
                            modifier = Modifier
                                .fillMaxSize()
                                .padding(pagePadding)
                                .consumeWindowInsets(pagePadding)
                                .imePadding()
                        ) {
                        tabs.SaveableStateProvider(if (immersive) "now" else currentTab) {
                        when (currentTab) {
                            "downloads" -> if (!listOpen) {
                                NowScreen(
                                jobs = jobs,
                                focusId = focusId,
                                onFocus = { focusId = it },
                                actions = actions,
                                prompts = prompts,
                                siteOrder = settings.siteOrder,
                                heldForWifi = heldForWifi,
                                engineError = ytDlpInitError,
                                defaultQuality = settings.maxHeight,
                                loadSegments = viewModel::segmentsOf,
                                clipboardBannerUrl = clipboardBannerUrl,
                                onDismissClipboard = viewModel::dismissClipboardBanner,
                                onAddLinks = viewModel::addLinks,
                                onOpenPlaylistUrl = { url ->
                                    playlistFromBrowser = false
                                    playlistDialogUrl = url
                                },
                                onOpenList = {
                                    listFromMore = false
                                    listOpen = true
                                },
                                onSelectJob = selectInList
                                )
                                JobDialogs(prompts, actions, viewModel::deleteJobs)
                            } else DownloadsScreen(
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
                                siteOrder = settings.siteOrder,
                                siteConcurrency = settings.siteConcurrency,
                                onSetSiteConcurrency = viewModel::setSiteConcurrency,
                                onMoveSitePriority = viewModel::moveSitePriority,
                                onResumeOnlySite = viewModel::resumeOnlySite,
                                onPauseExceptSite = viewModel::pauseExceptSite,
                                onPauseSelected = viewModel::pauseSelected,
                                onResumeSelected = viewModel::resumeSelected,
                                onRetryAllFailed = viewModel::retryAllFailed,
                                actions = actions,
                                prompts = prompts,
                                onBack = closeList,
                                onOpenCompress = {
                                    compressFrom = "downloads"
                                    currentTab = "compress"
                                },
                                startTab = listTab,
                                startSelected = listSelect,
                                onStartConsumed = {
                                    listTab = null
                                    listSelect = null
                                }
                            )
                            "library" -> {
                                LibraryScreen(jobs, actions, prompts, onSelectJob = selectInList)
                                JobDialogs(prompts, actions, viewModel::deleteJobs)
                            }
                            "more" -> MorePage(
                                onCompress = {
                                    compressFrom = "more"
                                    currentTab = "compress"
                                },
                                onSites = { currentTab = "activity" },
                                onPlaylists = {
                                    listTab = DownloadsTab.PLAYLISTS
                                    listFromMore = true
                                    listOpen = true
                                    currentTab = "downloads"
                                },
                                onSettings = { currentTab = "settings" },
                                canPause = jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED },
                                canResume = jobs.any { it.status == JobStatus.PAUSED },
                                onPauseAll = viewModel::pauseAll,
                                onResumeAll = viewModel::resumeAll
                            )
                            "compress" -> CompressScreen(
                                jobs = jobs,
                                compressed = compressedPaths,
                                status = compressStatus,
                                defaultPreset = settings.compressTab ?: settings.compress,
                                onCompress = viewModel::compressLater,
                                onQueuedPreset = viewModel::setQueuedCompressPreset,
                                onCancelCompress = viewModel::cancelCompress,
                                onBack = { currentTab = compressFrom }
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
                            goNow()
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
                            goNow()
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
        if (clipboardCheck.resumed(hasWindowFocus())) checkClipboardForUrl()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (clipboardCheck.focusChanged(hasFocus)) checkClipboardForUrl()
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
            val links = webLinks(shared)
            if (links.isNotEmpty()) viewModel.setIncomingUrl(links.joinToString("\n"))
        }
    }

    private fun checkClipboardForUrl() {
        lifecycleScope.launch {
            val text = clipboardText((application as GrabbitApp).settingsRepository.settings) {
                val clip = getSystemService(ClipboardManager::class.java)?.primaryClip
                clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.text?.toString()
            } ?: return@launch
            val url = webLinks(text).firstOrNull() ?: return@launch
            viewModel.onClipboardUrlDetected(url)
        }
    }

    /** Only links written out in full: other apps' text is full of things that merely look like domains. */
    private fun webLinks(text: String): List<String> = Links.extract(text).filter { it in text }
}
