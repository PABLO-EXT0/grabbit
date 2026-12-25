package com.grabbit.android.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import android.widget.Toast
import android.os.Environment
import android.os.StatFs
import com.grabbit.android.GrabbitApp
import com.grabbit.android.core.Torrents
import com.grabbit.android.core.Underpass
import com.grabbit.android.engine.TorrentException
import com.grabbit.android.engine.TunnelGone
import com.grabbit.android.core.PageLinks
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Cookies
import com.grabbit.android.core.Files
import com.grabbit.android.core.PlaylistEstimateCalculator
import com.grabbit.android.core.Page
import com.grabbit.android.data.prefs.BrowserRepository
import com.grabbit.android.data.prefs.BrowserState
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.mapNotNull
import kotlinx.coroutines.withTimeoutOrNull
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.Quality
import com.grabbit.android.core.ListPrefs
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.core.SniffFilter
import com.grabbit.android.core.VideoBridge
import com.grabbit.android.core.Categories
import com.grabbit.android.core.KvsPage
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.browser.GeckoEngine
import com.grabbit.android.engine.PageListing
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.engine.LinkLook
import com.grabbit.android.engine.LinkLooker
import com.grabbit.android.engine.PlaylistExtractor
import com.grabbit.android.engine.PlaylistResult
import com.grabbit.android.service.BatchItem
import com.grabbit.android.service.SiteQueueOps
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.Locale

data class SniffedMedia(
    val url: String,
    val pageUrl: String,
    val title: String,
    val kind: JobKind,
    val headersJson: String,
    val detectedAtMs: Long = System.currentTimeMillis(),
    val fromPrimaryView: Boolean = true,
)

data class PlaylistUiState(
    val isLoading: Boolean = false,
    val result: PlaylistResult? = null,
    val selectedUrls: Set<String> = emptySet(),
    val error: String? = null,
    val fromBrowser: Boolean = false,
    val availableSharedBytes: Long? = null
)

/** A cookies.txt larger than this is not one. */
private const val MAX_COOKIE_FILE = 5 * 1024 * 1024

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as GrabbitApp
    private val downloadManager = app.downloadManager
    private val settingsRepo = app.settingsRepository

    val jobs: StateFlow<List<DownloadJob>> = downloadManager.jobs
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    private val look = com.grabbit.android.data.prefs.LookMemory(app)

    val settings: StateFlow<GrabbitSettings> = settingsRepo.settings
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), GrabbitSettings(themeMode = look.last()))

    val listPrefs: StateFlow<ListPrefs> = settingsRepo.listPrefs
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), ListPrefs())

    fun setListPrefs(value: ListPrefs) = viewModelScope.launch { settingsRepo.setListPrefs(value) }

    val heldForWifi: StateFlow<Boolean> = app.downloadManager.heldForWifi

    /** Read only: each connection's byte range, so the picture can sharpen where the bytes are. */
    suspend fun segmentsOf(jobId: Long) = app.database.jobDao().getSegments(jobId)

    fun updateThemeMode(mode: com.grabbit.android.data.prefs.ThemeMode) = viewModelScope.launch {
        settingsRepo.setThemeMode(mode)
    }

    fun updateCompressTab(mode: com.grabbit.android.data.prefs.CompressMode?) = viewModelScope.launch {
        settingsRepo.setCompressTab(mode)
    }

    fun updateCompress(mode: com.grabbit.android.data.prefs.CompressMode) = viewModelScope.launch {
        settingsRepo.setCompress(mode)
    }

    val compressStatus: StateFlow<Map<Long, String>> = downloadManager.compressStatus
    val compressedPaths: StateFlow<Set<String>> = downloadManager.memory.compressed

    fun setQueuedCompressPreset(jobId: Long, mode: com.grabbit.android.data.prefs.CompressMode) =
        downloadManager.setQueuedCompressPreset(jobId, mode)

    fun cancelCompress(jobId: Long) = downloadManager.cancelCompress(jobId)

    fun compressLater(jobs: List<DownloadJob>, mode: com.grabbit.android.data.prefs.CompressMode) =
        downloadManager.compressLater(jobs, mode)

    fun setKeepAwake(enabled: Boolean) = viewModelScope.launch { settingsRepo.setKeepAwake(enabled) }

    fun updateWifiOnly(enabled: Boolean) = viewModelScope.launch {
        settingsRepo.setWifiOnly(enabled)
        downloadManager.pumpQueue()
    }

    val ytDlpReady: StateFlow<Boolean> = app.ytDlpReady
    val ytDlpInitError: StateFlow<String?> = app.ytDlpInitError

    private val _playlistState = MutableStateFlow(PlaylistUiState())
    val playlistState: StateFlow<PlaylistUiState> = _playlistState.asStateFlow()

    private val _pendingIncomingUrl = MutableStateFlow<String?>(null)
    val pendingIncomingUrl: StateFlow<String?> = _pendingIncomingUrl.asStateFlow()

    private val _torrentDraft = MutableStateFlow<TorrentDraft?>(null)
    val torrentDraft: StateFlow<TorrentDraft?> = _torrentDraft.asStateFlow()
    private var torrentLook: kotlinx.coroutines.Job? = null
    val torrentNotice = app.downloadManager.torrentNotice

    /** A magnet link asked to be opened: its files are listed once Underpass is connected. */
    fun openMagnet(magnet: String) {
        if (Torrents.hashOf(magnet) == null) return toast("That magnet link can't be read.")
        torrentLook?.cancel()
        _torrentDraft.value = TorrentDraft(magnet, null, Torrents.nameOf(magnet))
        torrentLook = viewModelScope.launch {
            while (true) {
                val state = withContext(Dispatchers.IO) { downloadManager.underpass() }
                if (state is Underpass.State.Off) {
                    update(magnet) { it.copy(message = "${state.why} to see the files. You can also add it now: it starts once you connect.") }
                    delay(1000)
                    continue
                }
                update(magnet) { it.copy(message = "Asking who has it, to list the files…") }
                try {
                    val found = downloadManager.torrentContents(magnet)
                    update(magnet) { it.copy(name = found.name, contents = found, message = null) }
                    return@launch
                } catch (e: TunnelGone) {
                    delay(1000)
                } catch (e: TorrentException) {
                    update(magnet) { it.copy(message = "${e.message} You can add it anyway.") }
                    return@launch
                }
            }
        }
    }

    private fun update(magnet: String, change: (TorrentDraft) -> TorrentDraft) =
        _torrentDraft.update { draft -> if (draft?.magnet == magnet) change(draft) else draft }

    /** A .torrent file's content, from the browser, another app or a tap on the file. */
    fun openTorrentFile(read: () -> ByteArray?) {
        torrentLook?.cancel()
        torrentLook = viewModelScope.launch {
            try {
                val (data, contents) = withContext(Dispatchers.IO) {
                    val data = read() ?: throw TorrentException("That .torrent file can't be read.")
                    data to downloadManager.readTorrent(data)
                }
                _torrentDraft.value = TorrentDraft(contents.magnet, data, contents.name, contents)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: TorrentException) {
                toast(e.message.orEmpty())
            } catch (e: Exception) {
                toast("That .torrent file can't be read.")
            }
        }
    }

    fun dismissTorrent() {
        torrentLook?.cancel()
        _torrentDraft.value = null
    }

    /** [chosen]: the numbers of the files to fetch; null means all of them. */
    fun addTorrent(chosen: Set<Int>?) {
        val draft = _torrentDraft.value ?: return
        dismissTorrent()
        viewModelScope.launch {
            try {
                if (!downloadManager.enqueueTorrent(draft.magnet, draft.data, chosen)) toast("That torrent is in the list already.")
            } catch (e: TorrentException) {
                toast(e.message.orEmpty())
            }
        }
    }

    private val _clipboardBannerUrl = MutableStateFlow<String?>(null)
    val clipboardBannerUrl: StateFlow<String?> = _clipboardBannerUrl.asStateFlow()
    private var lastPromptedClipboardUrl: String? = null

    private val _sniffedMedia = MutableStateFlow<List<SniffedMedia>>(emptyList())
    val sniffedMedia: StateFlow<List<SniffedMedia>> = _sniffedMedia.asStateFlow()

    private val _browserUrl = MutableStateFlow(DEFAULT_BROWSER_URL)
    val browserUrl: StateFlow<String> = _browserUrl.asStateFlow()

    private val _browserTitle = MutableStateFlow("")
    val browserTitle: StateFlow<String> = _browserTitle.asStateFlow()

    private val browserRepo = BrowserRepository(application)
    val browser: StateFlow<BrowserState> = browserRepo.state
        .stateIn(viewModelScope, SharingStarted.Eagerly, BrowserState())

    init {
        viewModelScope.launch {
            settingsRepo.settings.map { it.themeMode }.distinctUntilChanged().collect(look::remember)
        }
        viewModelScope.launch {
            settingsRepo.settings.map { it.siteOrder }.distinctUntilChanged().collect { order ->
                downloadManager.setSiteOrder(order)
            }
        }
        viewModelScope.launch {
            settingsRepo.settings
                .map { it.siteConcurrency to it.defaultSiteConcurrent }
                .distinctUntilChanged()
                .collect { (map, defaultCap) ->
                    downloadManager.setSiteConcurrency(map, defaultCap)
                }
        }
        viewModelScope.launch {
            val start = browserRepo.state.first().startPage ?: return@launch
            if (_browserUrl.value == DEFAULT_BROWSER_URL) _browserUrl.value = start
        }
    }

    fun recordVisit(url: String, title: String) = viewModelScope.launch { browserRepo.visit(Page(url, title)) }
    fun toggleBookmark(page: Page) = viewModelScope.launch { browserRepo.toggleBookmark(page) }
    fun clearHistory() = viewModelScope.launch { browserRepo.clearHistory() }

    fun setStartPage(url: String) {
        if (!url.startsWith("http")) return toast("Open a web page first.")
        viewModelScope.launch {
            browserRepo.setStartPage(url)
            toast("Start page set")
        }
    }

    /** Marks a download started in the Browser, when the in-app browser or the saved cookies hold cookies for it. */
    private fun sessionHeaders(url: String): String {
        val cookies = browserCookies(url)
        return if (cookies.isNullOrBlank()) "{}" else JSONObject().put(BrowserSession.HEADER, "1").toString()
    }

    private fun browserCookies(url: String): String? =
        Cookies.forUrl(url)

    fun downloadBrowserPage(url: String, title: String) =
        enqueueSingle(url = url, title = title, headersJson = sessionHeaders(url))

    /** A file or a held link from the Browser tab: queued with what the browser would have sent. */
    fun downloadFromLink(url: String, name: String, kind: JobKind?, pageUrl: String?, userAgent: String?) {
        val headers = JSONObject()
        if (!userAgent.isNullOrBlank()) headers.put("User-Agent", userAgent)
        PageLinks.referer(pageUrl, url)?.let { headers.put("Referer", it) }
        if (!browserCookies(url).isNullOrBlank()) headers.put(BrowserSession.HEADER, "1")
        // No pageUrl on the job: it would be read again for a video link in place of this file.
        enqueueSingle(url = url, title = name, kind = kind, headersJson = headers.toString())
        toast("Added to downloads")
    }

    fun updateBrowserPage(url: String, title: String? = null) {
        if (url.isNotBlank()) _browserUrl.value = url
        if (!title.isNullOrBlank()) _browserTitle.value = title
    }

    fun resetBrowserUrl() {
        _browserUrl.value = browser.value.startPage ?: DEFAULT_BROWSER_URL
        _browserTitle.value = ""
    }

    private val _ytDlpUpdateStatus = MutableStateFlow<String?>(null)
    val ytDlpUpdateStatus: StateFlow<String?> = _ytDlpUpdateStatus.asStateFlow()

    fun setIncomingUrl(url: String?) {
        _pendingIncomingUrl.value = url
    }

    fun onClipboardUrlDetected(url: String) {
        if (url != lastPromptedClipboardUrl && url.startsWith("http")) {
            lastPromptedClipboardUrl = url
            _clipboardBannerUrl.value = url
        }
    }

    /** A link copied from inside the app is not one to offer back. */
    fun onLinkCopied(url: String) {
        lastPromptedClipboardUrl = url
    }

    fun dismissClipboardBanner() {
        _clipboardBannerUrl.value = null
    }

    fun enqueueSingle(
        url: String,
        title: String = "",
        kind: JobKind? = null,
        headersJson: String = "{}",
        maxHeight: Int? = null,
        pageUrl: String? = null
    ) {
        viewModelScope.launch {
            downloadManager.enqueue(
                url = url,
                title = title,
                kind = kind,
                headersJson = headersJson,
                maxHeight = maxHeight,
                pageUrl = pageUrl
            )
        }
    }

    /** Quality is a height, Quality.BEST or Quality.AUDIO; null uses the default setting. */
    fun addLinks(urls: List<String>, quality: Int?) {
        viewModelScope.launch {
            val ids = urls.map { downloadManager.enqueue(url = it, maxHeight = quality) }
            if (urls.size == 1 && quality != Quality.AUDIO) openInBrowserIfChecked(ids[0], urls[0].trim())
        }
    }

    /** A pasted link waiting in the Browser tab, and the failed download it replaces. */
    data class PastedPage(val url: String, val jobId: Long)

    private val _pastedPage = MutableStateFlow<PastedPage?>(null)
    val pastedPage: StateFlow<PastedPage?> = _pastedPage.asStateFlow()

    /** When the site wants a browser first, the Browser tab takes the link over. */
    private suspend fun openInBrowserIfChecked(id: Long, url: String) {
        val ended = withTimeoutOrNull(CHECK_WAIT_MS) {
            jobs.mapNotNull { list -> list.firstOrNull { it.id == id } }
                .first { it.status != JobStatus.QUEUED && it.status != JobStatus.RUNNING }
        }
        if (ended?.status == JobStatus.FAILED && ended.error == KvsResolver.CHALLENGE) {
            _pastedPage.value = PastedPage(url, id)
        }
    }

    fun pastedPageDone(downloaded: Boolean) {
        val page = _pastedPage.value ?: return
        _pastedPage.value = null
        if (downloaded) viewModelScope.launch { downloadManager.removeAll(listOf(page.jobId)) }
    }

    fun changeQueuedQuality(jobs: List<DownloadJob>, quality: Int, copyPausedPartials: Boolean) {
        viewModelScope.launch {
            val result = downloadManager.changeQueuedQuality(jobs.map { it.id }, quality, copyPausedPartials)
            val summary = buildList {
                if (result.updated > 0) add("${result.updated} quality updated")
                if (result.copied > 0) add("${result.copied} queued as new copies")
                if (result.skipped > 0) add("${result.skipped} unchanged")
            }
            toast(summary.joinToString(" · ").ifBlank { "Nothing changed." })
        }
    }

    /** Connections and, when [quality] is given, video quality for the jobs that have not started. */
    fun editDownloadSettings(jobs: List<DownloadJob>, segments: Int, quality: Int?) {
        viewModelScope.launch {
            val ids = jobs.map { it.id }
            val connections = downloadManager.setSegments(ids, segments)
            val qualities = quality?.let { downloadManager.changeQueuedQuality(ids, it, copyPausedPartials = false).updated } ?: 0
            val summary = buildList {
                if (connections > 0) add("$connections connections updated")
                if (qualities > 0) add("$qualities quality updated")
            }
            toast(summary.joinToString(" · ").ifBlank { "Nothing changed." })
        }
    }

    fun redownloadWithQuality(job: DownloadJob, quality: Int) {
        viewModelScope.launch {
            toast(if (downloadManager.redownloadWithQuality(job.id, quality)) "Queued again. Original file kept."
                else "This download is no longer available to queue again.")
        }
    }

    fun redownload(job: DownloadJob) {
        downloadManager.redownload(job)
        toast("Queued again")
    }

    fun openFile(job: DownloadJob) = fileAction(job) { Files.open(app, it) }

    fun shareFiles(jobs: List<DownloadJob>) {
        val paths = jobs.mapNotNull { it.savedPath() }
        if (paths.isEmpty()) return toast("Only finished downloads can be shared.")
        viewModelScope.launch {
            withContext(Dispatchers.IO) { Files.share(app, paths) }?.let(::toast)
        }
    }

    fun renameFile(job: DownloadJob, newName: String) {
        val path = job.savedPath() ?: return
        viewModelScope.launch {
            val renamed = withContext(Dispatchers.IO) { Files.rename(app, path, newName) }
            if (renamed == null) return@launch toast("Could not rename the file. It may have been moved or deleted.")
            app.database.jobDao().updateFileInfo(job.id, renamed, renamed.substringAfterLast('/'))
        }
    }

    /** Removes the entries; with deleteFiles, an entry whose file cannot be deleted stays listed. */
    fun deleteJobs(jobs: List<DownloadJob>, deleteFiles: Boolean) {
        viewModelScope.launch {
            val kept = if (!deleteFiles) emptyList() else withContext(Dispatchers.IO) {
                jobs.filter { job -> job.savedPath()?.let { !Files.delete(app, it) } == true }
            }
            downloadManager.removeAll((jobs - kept.toSet()).map { it.id })
            if (kept.isNotEmpty()) toast("${kept.size} file(s) could not be deleted and stay in the list.")
        }
    }

    private fun fileAction(job: DownloadJob, action: (String) -> String?) {
        val path = job.savedPath() ?: return
        viewModelScope.launch {
            withContext(Dispatchers.IO) { action(path) }?.let(::toast)
        }
    }

    private fun DownloadJob.savedPath(): String? = filePath?.takeIf { status == JobStatus.DONE && it.isNotBlank() }

    private val _cookieStatus = MutableStateFlow(cookieSummary())
    /** "12 cookies for 3 sites", or that none are saved. */
    val cookieStatus: StateFlow<String> = _cookieStatus.asStateFlow()

    private fun cookieSummary(): String {
        val n = Cookies.count()
        if (n == 0) return "No sign-in cookies saved."
        val sites = Cookies.siteCount()
        return "$n ${if (n == 1) "cookie" else "cookies"} for $sites ${if (sites == 1) "site" else "sites"} saved."
    }

    /** Reads a cookies.txt the user picked; the file's cookies replace the saved ones. Values are never logged. */
    fun importCookies(uri: android.net.Uri) {
        viewModelScope.launch(Dispatchers.IO) {
            val text = runCatching {
                app.contentResolver.openInputStream(uri)?.use { it.readBytes().takeIf { b -> b.size <= MAX_COOKIE_FILE }?.toString(Charsets.UTF_8) }
            }.getOrNull()
            val count = if (text == null) -1 else Cookies.importText(text)
            _cookieStatus.value = cookieSummary()
            withContext(Dispatchers.Main) {
                toast(
                    when {
                        text == null -> "Could not read that file."
                        count == 0 -> "No cookies found. Pick a cookies.txt in the Netscape format."
                        else -> "Imported $count cookies."
                    }
                )
            }
        }
    }

    fun clearCookies() {
        Cookies.clear()
        _cookieStatus.value = cookieSummary()
        toast("Sign-in cookies removed.")
    }

    private fun toast(message: String) {
        Toast.makeText(app, message, Toast.LENGTH_LONG).show()
    }

    fun fetchPlaylist(url: String, limit: Int, fromBrowser: Boolean) {
        viewModelScope.launch {
            _playlistState.value = PlaylistUiState(isLoading = true)
            try {
                val existing = downloadManager.knownUrls()
                val listed = if (fromBrowser) {
                    GeckoEngine.activePage?.let { PageListing.fetch(it, url.trim(), limit, existing) }
                } else null
                val res = listed ?: PlaylistExtractor.extract(
                    url = url.trim(),
                    limit = limit,
                    existingUrls = existing,
                    httpClient = app.httpClient,
                    cookies = Cookies.forUrl(url.trim(), useWebView = fromBrowser)
                )
                val defaultSelected = res.entries
                    .filter { !it.alreadyDownloaded }
                    .map { it.url }
                    .toSet()
                _playlistState.value = PlaylistUiState(
                    isLoading = false,
                    result = res,
                    selectedUrls = defaultSelected,
                    fromBrowser = fromBrowser,
                    availableSharedBytes = runCatching {
                        StatFs(Environment.getExternalStorageDirectory().path).availableBytes
                    }.getOrNull()?.takeIf { it > 0L }
                )
            } catch (e: Throwable) {
                _playlistState.value = PlaylistUiState(
                    isLoading = false,
                    error = e.message ?: "Could not list playlist or videos on this page."
                )
            }
        }
    }

    fun togglePlaylistEntry(url: String) {
        val current = _playlistState.value
        val updated = if (url in current.selectedUrls) {
            current.selectedUrls - url
        } else {
            current.selectedUrls + url
        }
        _playlistState.value = current.copy(selectedUrls = updated)
    }

    /** Select the first N entries in the extractor's original order; downloaded items are never substituted. */
    fun selectFirstPlaylistEntries(count: Int) {
        val current = _playlistState.value
        val result = current.result ?: return
        val updated = PlaylistEstimateCalculator.selectFirst(result.entries, count)
            .map { it.url }
            .toSet()
        _playlistState.value = current.copy(selectedUrls = updated)
    }

    /** Selects fitting entries in original order using a rough size estimate. */
    fun selectPlaylistEntriesWithinBudget(budgetBytes: Long, maxHeight: Int?) {
        val current = _playlistState.value
        val result = current.result ?: return
        val updated = PlaylistEstimateCalculator.selectWithinBudget(result.entries, maxHeight, budgetBytes)
            .entries.map { it.url }.toSet()
        _playlistState.value = current.copy(selectedUrls = updated)
    }

    fun setAllPlaylistSelected(selectAll: Boolean, filteredUrls: List<String>) {
        val current = _playlistState.value
        val updated = if (selectAll) {
            current.selectedUrls + filteredUrls
        } else {
            current.selectedUrls - filteredUrls.toSet()
        }
        _playlistState.value = current.copy(selectedUrls = updated)
    }

    fun downloadSelectedPlaylist(numbered: Boolean, maxHeight: Int?) {
        val result = _playlistState.value.result ?: return
        val selected = _playlistState.value.selectedUrls
        val fromBrowser = _playlistState.value.fromBrowser
        val chosen = result.entries.filter { it.url in selected }.distinctBy { it.url }
        if (chosen.isEmpty()) return

        val digits = maxOf(2, chosen.maxOf { it.number }.toString().length)
        val batch = chosen.map { entry ->
            val prefix = if (numbered) {
                String.format(Locale.US, "%0${digits}d - ", entry.number)
            } else {
                ""
            }
            BatchItem(
                url = entry.url,
                title = prefix + entry.title,
                kind = entry.kind,
                // A video page the Browser tab opens itself when its turn comes.
                pageUrl = entry.url.takeIf { entry.kind == JobKind.WEBVIEW },
                headersJson = if (fromBrowser) sessionHeaders(entry.url) else "{}",
                maxHeight = maxHeight
            )
        }
        viewModelScope.launch {
            downloadManager.enqueueBatch(batch, destSubFolder = result.title)
            clearPlaylistState()
        }
    }

    fun clearPlaylistState() {
        _playlistState.value = PlaylistUiState()
    }

    /** A file name that keeps the media extension ("…/get_file/…/12_720p.mp4/" has none in its last segment). */
    private fun directTitle(pageTitle: String, url: String): String {
        val ext = SniffFilter.extOf(url).takeIf { it in VideoBridge.MEDIA_EXTENSIONS } ?: "mp4"
        val base = pageTitle.ifBlank { url.substringBefore('?').trimEnd('/').substringAfterLast('/', "video") }
        return if (mediaKind(url) == JobKind.FILE) Categories.withExtension(base, ext) else base
    }

    private fun mediaKind(url: String): JobKind {
        val ext = SniffFilter.extOf(url)
        return if (ext == "m3u8" || ext == "mpd") JobKind.STREAM else JobKind.FILE
    }

    private fun mediaHeaders(
        cookies: String?,
        userAgent: String?,
        pageUrl: String,
        requestHeaders: Map<String, String> = emptyMap()
    ): String = JSONObject().apply {
        if (!cookies.isNullOrBlank()) put("Cookie", cookies)
        if (!userAgent.isNullOrBlank()) put("User-Agent", userAgent)
        // What the player itself sent beats a guess: many CDNs refuse any other Referer.
        val sent = requestHeaders.mapKeys { it.key.lowercase() }
        val referer = sent["referer"] ?: pageUrl.takeIf { it.startsWith("http") }
        if (referer != null) put("Referer", referer)
        sent["origin"]?.let { put("Origin", it) }
    }.toString()

    /**
     * The per-video Download button in a page. A plain media file goes straight to the queue with the
     * browser's cookies; Facebook and blob:/MSE players enqueue the page URL so yt-dlp resolves it.
     * [onResult] gets a one-line outcome (also shown as a toast), so a tap is never silent.
     */
    fun downloadVideoFromPage(
        plan: BrowserCompat.VideoTapPlan,
        pageUrl: String,
        pageTitle: String,
        userAgent: String?,
        onResult: (String) -> Unit = {}
    ) {
        viewModelScope.launch {
            val message = try {
                when (plan) {
                    is BrowserCompat.VideoTapPlan.Reject -> "Cannot download: ${plan.reason}"
                    is BrowserCompat.VideoTapPlan.Unresolved ->
                        "Couldn't tell which video this is. Tap the video to open it, then try again."
                    is BrowserCompat.VideoTapPlan.Page -> {
                        val now = System.currentTimeMillis()
                        val observed = BrowserCompat.observedForTap(
                            plan, pageUrl,
                            _sniffedMedia.value.filter {
                                it.fromPrimaryView && now - it.detectedAtMs in 0L..120_000L
                            },
                            SniffedMedia::url, SniffedMedia::pageUrl,
                        )
                        if (observed != null) {
                            // Identical destination, kind, and headers to an explicit Sniffer download.
                            downloadManager.enqueue(
                                url = observed.url,
                                title = pageTitle.ifBlank { observed.title },
                                kind = observed.kind,
                                headersJson = observed.headersJson,
                                pageUrl = observed.pageUrl,
                            )
                        } else {
                            downloadManager.enqueue(
                                url = plan.url,
                                title = pageTitle,
                                headersJson = sessionHeaders(plan.url)
                            )
                        }
                        "Added to downloads"
                    }
                    is BrowserCompat.VideoTapPlan.Direct -> {
                        val direct = plan.url
                        downloadManager.enqueue(
                            url = direct,
                            title = directTitle(pageTitle, direct),
                            kind = mediaKind(direct),
                            headersJson = mediaHeaders(browserCookies(direct), userAgent, pageUrl),
                            pageUrl = pageUrl
                        )
                        "Added to downloads"
                    }
                }
            } catch (e: Exception) {
                "Download failed: ${e.message ?: e::class.simpleName}"
            }
            onResult(message)
            toast(message)
        }
    }

    /**
     * KVS videos the page decoded itself (KvsPage): plain MP4 downloads with the video page as Referer, the
     * browser's user agent and cookies. Several videos go into one folder named after the page, numbered.
     */
    fun downloadKvsFromPage(items: List<KvsPage.Item>, pageUrl: String, pageTitle: String, userAgent: String?) {
        viewModelScope.launch {
            val message = try {
                val all = KvsPage.choose(items, settings.value.maxHeight)
                // a video page already queued or downloaded (same permalink) is not added again
                val have = downloadManager.knownUrls()
                val chosen = all.filter { !(it.permalink && it.url in have) }
                val already = all.size - chosen.size
                if (all.isEmpty()) "No downloadable video found on this page."
                else if (chosen.isEmpty()) "All $already videos were already added." else {
                    val batch = chosen.map { c ->
                        // Permalink-only: the in-browser job opens the video page itself and resolves the link then.
                        if (c.permalink) return@map BatchItem(
                            url = c.url, title = c.title, kind = JobKind.WEBVIEW, pageUrl = c.referer,
                            maxHeight = settings.value.maxHeight?.takeIf { it > 0 }
                        )
                        val headers = KvsPage.headers(c, userAgent, browserCookies(c.url))
                        BatchItem(
                            url = c.url, title = c.title, kind = JobKind.FILE, pageUrl = c.referer,
                            maxHeight = c.height?.takeIf { it > 0 },
                            headersJson = JSONObject(headers).toString()
                        )
                    }
                    val folder = if (batch.size > 1) Categories.safeFileName(pageTitle.ifBlank { "KVS videos" }, "KVS videos") else ""
                    downloadManager.enqueueBatch(batch, destSubFolder = folder.ifBlank { "Downloads/Grabbit" })
                    val extra = if (already > 0) " ($already already added)" else ""
                    (if (batch.size == 1) "Added to downloads" else "Added ${batch.size} videos to downloads") + extra
                }
            } catch (e: Exception) {
                "Download failed: ${e.message ?: e::class.simpleName}"
            }
            toast(message)
        }
    }

    fun onMediaSniffed(
        mediaUrl: String,
        pageUrl: String,
        pageTitle: String,
        cookies: String?,
        userAgent: String?,
        requestHeaders: Map<String, String> = emptyMap(),
        fromPrimaryView: Boolean = true,
    ) {
        val cleanUrl = mediaUrl.trim()
        if (SniffFilter.isJunk(cleanUrl) || SniffFilter.isAdHost(cleanUrl)) return

        val kind = mediaKind(cleanUrl)
        val headers = mediaHeaders(cookies, userAgent, pageUrl, requestHeaders)

        val title = pageTitle.ifBlank {
            cleanUrl.substringBefore('?').substringAfterLast('/', "video")
        }

        val found = SniffedMedia(
            url = cleanUrl, pageUrl = pageUrl, title = title, kind = kind, headersJson = headers,
            fromPrimaryView = fromPrimaryView,
        )
        // Refresh repeat requests, without adding duplicate rows or mistaking a popup for this page.
        _sniffedMedia.update { list -> listOf(found) + list.filterNot { it.url == cleanUrl }.take(49) }
    }

    fun clearSniffedMedia() {
        _sniffedMedia.value = emptyList()
    }

    fun pauseJob(id: Long) = downloadManager.pause(id)
    fun resumeJob(id: Long) = downloadManager.resume(id)
    fun goFirst(id: Long) = downloadManager.goFirst(id)
    val goFirst: StateFlow<List<Long>> = downloadManager.memory.goFirst

    /** What a link leads to, for the sheet that adds it; null when that cannot be told. */
    suspend fun look(url: String): LinkLook? {
        if (heldForWifi.value) return null
        // An engine that does not start is no reason to crash: the link is then one that cannot be told.
        try { app.awaitEngine() } catch (e: IllegalStateException) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            return null
        }
        return LinkLooker.look(app, app.httpClient, url)
    }

    fun pauseAll() = downloadManager.pauseAll()
    fun resumeAll() = downloadManager.resumeAll()
    fun pauseSelected(ids: Set<Long>) = downloadManager.pauseJobs(ids)
    fun resumeSelected(ids: Set<Long>) = downloadManager.resumeJobs(ids)
    fun resumeOnlySite(site: String) = downloadManager.resumeOnlySite(site)
    fun pauseExceptSite(site: String) = downloadManager.pauseExceptSite(site)
    fun retryAllFailed() = downloadManager.retryAllFailed()
    fun cancelJob(id: Long) = downloadManager.cancel(id)

    fun setSiteOrder(order: List<String>) = viewModelScope.launch {
        settingsRepo.setSiteOrder(order)
    }

    fun setSiteConcurrency(host: String, limit: Int?) = viewModelScope.launch {
        settingsRepo.setSiteConcurrency(host, limit)
    }

    fun setDefaultSiteConcurrent(limit: Int) = viewModelScope.launch {
        settingsRepo.setDefaultSiteConcurrent(limit)
    }

    fun moveSitePriority(host: String, delta: Int, knownHosts: List<String> = emptyList()) {
        val targetHost = SiteQueueOps.normalizeSiteHost(host)
        if (targetHost.isEmpty() || delta == 0) return
        val current = (settings.value.siteOrder + knownHosts)
            .map { SiteQueueOps.normalizeSiteHost(it) }
            .filter { it.isNotEmpty() }
            .distinct()
            .toMutableList()
        val index = current.indexOf(targetHost)
        if (index < 0) return
        val destination = (index + delta).coerceIn(0, current.lastIndex)
        if (destination == index) return
        current.removeAt(index)
        current.add(destination, targetHost)
        setSiteOrder(current)
    }

    fun prioritizeSite(host: String, knownHosts: List<String> = emptyList()) {
        val targetHost = SiteQueueOps.normalizeSiteHost(host)
        if (targetHost.isEmpty()) return
        val updated = (listOf(targetHost) + settings.value.siteOrder + knownHosts)
            .map { SiteQueueOps.normalizeSiteHost(it) }
            .filter { it.isNotEmpty() }
            .distinct()
        setSiteOrder(updated)
    }

    fun setSpeedPreset(preset: String) = viewModelScope.launch {
        settingsRepo.setSpeedPreset(preset)
    }

    fun updateSegments(v: Int) = viewModelScope.launch { settingsRepo.setSegments(v) }
    fun updateMaxConcurrent(v: Int) = viewModelScope.launch { settingsRepo.setMaxConcurrent(v) }
    fun updateMaxHeight(h: Int?) = viewModelScope.launch { settingsRepo.setMaxHeight(h) }
    fun updateCategorize(b: Boolean) = viewModelScope.launch { settingsRepo.setCategorizeByType(b) }
    fun updateClipboardDetect(b: Boolean) = viewModelScope.launch { settingsRepo.setClipboardAutoDetect(b) }
    fun updateCheckUpdates(b: Boolean) = viewModelScope.launch { settingsRepo.setCheckUpdates(b) }
    fun updatePlaylistLimit(l: Int) = viewModelScope.launch { settingsRepo.setPlaylistLimit(l) }

    fun updateYtDlp() {
        viewModelScope.launch {
            if (!ytDlpReady.value) {
                _ytDlpUpdateStatus.value = ytDlpInitError.value
                    ?: "yt-dlp engine is still initializing. Please try again in a moment."
                return@launch
            }
            _ytDlpUpdateStatus.value = "Checking for yt-dlp updates…"
            val res = app.updateYoutubeDl()
            _ytDlpUpdateStatus.value = res.fold(
                onSuccess = { status ->
                    when (status?.name) {
                        "DONE" -> "yt-dlp updated to latest version."
                        "ALREADY_UP_TO_DATE" -> "yt-dlp is already up to date."
                        null -> "yt-dlp is already up to date."
                        else -> "yt-dlp update status: ${status.name}"
                    }
                },
                onFailure = { err ->
                    val detail = err.message?.takeIf { it.isNotBlank() }
                        ?: err.cause?.message?.takeIf { it.isNotBlank() }
                        ?: err::class.simpleName
                        ?: "Unknown error"
                    "Update failed: $detail"
                }
            )
        }
    }

    companion object {
        const val DEFAULT_BROWSER_URL = "https://www.youtube.com"
        private const val CHECK_WAIT_MS = 120_000L
    }
}
