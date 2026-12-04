package com.grabbit.android.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.grabbit.android.GrabbitApp
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.core.SniffFilter
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.engine.PlaylistExtractor
import com.grabbit.android.engine.PlaylistResult
import com.grabbit.android.service.BatchItem
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.util.Locale

data class SniffedMedia(
    val url: String,
    val pageUrl: String,
    val title: String,
    val kind: JobKind,
    val headersJson: String,
    val detectedAtMs: Long = System.currentTimeMillis()
)

data class PlaylistUiState(
    val isLoading: Boolean = false,
    val result: PlaylistResult? = null,
    val selectedUrls: Set<String> = emptySet(),
    val error: String? = null
)

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as GrabbitApp
    private val downloadManager = app.downloadManager
    private val settingsRepo = app.settingsRepository

    val jobs: StateFlow<List<DownloadJob>> = downloadManager.jobs
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val settings: StateFlow<GrabbitSettings> = settingsRepo.settings
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), GrabbitSettings())

    val ytDlpReady: StateFlow<Boolean> = app.ytDlpReady
    val ytDlpInitError: StateFlow<String?> = app.ytDlpInitError

    private val _playlistState = MutableStateFlow(PlaylistUiState())
    val playlistState: StateFlow<PlaylistUiState> = _playlistState.asStateFlow()

    private val _pendingIncomingUrl = MutableStateFlow<String?>(null)
    val pendingIncomingUrl: StateFlow<String?> = _pendingIncomingUrl.asStateFlow()

    private val _clipboardBannerUrl = MutableStateFlow<String?>(null)
    val clipboardBannerUrl: StateFlow<String?> = _clipboardBannerUrl.asStateFlow()
    private var lastPromptedClipboardUrl: String? = null

    private val _sniffedMedia = MutableStateFlow<List<SniffedMedia>>(emptyList())
    val sniffedMedia: StateFlow<List<SniffedMedia>> = _sniffedMedia.asStateFlow()

    private val _browserUrl = MutableStateFlow(DEFAULT_BROWSER_URL)
    val browserUrl: StateFlow<String> = _browserUrl.asStateFlow()

    private val _browserTitle = MutableStateFlow("")
    val browserTitle: StateFlow<String> = _browserTitle.asStateFlow()

    fun updateBrowserPage(url: String, title: String? = null) {
        if (url.isNotBlank()) _browserUrl.value = url
        if (!title.isNullOrBlank()) _browserTitle.value = title
    }

    fun resetBrowserUrl() {
        _browserUrl.value = DEFAULT_BROWSER_URL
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

    fun fetchPlaylist(url: String, limit: Int) {
        viewModelScope.launch {
            _playlistState.value = PlaylistUiState(isLoading = true)
            try {
                val existing = app.database.jobDao().getAllUrls().toSet()
                val res = PlaylistExtractor.extract(
                    url = url.trim(),
                    limit = limit,
                    existingUrls = existing,
                    httpClient = app.httpClient
                )
                val defaultSelected = res.entries
                    .filter { !it.alreadyDownloaded }
                    .map { it.url }
                    .toSet()
                _playlistState.value = PlaylistUiState(
                    isLoading = false,
                    result = res,
                    selectedUrls = defaultSelected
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
        val chosen = result.entries.filter { it.url in selected }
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

    fun onMediaSniffed(
        mediaUrl: String,
        pageUrl: String,
        pageTitle: String,
        cookies: String?,
        userAgent: String?,
        requestHeaders: Map<String, String> = emptyMap()
    ) {
        val cleanUrl = mediaUrl.trim()
        val existing = _sniffedMedia.value
        if (SniffFilter.isJunk(cleanUrl) || existing.any { it.url == cleanUrl }) return

        val ext = cleanUrl.substringBefore('?').substringBefore('#')
            .substringAfterLast('.', "").lowercase()
        val kind = if (ext == "m3u8" || ext == "mpd") JobKind.STREAM else JobKind.FILE
        val headers = JSONObject().apply {
            if (!cookies.isNullOrBlank()) put("Cookie", cookies)
            if (!userAgent.isNullOrBlank()) put("User-Agent", userAgent)
            // What the player itself sent beats a guess: many CDNs refuse any other Referer.
            val sent = requestHeaders.mapKeys { it.key.lowercase() }
            val referer = sent["referer"] ?: pageUrl.takeIf { it.startsWith("http") }
            if (referer != null) put("Referer", referer)
            sent["origin"]?.let { put("Origin", it) }
        }.toString()

        val title = pageTitle.ifBlank {
            cleanUrl.substringBefore('?').substringAfterLast('/', "video")
        }

        val found = SniffedMedia(url = cleanUrl, pageUrl = pageUrl, title = title, kind = kind, headersJson = headers)
        // Requests are intercepted on several threads at once.
        _sniffedMedia.update { list -> if (list.any { it.url == cleanUrl }) list else listOf(found) + list.take(49) }
    }

    fun clearSniffedMedia() {
        _sniffedMedia.value = emptyList()
    }

    fun pauseJob(id: Long) = downloadManager.pause(id)
    fun resumeJob(id: Long) = downloadManager.resume(id)
    fun pauseAll() = downloadManager.pauseAll()
    fun resumeAll() = downloadManager.resumeAll()
    fun cancelJob(id: Long) = downloadManager.cancel(id)
    fun removeJob(id: Long) = downloadManager.remove(id)
    fun clearCompleted() = downloadManager.clearCompleted()

    fun updateSegments(v: Int) = viewModelScope.launch { settingsRepo.setSegments(v) }
    fun updateMaxConcurrent(v: Int) = viewModelScope.launch { settingsRepo.setMaxConcurrent(v) }
    fun updateMaxHeight(h: Int?) = viewModelScope.launch { settingsRepo.setMaxHeight(h) }
    fun updateCategorize(b: Boolean) = viewModelScope.launch { settingsRepo.setCategorizeByType(b) }
    fun updateClipboardDetect(b: Boolean) = viewModelScope.launch { settingsRepo.setClipboardAutoDetect(b) }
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
    }
}
