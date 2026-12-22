package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckBox
import androidx.compose.material.icons.filled.CheckBoxOutlineBlank
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.HighQuality
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.PlaylistPlay
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.SelectAll
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.SwapVert
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.core.ListPrefs
import com.grabbit.android.core.SortKey
import com.grabbit.android.core.StatusFilter
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.common.Choice
import com.grabbit.android.ui.common.ClipboardBanner
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.OnPaper
import com.grabbit.android.ui.common.PaperItem
import com.grabbit.android.ui.common.PaperMenu
import com.grabbit.android.ui.stage.JobPicture
import com.grabbit.android.ui.stage.Tiles
import com.grabbit.android.ui.theme.GrabbitColors

enum class DownloadsTab(val label: String) {
    ACTIVE("Queue"),
    LIBRARY("Finished"),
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
                key.startsWith("pl:") -> "Playlist from $host"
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
    onRetryAllFailed: () -> Unit = {},
    prompts: JobPrompts,
    onBack: () -> Unit,
    onOpenCompress: () -> Unit,
    startTab: DownloadsTab? = null,
    startSelected: Long? = null,
    onStartConsumed: () -> Unit = {}
) {
    var activeTab by rememberSaveable { mutableStateOf(DownloadsTab.ACTIVE) }
    var showAddDialog by rememberSaveable { mutableStateOf(false) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    var selectedIds by remember { mutableStateOf(emptySet<Long>()) }
    var multiSelectMode by remember { mutableStateOf(false) }
    var expandedJobId by remember { mutableStateOf<Long?>(null) }
    var showFilters by remember { mutableStateOf(false) }
    var showPrioritySheet by remember { mutableStateOf(false) }

    LaunchedEffect(startTab, startSelected) {
        if (startTab == null && startSelected == null) return@LaunchedEffect
        activeTab = startTab ?: DownloadsTab.ACTIVE
        if (startSelected != null) {
            val done = jobs.firstOrNull { it.id == startSelected }?.status == JobStatus.DONE
            if (done) activeTab = DownloadsTab.LIBRARY
            // A filter must not hide the row that was asked for.
            query = ""
            searching = false
            onPrefsChange(prefs.copy(status = StatusFilter.ALL, type = null, site = null))
            selectedIds = setOf(startSelected)
        }
        onStartConsumed()
    }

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
        containerColor = GrabbitColors.Bg,
        contentWindowInsets = WindowInsets(0),
        topBar = {
            Column(Modifier.fillMaxWidth().background(GrabbitColors.Bg)) {
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(start = 4.dp, end = 4.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    if (selecting) {
                        IconButton(onClick = ::exitSelection) {
                            Icon(Icons.Default.Close, contentDescription = "Stop selecting")
                        }
                        Text(
                            if (selected.isEmpty()) "Select items" else "${selected.size} selected",
                            style = MaterialTheme.typography.titleLarge,
                            color = GrabbitColors.Text,
                            maxLines = 1,
                            modifier = Modifier.weight(1f)
                        )
                        IconButton(
                            onClick = { selectedIds = currentTabJobs.map { it.id }.toSet() },
                            enabled = currentTabJobs.isNotEmpty()
                        ) {
                            Icon(Icons.Default.SelectAll, contentDescription = "Select all")
                        }
                        IconButton(onClick = { prompts.qualitySelection = selected }, enabled = selected.isNotEmpty()) {
                            Icon(Icons.Default.HighQuality, contentDescription = "Change quality")
                        }
                        IconButton(onClick = { prompts.settings = selected }, enabled = selected.isNotEmpty()) {
                            Icon(Icons.Default.Settings, contentDescription = "Edit download settings")
                        }
                        IconButton(onClick = { onShare(selected) }, enabled = selected.isNotEmpty()) {
                            Icon(Icons.Default.Share, contentDescription = "Share")
                        }
                        IconButton(onClick = { prompts.remove(selected) }, enabled = selected.isNotEmpty()) {
                            Icon(Icons.Default.Delete, contentDescription = "Delete")
                        }
                    } else {
                        IconButton(onClick = onBack) {
                            Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to Now")
                        }
                        Text(
                            "Downloads",
                            style = MaterialTheme.typography.headlineSmall,
                            color = GrabbitColors.Text,
                            maxLines = 1,
                            modifier = Modifier.weight(1f)
                        )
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
                            onCompress = onOpenCompress,
                            onPauseAll = onPauseAll,
                            onResumeAll = onResumeAll,
                            onClear = { prompts.remove(finished, clearing = true) }
                        )
                    }
                }
                EngineLine(ytDlpReady, ytDlpInitError)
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
                        .padding(horizontal = 16.dp, vertical = 6.dp)
                )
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
                    onDelete = { prompts.remove(selected) }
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
                        horizontalArrangement = Arrangement.spacedBy(2.dp),
                        modifier = Modifier
                            .horizontalScroll(rememberScrollState())
                            .padding(horizontal = 16.dp, vertical = 4.dp)
                    ) {
                        StatusFilter.entries.forEach { status ->
                            Choice("${status.label} ${counts[status]}", prefs.status == status) {
                                onPrefsChange(prefs.copy(status = status))
                            }
                        }
                    }
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 2.dp)
                ) {
                    Box(modifier = Modifier.weight(1f)) {
                        val filters = listOfNotNull(prefs.type, prefs.site)
                        FlatButton(
                            if (filters.isEmpty()) "Filter" else filters.joinToString(", "),
                            { showFilters = true },
                            icon = Icons.Default.FilterList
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
                        if (speed > 0) ", ${Categories.formatBytes(speed)}/s" else "",
                    style = MaterialTheme.typography.bodyMedium,
                    color = GrabbitColors.Muted,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp)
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
                    onDismiss = onDismissClipboard,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)
                )
            }

            when (activeTab) {
                DownloadsTab.ACTIVE -> {
                    if (jobs.isEmpty()) {
                        EmptyState(
                            title = "No downloads yet",
                            body = "Tap Add below to paste links, share from any app, or find videos with the built-in Browser."
                        )
                    } else if (activeJobs.isEmpty()) {
                        EmptyState(
                            title = "Queue is clear",
                            body = if (libraryJobs.isNotEmpty()) "All matching downloads have finished. Check the Finished tab."
                            else "No active download fits these filters."
                        ) {
                            if (prefs.status != StatusFilter.ALL || prefs.type != null || prefs.site != null || query.isNotBlank()) {
                                OutlinedButton(onClick = {
                                    closeSearch()
                                    onPrefsChange(prefs.copy(status = StatusFilter.ALL, type = null, site = null))
                                }) { Text("Show all") }
                            } else if (libraryJobs.isNotEmpty()) {
                                OutlinedButton(onClick = { activeTab = DownloadsTab.LIBRARY }) { Text("Show finished") }
                            }
                        }
                    } else {
                        LazyColumn(
                            contentPadding = PaddingValues(top = 4.dp, bottom = 16.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            items(activeJobs, key = { it.id }) { job ->
                                JobCard(
                                    job = job,
                                    actions = actions,
                                    prompts = prompts,
                                    selecting = selecting,
                                    selected = job.id in selectedIds,
                                    onToggleSelected = {
                                        selectedIds = if (job.id in selectedIds) selectedIds - job.id else selectedIds + job.id
                                    },
                                    priorityRank = rankFor(job),
                                    expanded = expandedJobId == job.id,
                                    onToggleExpand = {
                                        expandedJobId = if (expandedJobId == job.id) null else job.id
                                    },
                                    heldForWifi = heldForWifi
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
                            contentPadding = PaddingValues(top = 4.dp, bottom = 16.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            items(libraryJobs, key = { it.id }) { job ->
                                JobCard(
                                    job = job,
                                    actions = actions,
                                    prompts = prompts,
                                    selecting = selecting,
                                    selected = job.id in selectedIds,
                                    onToggleSelected = {
                                        selectedIds = if (job.id in selectedIds) selectedIds - job.id else selectedIds + job.id
                                    },
                                    priorityRank = null,
                                    expanded = expandedJobId == job.id,
                                    onToggleExpand = {
                                        expandedJobId = if (expandedJobId == job.id) null else job.id
                                    },
                                    heldForWifi = false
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
                            FlatButton("Add playlist", { onOpenPlaylistUrl("") }, icon = Icons.Default.PlaylistPlay)
                        }
                    } else {
                        LazyColumn(
                            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(20.dp),
                            modifier = Modifier.fillMaxSize()
                        ) {
                            item { FlatButton("Add playlist", { onOpenPlaylistUrl("") }, icon = Icons.Default.PlaylistPlay) }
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

    JobDialogs(prompts, actions, onDelete, onRemoved = ::exitSelection)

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
    Row(modifier = modifier, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        DownloadsTab.entries.forEach { tab ->
            val count = when (tab) {
                DownloadsTab.ACTIVE -> activeCount
                DownloadsTab.LIBRARY -> libraryCount
                DownloadsTab.PLAYLISTS -> playlistsCount
            }
            Choice(
                if (count > 0) "${tab.label} $count" else tab.label,
                tab == activeTab,
                Modifier.weight(1f)
            ) { onSelect(tab) }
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
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .background(GrabbitColors.Surface)
            .padding(horizontal = 12.dp, vertical = 8.dp)
    ) {
        FlatButton("Add", onQuickAdd, icon = Icons.Default.Add, main = true, description = "Add links")
        FlatButton("Priority", onOpenPriority)
        if (failedCount > 0) {
            FlatButton("Retry ($failedCount)", onRetryAllFailed, tint = GrabbitColors.Danger)
        }
        Spacer(Modifier.weight(1f))
        FlatButton(null, onToggleMultiSelect, icon = Icons.Default.CheckBox, description = "Multi-select")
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
    Box(modifier = Modifier.fillMaxWidth().background(GrabbitColors.Surface)) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceEvenly,
            modifier = Modifier
                .fillMaxWidth()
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
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = group.title,
                    style = MaterialTheme.typography.titleLarge,
                    color = GrabbitColors.Text,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    text = group.subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = GrabbitColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            if (group.failedJobs.isNotEmpty()) {
                FlatButton("Retry ${group.failedJobs.size}", onRetryFailed, tint = GrabbitColors.Danger)
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(2.dp), modifier = Modifier.fillMaxWidth()) {
            group.jobs.take(4).forEach { job ->
                JobPicture(job, Tiles.filled(job, emptyList()), Modifier.weight(1f).aspectRatio(16f / 9f))
            }
            repeat(4 - group.jobs.size.coerceAtMost(4)) { Spacer(Modifier.weight(1f)) }
        }
        Box(Modifier.fillMaxWidth().height(6.dp).background(GrabbitColors.Elevated)) {
            Box(
                Modifier.fillMaxHeight().fillMaxWidth(group.progress.coerceIn(0f, 1f))
                    .background(if (group.activeCount > 0) GrabbitColors.Accent else GrabbitColors.Text)
            )
        }
        Text(
            listOfNotNull(
                "${group.doneCount} of ${group.jobs.size} done",
                "${group.activeCount} active".takeIf { group.activeCount > 0 },
                "${group.failedJobs.size} failed".takeIf { group.failedJobs.isNotEmpty() }
            ).joinToString(", "),
            style = MaterialTheme.typography.bodySmall,
            color = if (group.failedJobs.isNotEmpty()) GrabbitColors.Danger else GrabbitColors.Muted
        )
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
                "Site priority",
                style = MaterialTheme.typography.headlineSmall,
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
                            .padding(vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                "${index + 1}",
                                style = MaterialTheme.typography.headlineSmall,
                                color = GrabbitColors.Text
                            )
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
                                    "$runningCount running, $queuedCount queued, $pausedCount paused",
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
                                Choice(label, currentLimit == limit) { onSetSiteConcurrency(host, limit) }
                            }
                        }
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            FlatButton("Only this site", { onResumeOnly(host) }, Modifier.weight(1f), description = "Resume only this site")
                            FlatButton("Pause others", { onPauseExcept(host) }, Modifier.weight(1f), description = "Pause all except this site")
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun EngineLine(ready: Boolean, error: String?) {
    if (ready) return
    Text(
        if (error != null) "Download engine error: $error" else "Loading the download engine…",
        color = if (error != null) GrabbitColors.Danger else GrabbitColors.Warning,
        style = MaterialTheme.typography.bodySmall,
        maxLines = 3,
        overflow = TextOverflow.Ellipsis,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp)
    )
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
        PaperMenu(expanded, { expanded = false }) {
            listOf(
                Triple("Pause all", canPause, onPauseAll),
                Triple("Resume all", canResume, onResumeAll),
                Triple("Compress videos…", true, onCompress),
                Triple("Clear completed…", canClear, onClear)
            ).forEach { (label, enabled, action) ->
                PaperItem(label, enabled) {
                    expanded = false
                    action()
                }
            }
        }
    }
}

@Composable
private fun SortMenu(prefs: ListPrefs, onChange: (ListPrefs) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val current = SORT_CHOICES.first { it.key == prefs.sort && it.ascending == prefs.ascending }
    Box {
        FlatButton(current.label, { expanded = true }, icon = Icons.Default.SwapVert, description = "Sort: ${current.label}")
        PaperMenu(expanded, { expanded = false }) {
            SORT_CHOICES.forEach { choice ->
                PaperItem(
                    choice.label,
                    trailing = { if (choice == current) Icon(Icons.Default.Check, contentDescription = "Selected", tint = OnPaper) }
                ) {
                    onChange(prefs.copy(sort = choice.key, ascending = choice.ascending))
                    expanded = false
                }
            }
            HorizontalDivider()
            PaperItem(
                "Active first",
                trailing = { Icon(if (prefs.activeFirst) Icons.Default.CheckBox else Icons.Default.CheckBoxOutlineBlank, contentDescription = null, tint = OnPaper) }
            ) { onChange(prefs.copy(activeFirst = !prefs.activeFirst)) }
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
            Text("File type", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(bottom = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Choice("Any", prefs.type == null) { onChange(prefs.copy(type = null)) }
                types.forEach { (type, count) ->
                    Choice("$type $count", prefs.type == type) { onChange(prefs.copy(type = type)) }
                }
            }
            Spacer(Modifier.height(16.dp))
            Text("Source site", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(bottom = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Choice("Any", prefs.site == null) { onChange(prefs.copy(site = null)) }
                sites.forEach { (site, count) ->
                    Choice("$site $count", prefs.site == site) { onChange(prefs.copy(site = site)) }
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
private fun EmptyState(title: String, body: String, action: @Composable () -> Unit = {}) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 32.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Text(title, style = MaterialTheme.typography.headlineMedium, color = GrabbitColors.Text)
        Text(body, style = MaterialTheme.typography.bodyLarge, color = GrabbitColors.Muted)
        action()
    }
}
