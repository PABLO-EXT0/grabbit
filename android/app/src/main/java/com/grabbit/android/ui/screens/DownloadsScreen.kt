package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckBox
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.HighQuality
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.LowPriority
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.PlaylistPlay
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.SelectAll
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.SwapVert
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Slider
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.core.ListPrefs
import com.grabbit.android.core.Quality
import com.grabbit.android.core.SortKey
import com.grabbit.android.core.StatusFilter
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import kotlin.math.roundToInt
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.theme.GlowProgress
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.glassPanel

private enum class DownloadsTab(val label: String) {
    ACTIVE("Active"),
    LIBRARY("Library"),
    PLAYLISTS("Playlists")
}

private data class SortChoice(val label: String, val key: SortKey, val ascending: Boolean)

private val SORT_CHOICES = listOf(
    SortChoice("Newest", SortKey.DATE, false),
    SortChoice("Oldest", SortKey.DATE, true),
    SortChoice("Name A–Z", SortKey.NAME, true),
    SortChoice("Name Z–A", SortKey.NAME, false),
    SortChoice("Largest", SortKey.SIZE, false),
    SortChoice("Smallest", SortKey.SIZE, true)
)

/** What the delete dialog is about; clearing is the same removal, worded differently. */
private data class Removal(val jobs: List<DownloadJob>, val clearing: Boolean = false)

private data class PlaylistGroup(
    val key: String,
    val title: String,
    val subtitle: String,
    val jobs: List<DownloadJob>
) {
    val activeCount: Int get() = jobs.count { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
    val doneCount: Int get() = jobs.count { it.status == JobStatus.DONE }
    val failedJobs: List<DownloadJob> get() = jobs.filter { it.status == JobStatus.FAILED }
    val progress: Float
        get() = if (jobs.isEmpty()) 0f else jobs.sumOf {
            when (it.status) {
                JobStatus.DONE -> 100.0
                JobStatus.RUNNING, JobStatus.PAUSED -> it.progressPercent.coerceIn(0f, 100f).toDouble()
                else -> 0.0
            }
        }.toFloat() / (jobs.size * 100f)
}

private fun buildPlaylistGroups(jobs: List<DownloadJob>): List<PlaylistGroup> {
    if (jobs.isEmpty()) return emptyList()
    val byPageOrHost = jobs.groupBy { job ->
        val page = job.pageUrl?.trim().orEmpty()
        val host = SiteQueueOps.hostOf(job)
        when {
            page.isNotBlank() && (page.contains("list=") || page.contains("playlist", ignoreCase = true) || page.contains("album", ignoreCase = true)) ->
                "pl:$page"
            host.isNotBlank() -> "host:$host"
            else -> "other"
        }
    }
    return byPageOrHost.entries
        .filter { (key, list) -> key.startsWith("pl:") || list.size >= 2 }
        .map { (key, list) ->
            val host = SiteQueueOps.hostOf(list.first()).ifBlank { "batch" }
            val title = when {
                key.startsWith("pl:") -> list.first().title.substringBefore(" - ").substringBefore(" | ").ifBlank { host }
                key.startsWith("host:") -> host
                else -> "Batch Downloads"
            }
            val subtitle = when {
                key.startsWith("pl:") -> "$host · Playlist"
                key.startsWith("host:") -> "${list.size} items from $host"
                else -> "${list.size} items"
            }
            PlaylistGroup(key = key, title = title, subtitle = subtitle, jobs = list)
        }
        .sortedWith(compareByDescending<PlaylistGroup> { it.activeCount }.thenByDescending { it.failedJobs.size }.thenByDescending { it.jobs.size })
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DownloadsScreen(
    jobs: List<DownloadJob>,
    heldForWifi: Boolean,
    prefs: ListPrefs,
    onPrefsChange: (ListPrefs) -> Unit,
    ytDlpReady: Boolean,
    ytDlpInitError: String? = null,
    defaultQuality: Int?,
    clipboardBannerUrl: String?,
    onDismissClipboard: () -> Unit,
    onAddLinks: (List<String>, Int?) -> Unit,
    onOpenPlaylistUrl: (String) -> Unit,
    onPauseAll: () -> Unit,
    onResumeAll: () -> Unit,
    onShare: (List<DownloadJob>) -> Unit,
    onDelete: (List<DownloadJob>, deleteFiles: Boolean) -> Unit,
    compressedPaths: Set<String> = emptySet(),
    compressStatus: Map<Long, String> = emptyMap(),
    compressPreset: com.grabbit.android.data.prefs.CompressMode = com.grabbit.android.data.prefs.CompressMode.OFF,
    onCompress: (List<DownloadJob>, com.grabbit.android.data.prefs.CompressMode) -> Unit = { _, _ -> },
    keepAwake: Boolean = false,
    onKeepAwakeChange: (Boolean) -> Unit = {},
    actions: JobActions,
    siteOrder: List<String> = emptyList(),
    siteConcurrency: Map<String, Int> = emptyMap(),
    onSetSiteConcurrency: (String, Int?) -> Unit = { _, _ -> },
    onMoveSitePriority: (String, Int, List<String>) -> Unit = { _, _, _ -> },
    onResumeOnlySite: (String) -> Unit = {},
    onPauseExceptSite: (String) -> Unit = {},
    onPauseSelected: (Set<Long>) -> Unit = {},
    onResumeSelected: (Set<Long>) -> Unit = {},
    onRetryAllFailed: () -> Unit = {}
) {
    var showCompress by rememberSaveable { mutableStateOf(false) }
    if (showCompress) {
        CompressScreen(jobs, compressedPaths, compressStatus, compressPreset, onCompress) { showCompress = false }
        return
    }
    var activeTab by rememberSaveable { mutableStateOf(DownloadsTab.ACTIVE) }
    var showAddDialog by rememberSaveable { mutableStateOf(false) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    var selectedIds by remember { mutableStateOf(emptySet<Long>()) }
    var multiSelectMode by remember { mutableStateOf(false) }
    var expandedJobId by remember { mutableStateOf<Long?>(null) }
    var showFilters by remember { mutableStateOf(false) }
    var showPrioritySheet by remember { mutableStateOf(false) }
    var removal by remember { mutableStateOf<Removal?>(null) }
    var renaming by remember { mutableStateOf<DownloadJob?>(null) }
    var qualityJob by remember { mutableStateOf<DownloadJob?>(null) }
    var qualitySelection by remember { mutableStateOf<List<DownloadJob>?>(null) }
    var settingsTargets by remember { mutableStateOf<List<DownloadJob>?>(null) }

    val normalizedOrder = remember(siteOrder) {
        siteOrder.map { SiteQueueOps.normalizeSiteHost(it) }.filter { it.isNotEmpty() }.distinct()
    }
    val allFiltered = remember(jobs, prefs, query) { JobList.visible(jobs, prefs, query) }
    val activeJobs = remember(allFiltered, siteOrder, prefs.activeFirst) {
        JobList.activeTabOrder(
            allFiltered.filter { it.status != JobStatus.DONE },
            siteOrder,
            prefs.activeFirst
        )
    }
    val libraryJobs = remember(allFiltered) {
        allFiltered.filter { it.status == JobStatus.DONE }
    }
    val playlistGroups = remember(jobs, query) {
        val base = if (query.isBlank()) jobs else jobs.filter {
            it.title.contains(query, ignoreCase = true) ||
                it.url.contains(query, ignoreCase = true) ||
                it.pageUrl.orEmpty().contains(query, ignoreCase = true)
        }
        buildPlaylistGroups(base)
    }
    val currentTabJobs = when (activeTab) {
        DownloadsTab.ACTIVE -> activeJobs
        DownloadsTab.LIBRARY -> libraryJobs
        DownloadsTab.PLAYLISTS -> emptyList()
    }
    val counts = remember(jobs, prefs, query) {
        StatusFilter.entries.associateWith { JobList.visible(jobs, prefs.copy(status = it), query).size }
    }
    val failedCount = remember(jobs) { jobs.count { it.status == JobStatus.FAILED } }
    val finished = remember(jobs) { jobs.filter { it.status == JobStatus.DONE || it.status == JobStatus.CANCELLED } }

    val activeSites = remember(jobs, normalizedOrder) {
        val fromJobs = jobs
            .filter { it.status != JobStatus.DONE && it.status != JobStatus.CANCELLED }
            .map { SiteQueueOps.hostOf(it) }
            .filter { it.isNotEmpty() }
            .distinct()
        (normalizedOrder + fromJobs).distinct()
    }

    // Only what is on screen can be selected, so a hidden entry is never deleted by surprise.
    val selected = currentTabJobs.filter { it.id in selectedIds }
    val selecting = multiSelectMode || selected.isNotEmpty()

    fun exitSelection() {
        multiSelectMode = false
        selectedIds = emptySet()
    }

    fun closeSearch() {
        searching = false
        query = ""
    }

    fun rankFor(job: DownloadJob): Int? {
        val host = SiteQueueOps.hostOf(job)
        if (host.isEmpty()) return null
        val idx = normalizedOrder.indexOf(host)
        return if (idx >= 0) idx + 1 else null
    }

    BackHandler(enabled = selecting || searching) {
        if (selecting) exitSelection() else closeSearch()
    }

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(GrabbitColors.Glass)
            ) {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = Color.Transparent,
                        titleContentColor = GrabbitColors.Text
                    ),
                    navigationIcon = {
                        if (selecting) {
                            IconButton(onClick = ::exitSelection) {
                                Icon(Icons.Default.Close, contentDescription = "Stop selecting")
                            }
                        }
                    },
                    title = {
                        if (selecting) {
                            Text(
                                if (selected.isEmpty()) "Select items" else "${selected.size} selected",
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.SemiBold
                            )
                        } else {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("Grabbit", fontWeight = FontWeight.Bold)
                                Spacer(Modifier.width(10.dp))
                                EngineBadge(ytDlpReady, ytDlpInitError)
                            }
                        }
                    },
                    actions = {
                        if (selecting) {
                            IconButton(
                                onClick = { selectedIds = currentTabJobs.map { it.id }.toSet() },
                                enabled = currentTabJobs.isNotEmpty()
                            ) {
                                Icon(Icons.Default.SelectAll, contentDescription = "Select all")
                            }
                            IconButton(
                                onClick = { qualitySelection = selected },
                                enabled = selected.isNotEmpty()
                            ) {
                                Icon(Icons.Default.HighQuality, contentDescription = "Change quality")
                            }
                            IconButton(
                                onClick = { settingsTargets = selected },
                                enabled = selected.isNotEmpty()
                            ) {
                                Icon(Icons.Default.Settings, contentDescription = "Edit download settings")
                            }
                            IconButton(
                                onClick = { onShare(selected) },
                                enabled = selected.isNotEmpty()
                            ) {
                                Icon(Icons.Default.Share, contentDescription = "Share")
                            }
                            IconButton(
                                onClick = { removal = Removal(selected) },
                                enabled = selected.isNotEmpty()
                            ) {
                                Icon(Icons.Default.Delete, contentDescription = "Delete")
                            }
                        } else {
                            IconButton(onClick = { if (searching) closeSearch() else searching = true }) {
                                Icon(Icons.Default.Search, contentDescription = "Search")
                            }
                            IconButton(onClick = { onKeepAwakeChange(!keepAwake) }) {
                                Icon(
                                    if (keepAwake) Icons.Default.Visibility else Icons.Default.VisibilityOff,
                                    contentDescription = if (keepAwake) "Wake on: screen stays awake while downloading. Tap to turn off"
                                    else "Wake off. Tap to keep screen awake while downloading",
                                    tint = if (keepAwake) GrabbitColors.Accent else LocalContentColor.current
                                )
                            }
                            IconButton(onClick = { onOpenPlaylistUrl("") }) {
                                Icon(Icons.Default.PlaylistPlay, contentDescription = "Add playlist")
                            }
                            OverflowMenu(
                                canPause = jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED },
                                canResume = jobs.any { it.status == JobStatus.PAUSED },
                                canClear = finished.isNotEmpty(),
                                onCompress = { showCompress = true },
                                onPauseAll = onPauseAll,
                                onResumeAll = onResumeAll,
                                onClear = { removal = Removal(finished, clearing = true) }
                            )
                        }
                    }
                )
                SegmentedTabSwitcher(
                    activeTab = activeTab,
                    activeCount = jobs.count { it.status != JobStatus.DONE },
                    libraryCount = jobs.count { it.status == JobStatus.DONE },
                    playlistsCount = playlistGroups.size,
                    onSelect = { tab ->
                        activeTab = tab
                        if (selecting) exitSelection()
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 6.dp)
                )
                HorizontalDivider(color = GrabbitColors.Edge, thickness = 1.dp)
            }
        },
        bottomBar = {
            if (selecting) {
                MultiSelectBottomBar(
                    selected = selected,
                    onPause = {
                        onPauseSelected(selected.map { it.id }.toSet())
                        exitSelection()
                    },
                    onResume = {
                        onResumeSelected(selected.map { it.id }.toSet())
                        exitSelection()
                    },
                    onRetryFailed = {
                        val failedIds = selected.filter { it.status == JobStatus.FAILED }.map { it.id }.toSet()
                        if (failedIds.isNotEmpty()) onResumeSelected(failedIds)
                        exitSelection()
                    },
                    onShare = { onShare(selected) },
                    onDelete = { removal = Removal(selected) }
                )
            } else {
                QuickControlBottomBar(
                    failedCount = failedCount,
                    selecting = selecting,
                    onQuickAdd = { showAddDialog = true },
                    onOpenPriority = { showPrioritySheet = true },
                    onRetryAllFailed = onRetryAllFailed,
                    onToggleMultiSelect = {
                        if (selecting) exitSelection() else multiSelectMode = true
                    }
                )
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            if (searching) {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text("Search titles and links") },
                    singleLine = true,
                    trailingIcon = {
                        IconButton(onClick = ::closeSearch) {
                            Icon(Icons.Default.Close, contentDescription = "Close search")
                        }
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 6.dp)
                )
            }

            if (jobs.isNotEmpty() && activeTab != DownloadsTab.PLAYLISTS) {
                if (activeTab == DownloadsTab.ACTIVE) {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        modifier = Modifier
                            .horizontalScroll(rememberScrollState())
                            .padding(horizontal = 12.dp, vertical = 4.dp)
                    ) {
                        StatusFilter.entries.forEach { status ->
                            FilterChip(
                                selected = prefs.status == status,
                                onClick = { onPrefsChange(prefs.copy(status = status)) },
                                label = { Text("${status.label} ${counts[status]}") },
                                colors = FilterChipDefaults.filterChipColors(
                                    selectedContainerColor = GrabbitColors.AccentSoft,
                                    selectedLabelColor = GrabbitColors.Accent
                                )
                            )
                        }
                    }
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 2.dp)
                ) {
                    Box(modifier = Modifier.weight(1f)) {
                        val filters = listOfNotNull(prefs.type, prefs.site)
                        AssistChip(
                            onClick = { showFilters = true },
                            leadingIcon = { Icon(Icons.Default.FilterList, null, Modifier.size(18.dp)) },
                            label = {
                                Text(
                                    if (filters.isEmpty()) "Filter" else filters.joinToString(", "),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                        )
                    }
                    SortMenu(prefs, onPrefsChange)
                }
            }

            val running = jobs.filter { it.status == JobStatus.RUNNING }
            if (running.isNotEmpty() && activeTab == DownloadsTab.ACTIVE) {
                val speed = running.sumOf { it.speedBytesPerSec }
                Text(
                    "${running.size} downloading" +
                        if (speed > 0) " · ${Categories.formatBytes(speed)}/s" else "",
                    style = MaterialTheme.typography.labelMedium,
                    color = GrabbitColors.Accent,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 2.dp)
                )
            }

            if (heldForWifi) {
                Text(
                    "Waiting for Wi-Fi. Turn off \"Wi-Fi only\" in Settings to download now.",
                    style = MaterialTheme.typography.labelMedium,
                    color = GrabbitColors.Warning,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 2.dp)
                )
            }

            if (clipboardBannerUrl != null) {
                ClipboardBanner(
                    url = clipboardBannerUrl,
                    onDownload = {
                        onAddLinks(listOf(clipboardBannerUrl), null)
                        onDismissClipboard()
                    },
                    onPlaylist = {
                        onOpenPlaylistUrl(clipboardBannerUrl)
                        onDismissClipboard()
                    },
                    onDismiss = onDismissClipboard
                )
            }

            when (activeTab) {
                DownloadsTab.ACTIVE -> {
                    if (jobs.isEmpty()) {
                        EmptyState(
                            title = "No downloads yet",
                            body = "Tap + below to paste links, share from any app, or find videos with the built-in Browser."
                        )
                    } else if (activeJobs.isEmpty()) {
                        EmptyState(
                            title = "Queue is clear",
                            body = if (libraryJobs.isNotEmpty()) "All matching downloads have finished. Check the Library tab."
                            else "No active download fits these filters."
                        ) {
                            if (prefs.status != StatusFilter.ALL || prefs.type != null || prefs.site != null || query.isNotBlank()) {
                                OutlinedButton(onClick = {
                                    closeSearch()
                                    onPrefsChange(prefs.copy(status = StatusFilter.ALL, type = null, site = null))
                                }) { Text("Show all") }
                            } else if (libraryJobs.isNotEmpty()) {
                                OutlinedButton(onClick = { activeTab = DownloadsTab.LIBRARY }) { Text("Open Library") }
                            }
                        }
                    } else {
                        LazyColumn(
                            contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            items(activeJobs, key = { it.id }) { job ->
                                JobCard(
                                    job = job,
                                    actions = actions,
                                    selecting = selecting,
                                    selected = job.id in selectedIds,
                                    onToggleSelected = {
                                        selectedIds = if (job.id in selectedIds) selectedIds - job.id else selectedIds + job.id
                                    },
                                    onShare = { onShare(listOf(job)) },
                                    onRename = { renaming = job },
                                    onChooseQuality = { qualityJob = job },
                                    onEditSettings = { settingsTargets = listOf(job) },
                                    onDelete = { removal = Removal(listOf(job)) },
                                    priorityRank = rankFor(job),
                                    expanded = expandedJobId == job.id,
                                    onToggleExpand = {
                                        expandedJobId = if (expandedJobId == job.id) null else job.id
                                    }
                                )
                            }
                        }
                    }
                }

                DownloadsTab.LIBRARY -> {
                    if (libraryJobs.isEmpty()) {
                        EmptyState(
                            title = "No completed files",
                            body = "Finished downloads appear here for quick playback, sharing, or renaming."
                        )
                    } else {
                        LazyColumn(
                            contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            items(libraryJobs, key = { it.id }) { job ->
                                JobCard(
                                    job = job,
                                    actions = actions,
                                    selecting = selecting,
                                    selected = job.id in selectedIds,
                                    onToggleSelected = {
                                        selectedIds = if (job.id in selectedIds) selectedIds - job.id else selectedIds + job.id
                                    },
                                    onShare = { onShare(listOf(job)) },
                                    onRename = { renaming = job },
                                    onChooseQuality = { qualityJob = job },
                                    onEditSettings = { settingsTargets = listOf(job) },
                                    onDelete = { removal = Removal(listOf(job)) },
                                    priorityRank = null,
                                    expanded = expandedJobId == job.id,
                                    onToggleExpand = {
                                        expandedJobId = if (expandedJobId == job.id) null else job.id
                                    }
                                )
                            }
                        }
                    }
                }

                DownloadsTab.PLAYLISTS -> {
                    if (playlistGroups.isEmpty()) {
                        EmptyState(
                            title = "No playlists or batches",
                            body = "Playlist grabs and multi-item downloads from the same site will be grouped here."
                        ) {
                            OutlinedButton(onClick = { onOpenPlaylistUrl("") }) {
                                Icon(Icons.Default.PlaylistPlay, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Add playlist")
                            }
                        }
                    } else {
                        LazyColumn(
                            contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 6.dp, bottom = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            items(playlistGroups, key = { it.key }) { group ->
                                PlaylistGroupCard(
                                    group = group,
                                    onRetryFailed = {
                                        val ids = group.failedJobs.map { it.id }.toSet()
                                        if (ids.isNotEmpty()) onResumeSelected(ids)
                                    }
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    if (showFilters) {
        FilterSheet(jobs, prefs, onPrefsChange, onDismiss = { showFilters = false })
    }

    if (showPrioritySheet) {
        SitePrioritySheet(
            sites = activeSites,
            jobs = jobs,
            siteConcurrency = siteConcurrency,
            onSetSiteConcurrency = onSetSiteConcurrency,
            onMove = { host, delta -> onMoveSitePriority(host, delta, activeSites) },
            onResumeOnly = { host ->
                onResumeOnlySite(host)
                showPrioritySheet = false
            },
            onPauseExcept = { host ->
                onPauseExceptSite(host)
                showPrioritySheet = false
            },
            onDismiss = { showPrioritySheet = false }
        )
    }

    removal?.let { request ->
        RemoveDialog(
            request = request,
            onDismiss = { removal = null },
            onConfirm = { deleteFiles ->
                onDelete(request.jobs, deleteFiles)
                exitSelection()
                removal = null
            }
        )
    }

    renaming?.let { job ->
        RenameDialog(
            job = job,
            onDismiss = { renaming = null },
            onConfirm = {
                actions.rename(job, it)
                renaming = null
            }
        )
    }

    val qualityTargets = qualitySelection ?: qualityJob?.let(::listOf)
    qualityTargets?.let { targets ->
        val again = qualitySelection == null && qualityJob?.status == JobStatus.DONE
        val eligible = targets.count { DownloadManager.canRequestQualityChange(it) }
        val paused = targets.count { it.status == JobStatus.PAUSED && DownloadManager.canRequestQualityChange(it) }
        var quality by remember(targets) { mutableStateOf(targets.singleOrNull()?.maxHeight ?: Quality.BEST) }
        var copyPausedPartials by remember(targets) { mutableStateOf(false) }
        val close = {
            qualityJob = null
            qualitySelection = null
        }
        AlertDialog(
            onDismissRequest = close,
            containerColor = GrabbitColors.Surface,
            title = { Text(if (again) "Download again" else "Change quality") },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    if (again) {
                        Text("Pick a quality for the new copy. Your original file will be kept.")
                    } else {
                        Text(
                            if (eligible == 0) "None of these downloads can change quality. Running jobs and direct video files are untouched."
                            else "$eligible of ${targets.size} selected can change quality. Unstarted downloads keep their queue position."
                        )
                        if (paused > 0) {
                            Row(
                                modifier = Modifier.clickable { copyPausedPartials = !copyPausedPartials },
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Checkbox(checked = copyPausedPartials, onCheckedChange = { copyPausedPartials = it })
                                Text("If a paused download already started, queue a new copy. Keep the original and its progress.")
                            }
                        }
                    }
                    if (again || eligible > 0) QualitySelector(quality = quality, onSelect = { quality = it })
                }
            },
            confirmButton = {
                TextButton(
                    enabled = again || eligible > 0,
                    onClick = {
                        close()
                        if (again) actions.redownloadWithQuality(targets.single(), quality)
                        else actions.changeQueuedQuality(targets, quality, copyPausedPartials)
                    }
                ) { Text(if (again) "Download" else "Apply") }
            },
            dismissButton = { TextButton(onClick = close) { Text("Cancel") } }
        )
    }

    settingsTargets?.let { targets ->
        val editable = targets.filter { DownloadManager.canChangeSegments(it) }
        val qualityEditable = editable.any { DownloadManager.canChangeQueuedQuality(it) }
        var connections by remember(targets) {
            mutableStateOf((targets.firstOrNull()?.segments ?: 8).coerceIn(1, DownloadManager.MAX_SEGMENTS).toFloat())
        }
        var changeQuality by remember(targets) { mutableStateOf(false) }
        var quality by remember(targets) { mutableStateOf(targets.singleOrNull()?.maxHeight ?: Quality.BEST) }
        val close = { settingsTargets = null }
        AlertDialog(
            onDismissRequest = close,
            containerColor = GrabbitColors.Surface,
            title = { Text("Edit download settings") },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    if (editable.isEmpty()) {
                        Text("None of these can change. Only queued or paused downloads that have not started can.")
                    } else {
                        Text("${editable.size} of ${targets.size} selected can change. Unstarted downloads keep their queue position.")
                        Text("Connections per file: ${connections.roundToInt()}")
                        Slider(
                            value = connections,
                            onValueChange = { connections = it },
                            valueRange = 1f..DownloadManager.MAX_SEGMENTS.toFloat(),
                            steps = DownloadManager.MAX_SEGMENTS - 2
                        )
                        if (qualityEditable) {
                            Row(
                                modifier = Modifier.clickable { changeQuality = !changeQuality },
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Checkbox(checked = changeQuality, onCheckedChange = { changeQuality = it })
                                Text("Change video quality")
                            }
                            if (changeQuality) QualitySelector(quality = quality, onSelect = { quality = it })
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(
                    enabled = editable.isNotEmpty(),
                    onClick = {
                        close()
                        actions.editSettings(
                            editable,
                            connections.roundToInt(),
                            if (qualityEditable && changeQuality) quality else null
                        )
                    }
                ) { Text("Apply") }
            },
            dismissButton = { TextButton(onClick = close) { Text("Cancel") } }
        )
    }

    if (showAddDialog) {
        AddLinksDialog(
            defaultQuality = defaultQuality,
            onDismiss = { showAddDialog = false },
            onDownload = { urls, quality ->
                showAddDialog = false
                onAddLinks(urls, quality)
            },
            onFetchPlaylist = { url ->
                showAddDialog = false
                onOpenPlaylistUrl(url)
            }
        )
    }
}

@Composable
private fun SegmentedTabSwitcher(
    activeTab: DownloadsTab,
    activeCount: Int,
    libraryCount: Int,
    playlistsCount: Int,
    onSelect: (DownloadsTab) -> Unit,
    modifier: Modifier = Modifier
) {
    Row(
        modifier = modifier
            .glassPanel(RoundedCornerShape(12.dp), GrabbitColors.Surface, GrabbitColors.Edge)
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp)
    ) {
        DownloadsTab.entries.forEach { tab ->
            val selected = tab == activeTab
            val count = when (tab) {
                DownloadsTab.ACTIVE -> activeCount
                DownloadsTab.LIBRARY -> libraryCount
                DownloadsTab.PLAYLISTS -> playlistsCount
            }
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(9.dp))
                    .background(if (selected) GrabbitColors.Accent else Color.Transparent)
                    .clickable { onSelect(tab) }
                    .padding(vertical = 8.dp, horizontal = 6.dp)
            ) {
                Text(
                    text = if (count > 0) "${tab.label} · $count" else tab.label,
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                    color = if (selected) GrabbitColors.AccentText else GrabbitColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    }
}

@Composable
private fun QuickControlBottomBar(
    failedCount: Int,
    selecting: Boolean,
    onQuickAdd: () -> Unit,
    onOpenPriority: () -> Unit,
    onRetryAllFailed: () -> Unit,
    onToggleMultiSelect: () -> Unit
) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 8.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier
                .fillMaxWidth()
                .glassPanel(RoundedCornerShape(16.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                .padding(horizontal = 10.dp, vertical = 8.dp)
        ) {
            Button(
                onClick = onQuickAdd,
                shape = RoundedCornerShape(12.dp),
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = GrabbitColors.Accent,
                    contentColor = GrabbitColors.AccentText
                )
            ) {
                Icon(Icons.Default.Add, contentDescription = "Add links", modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(4.dp))
                Text("Add", fontWeight = FontWeight.SemiBold, maxLines = 1)
            }
            AssistChip(
                onClick = onOpenPriority,
                leadingIcon = { Icon(Icons.Default.LowPriority, contentDescription = null, modifier = Modifier.size(16.dp)) },
                label = { Text("Priority", maxLines = 1) },
                colors = AssistChipDefaults.assistChipColors(
                    containerColor = GrabbitColors.Surface,
                    labelColor = GrabbitColors.Text,
                    leadingIconContentColor = GrabbitColors.Accent
                ),
                border = BorderStroke(1.dp, GrabbitColors.Edge)
            )
            if (failedCount > 0) {
                AssistChip(
                    onClick = onRetryAllFailed,
                    leadingIcon = { Icon(Icons.Default.Refresh, contentDescription = null, modifier = Modifier.size(16.dp)) },
                    label = { Text("Retry ($failedCount)", maxLines = 1) },
                    colors = AssistChipDefaults.assistChipColors(
                        containerColor = GrabbitColors.Danger.copy(alpha = 0.16f),
                        labelColor = GrabbitColors.Danger,
                        leadingIconContentColor = GrabbitColors.Danger
                    ),
                    border = BorderStroke(1.dp, GrabbitColors.Danger.copy(alpha = 0.4f))
                )
            }
            Spacer(Modifier.weight(1f))
            IconButton(
                onClick = onToggleMultiSelect,
                modifier = Modifier
                    .size(36.dp)
                    .clip(CircleShape)
                    .background(if (selecting) GrabbitColors.AccentSoft else GrabbitColors.Surface)
            ) {
                Icon(
                    Icons.Default.CheckBox,
                    contentDescription = "Multi-select",
                    tint = if (selecting) GrabbitColors.Accent else GrabbitColors.Muted,
                    modifier = Modifier.size(18.dp)
                )
            }
        }
    }
}

@Composable
private fun MultiSelectBottomBar(
    selected: List<DownloadJob>,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onRetryFailed: () -> Unit,
    onShare: () -> Unit,
    onDelete: () -> Unit
) {
    val hasPausable = selected.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
    val hasResumable = selected.any { it.status == JobStatus.PAUSED || it.status == JobStatus.CANCELLED }
    val hasFailed = selected.any { it.status == JobStatus.FAILED }
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 8.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceEvenly,
            modifier = Modifier
                .fillMaxWidth()
                .glassPanel(RoundedCornerShape(16.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                .padding(horizontal = 8.dp, vertical = 6.dp)
        ) {
            IconButton(onClick = onPause, enabled = hasPausable) {
                Icon(
                    Icons.Default.Pause,
                    contentDescription = "Pause selected",
                    tint = if (hasPausable) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.4f)
                )
            }
            IconButton(onClick = onResume, enabled = hasResumable) {
                Icon(
                    Icons.Default.PlayArrow,
                    contentDescription = "Resume selected",
                    tint = if (hasResumable) GrabbitColors.Accent else GrabbitColors.Muted.copy(alpha = 0.4f)
                )
            }
            IconButton(onClick = onRetryFailed, enabled = hasFailed) {
                Icon(
                    Icons.Default.Refresh,
                    contentDescription = "Retry failed selected",
                    tint = if (hasFailed) GrabbitColors.Warning else GrabbitColors.Muted.copy(alpha = 0.4f)
                )
            }
            IconButton(onClick = onShare, enabled = selected.isNotEmpty()) {
                Icon(
                    Icons.Default.Share,
                    contentDescription = "Share selected",
                    tint = if (selected.isNotEmpty()) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.4f)
                )
            }
            IconButton(onClick = onDelete, enabled = selected.isNotEmpty()) {
                Icon(
                    Icons.Default.Delete,
                    contentDescription = "Delete selected",
                    tint = if (selected.isNotEmpty()) GrabbitColors.Danger else GrabbitColors.Muted.copy(alpha = 0.4f)
                )
            }
        }
    }
}

@Composable
private fun PlaylistGroupCard(
    group: PlaylistGroup,
    onRetryFailed: () -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .glassPanel(RoundedCornerShape(12.dp), GrabbitColors.Glass, GrabbitColors.Edge)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(36.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(GrabbitColors.AccentSoft)
            ) {
                Icon(Icons.Default.PlaylistPlay, contentDescription = null, tint = GrabbitColors.Accent)
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = group.title,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = GrabbitColors.Text,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    text = group.subtitle,
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            if (group.failedJobs.isNotEmpty()) {
                AssistChip(
                    onClick = onRetryFailed,
                    leadingIcon = { Icon(Icons.Default.Refresh, contentDescription = null, modifier = Modifier.size(16.dp)) },
                    label = { Text("Retry ${group.failedJobs.size}") },
                    colors = AssistChipDefaults.assistChipColors(
                        containerColor = GrabbitColors.Danger.copy(alpha = 0.16f),
                        labelColor = GrabbitColors.Danger,
                        leadingIconContentColor = GrabbitColors.Danger
                    ),
                    border = BorderStroke(1.dp, GrabbitColors.Danger.copy(alpha = 0.4f))
                )
            }
        }
        GlowProgress(
            progress = group.progress,
            fill = if (group.activeCount > 0) GrabbitColors.Accent else GrabbitColors.Success,
            track = GrabbitColors.Elevated,
            active = group.activeCount > 0,
            modifier = Modifier.fillMaxWidth()
        )
        Row(
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                "${group.doneCount}/${group.jobs.size} done",
                style = MaterialTheme.typography.labelSmall,
                color = GrabbitColors.Success
            )
            if (group.activeCount > 0) {
                Text(
                    "${group.activeCount} active",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Accent
                )
            }
            if (group.failedJobs.isNotEmpty()) {
                Text(
                    "${group.failedJobs.size} failed",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Danger
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SitePrioritySheet(
    sites: List<String>,
    jobs: List<DownloadJob>,
    siteConcurrency: Map<String, Int> = emptyMap(),
    onSetSiteConcurrency: (String, Int?) -> Unit = { _, _ -> },
    onMove: (String, Int) -> Unit,
    onResumeOnly: (String) -> Unit,
    onPauseExcept: (String) -> Unit,
    onDismiss: () -> Unit
) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text(
                "Site Priority & Queue Focus",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                color = GrabbitColors.Text
            )
            Text(
                "Reorder active sites or focus the downloader on a single host.",
                style = MaterialTheme.typography.bodySmall,
                color = GrabbitColors.Muted
            )
            if (sites.isEmpty()) {
                Text(
                    "No active sites in the queue right now.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = GrabbitColors.Muted,
                    modifier = Modifier.padding(vertical = 16.dp)
                )
            } else {
                sites.forEachIndexed { index, host ->
                    val hostJobs = jobs.filter {
                        SiteQueueOps.hostOf(it) == host && it.status != JobStatus.DONE && it.status != JobStatus.CANCELLED
                    }
                    val runningCount = hostJobs.count { it.status == JobStatus.RUNNING }
                    val queuedCount = hostJobs.count { it.status == JobStatus.QUEUED }
                    val pausedCount = hostJobs.count { it.status == JobStatus.PAUSED }
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .glassPanel(RoundedCornerShape(12.dp), GrabbitColors.Glass, GrabbitColors.Edge)
                            .padding(10.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Surface(
                                color = GrabbitColors.AccentSoft,
                                shape = RoundedCornerShape(6.dp)
                            ) {
                                Text(
                                    "#${index + 1}",
                                    style = MaterialTheme.typography.labelSmall,
                                    fontWeight = FontWeight.Bold,
                                    color = GrabbitColors.Accent,
                                    modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                                )
                            }
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    host,
                                    style = MaterialTheme.typography.bodyMedium,
                                    fontWeight = FontWeight.SemiBold,
                                    color = GrabbitColors.Text,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Text(
                                    "$runningCount running · $queuedCount queued · $pausedCount paused",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Muted
                                )
                            }
                            IconButton(
                                onClick = { onMove(host, -1) },
                                enabled = index > 0,
                                modifier = Modifier.size(32.dp)
                            ) {
                                Icon(
                                    Icons.Default.ArrowUpward,
                                    contentDescription = "Move up",
                                    tint = if (index > 0) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.35f),
                                    modifier = Modifier.size(18.dp)
                                )
                            }
                            IconButton(
                                onClick = { onMove(host, 1) },
                                enabled = index < sites.lastIndex,
                                modifier = Modifier.size(32.dp)
                            ) {
                                Icon(
                                    Icons.Default.ArrowDownward,
                                    contentDescription = "Move down",
                                    tint = if (index < sites.lastIndex) GrabbitColors.Text else GrabbitColors.Muted.copy(alpha = 0.35f),
                                    modifier = Modifier.size(18.dp)
                                )
                            }
                        }
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Text(
                                "Per site:",
                                style = MaterialTheme.typography.labelSmall,
                                color = GrabbitColors.Muted
                            )
                            val currentLimit = siteConcurrency[host]
                            listOf(null to "Auto", 1 to "1", 2 to "2", 3 to "3").forEach { (limit, label) ->
                                val selected = currentLimit == limit
                                FilterChip(
                                    selected = selected,
                                    onClick = { onSetSiteConcurrency(host, limit) },
                                    label = {
                                        Text(
                                            label,
                                            style = MaterialTheme.typography.labelSmall,
                                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal
                                        )
                                    },
                                    colors = FilterChipDefaults.filterChipColors(
                                        containerColor = GrabbitColors.Elevated,
                                        labelColor = GrabbitColors.Text,
                                        selectedContainerColor = GrabbitColors.Accent,
                                        selectedLabelColor = GrabbitColors.AccentText
                                    ),
                                    border = FilterChipDefaults.filterChipBorder(
                                        enabled = true,
                                        selected = selected,
                                        borderColor = GrabbitColors.Edge,
                                        selectedBorderColor = GrabbitColors.Accent
                                    )
                                )
                            }
                        }
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            OutlinedButton(
                                onClick = { onResumeOnly(host) },
                                modifier = Modifier.weight(1f),
                                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                                border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.6f))
                            ) {
                                Text(
                                    "Resume only this site",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Accent,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                            OutlinedButton(
                                onClick = { onPauseExcept(host) },
                                modifier = Modifier.weight(1f),
                                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                                border = BorderStroke(1.dp, GrabbitColors.Edge)
                            ) {
                                Text(
                                    "Pause all except this site",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Text,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun EngineBadge(ready: Boolean, error: String?) {
    val (text, color) = when {
        ready -> "ready" to GrabbitColors.Success
        error != null -> "engine error" to GrabbitColors.Danger
        else -> "loading…" to GrabbitColors.Warning
    }
    Surface(color = color.copy(alpha = 0.16f), shape = RoundedCornerShape(6.dp)) {
        Text(
            text,
            color = color,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
        )
    }
}

@Composable
private fun OverflowMenu(
    canPause: Boolean,
    canResume: Boolean,
    canClear: Boolean,
    onCompress: () -> Unit,
    onPauseAll: () -> Unit,
    onResumeAll: () -> Unit,
    onClear: () -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { expanded = true }) {
            Icon(Icons.Default.MoreVert, contentDescription = "More")
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            listOf(
                Triple("Pause all", canPause, onPauseAll),
                Triple("Resume all", canResume, onResumeAll),
                Triple("Compress videos…", true, onCompress),
                Triple("Clear completed…", canClear, onClear)
            ).forEach { (label, enabled, action) ->
                DropdownMenuItem(
                    text = { Text(label) },
                    enabled = enabled,
                    onClick = {
                        expanded = false
                        action()
                    }
                )
            }
        }
    }
}

@Composable
private fun SortMenu(prefs: ListPrefs, onChange: (ListPrefs) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val current = SORT_CHOICES.first { it.key == prefs.sort && it.ascending == prefs.ascending }
    Box {
        AssistChip(
            onClick = { expanded = true },
            leadingIcon = { Icon(Icons.Default.SwapVert, contentDescription = "Sort", Modifier.size(18.dp)) },
            label = { Text(current.label) }
        )
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            SORT_CHOICES.forEach { choice ->
                DropdownMenuItem(
                    text = { Text(choice.label) },
                    trailingIcon = { if (choice == current) Icon(Icons.Default.Check, contentDescription = "Selected") },
                    onClick = {
                        onChange(prefs.copy(sort = choice.key, ascending = choice.ascending))
                        expanded = false
                    }
                )
            }
            HorizontalDivider()
            DropdownMenuItem(
                text = { Text("Active first") },
                trailingIcon = { Checkbox(checked = prefs.activeFirst, onCheckedChange = null) },
                onClick = { onChange(prefs.copy(activeFirst = !prefs.activeFirst)) }
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
private fun FilterSheet(
    jobs: List<DownloadJob>,
    prefs: ListPrefs,
    onChange: (ListPrefs) -> Unit,
    onDismiss: () -> Unit
) {
    val types = remember(jobs) { jobs.groupingBy(JobList::categoryOf).eachCount().toList().sortedByDescending { it.second } }
    val sites = remember(jobs) {
        jobs.groupingBy(JobList::siteOf).eachCount().filterKeys { it.isNotEmpty() }.toList().sortedByDescending { it.second }
    }
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = GrabbitColors.Surface) {
        Column(
            modifier = Modifier
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 8.dp)
        ) {
            Text("File type", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = prefs.type == null, onClick = { onChange(prefs.copy(type = null)) }, label = { Text("Any") })
                types.forEach { (type, count) ->
                    FilterChip(
                        selected = prefs.type == type,
                        onClick = { onChange(prefs.copy(type = type)) },
                        label = { Text("$type $count") }
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Text("Source site", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = prefs.site == null, onClick = { onChange(prefs.copy(site = null)) }, label = { Text("Any") })
                sites.forEach { (site, count) ->
                    FilterChip(
                        selected = prefs.site == site,
                        onClick = { onChange(prefs.copy(site = site)) },
                        label = { Text("$site $count") }
                    )
                }
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = { onChange(prefs.copy(type = null, site = null)) }) { Text("Reset") }
                TextButton(onClick = onDismiss) { Text("Done") }
            }
        }
    }
}

@Composable
private fun RemoveDialog(request: Removal, onDismiss: () -> Unit, onConfirm: (deleteFiles: Boolean) -> Unit) {
    var deleteFiles by remember { mutableStateOf(false) }
    val count = request.jobs.size
    val files = request.jobs.count { it.status == JobStatus.DONE && !it.filePath.isNullOrBlank() }
    val running = request.jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = {
            Text(if (request.clearing) "Clear completed?" else if (count == 1) "Remove download?" else "Remove $count downloads?")
        },
        text = {
            Column {
                Text(
                    when {
                        request.clearing -> "$count finished or cancelled entries leave the list."
                        count == 1 -> request.jobs[0].title
                        else -> "They leave the list."
                    } + if (running) "\nDownloads still running are stopped." else ""
                )
                if (files > 0) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { deleteFiles = !deleteFiles }
                    ) {
                        Checkbox(checked = deleteFiles, onCheckedChange = { deleteFiles = it })
                        Text(if (files == 1) "Also delete the file" else "Also delete the $files files")
                    }
                    if (deleteFiles) {
                        Text(
                            "Deleted files cannot be recovered.",
                            color = GrabbitColors.Danger,
                            style = MaterialTheme.typography.labelSmall
                        )
                    }
                }
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(deleteFiles) }) { Text(if (deleteFiles) "Delete" else "Remove") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun RenameDialog(job: DownloadJob, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    val fileName = job.filePath.orEmpty().substringAfterLast('/')
    var name by remember { mutableStateOf(fileName.substringBeforeLast('.')) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = { Text("Rename file") },
        text = {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("New name") },
                suffix = { if ('.' in fileName) Text("." + fileName.substringAfterLast('.')) },
                modifier = Modifier.fillMaxWidth()
            )
        },
        confirmButton = { Button(onClick = { onConfirm(name.trim()) }, enabled = name.isNotBlank()) { Text("Rename") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun EmptyState(title: String, body: String, action: @Composable () -> Unit = {}) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.padding(32.dp)) {
            Icon(Icons.Default.Download, contentDescription = null, tint = GrabbitColors.Muted, modifier = Modifier.size(48.dp))
            Spacer(Modifier.height(12.dp))
            Text(title, style = MaterialTheme.typography.titleMedium, color = GrabbitColors.Text)
            Spacer(Modifier.height(6.dp))
            Text(body, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
            Spacer(Modifier.height(12.dp))
            action()
        }
    }
}

@Composable
private fun ClipboardBanner(url: String, onDownload: () -> Unit, onPlaylist: () -> Unit, onDismiss: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = GrabbitColors.Glass),
        border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.5f)),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 6.dp)
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Default.ContentPaste, contentDescription = null, tint = GrabbitColors.Accent, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text(
                    "Link detected in clipboard",
                    style = MaterialTheme.typography.labelLarge,
                    color = GrabbitColors.Text,
                    modifier = Modifier.weight(1f)
                )
                IconButton(onClick = onDismiss, modifier = Modifier.size(24.dp)) {
                    Icon(Icons.Default.Close, contentDescription = "Dismiss", tint = GrabbitColors.Muted)
                }
            }
            Text(
                url,
                style = MaterialTheme.typography.bodySmall,
                color = GrabbitColors.Muted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(vertical = 4.dp)
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = onDownload) { Text("Download video") }
                OutlinedButton(onClick = onPlaylist) { Text("List playlist") }
            }
        }
    }
}
