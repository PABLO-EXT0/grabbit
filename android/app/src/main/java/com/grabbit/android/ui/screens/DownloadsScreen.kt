package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.HighQuality
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PlaylistPlay
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.SelectAll
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material.icons.filled.SwapVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.IconButton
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
import com.grabbit.android.ui.theme.GrabbitColors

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
    actions: JobActions
) {
    var showCompress by rememberSaveable { mutableStateOf(false) }
    if (showCompress) {
        CompressScreen(jobs, compressedPaths, compressStatus, compressPreset, onCompress) { showCompress = false }
        return
    }
    var showAddDialog by rememberSaveable { mutableStateOf(false) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    var selectedIds by remember { mutableStateOf(emptySet<Long>()) }
    var showFilters by remember { mutableStateOf(false) }
    var removal by remember { mutableStateOf<Removal?>(null) }
    var renaming by remember { mutableStateOf<DownloadJob?>(null) }
    var qualityJob by remember { mutableStateOf<DownloadJob?>(null) }
    var qualitySelection by remember { mutableStateOf<List<DownloadJob>?>(null) }

    val shown = remember(jobs, prefs, query) { JobList.visible(jobs, prefs, query) }
    val sections = remember(shown, prefs) { JobList.sections(shown, prefs) }
    val counts = remember(jobs, prefs, query) {
        StatusFilter.entries.associateWith { JobList.visible(jobs, prefs.copy(status = it), query).size }
    }
    // Only what is on screen can be selected, so a hidden entry is never deleted by surprise.
    val selected = shown.filter { it.id in selectedIds }
    val selecting = selected.isNotEmpty()
    val finished = jobs.filter { it.status == JobStatus.DONE || it.status == JobStatus.CANCELLED }

    fun closeSearch() {
        searching = false
        query = ""
    }
    BackHandler(enabled = selecting || searching) {
        if (selecting) selectedIds = emptySet() else closeSearch()
    }

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Color.Transparent,
                    titleContentColor = GrabbitColors.Text
                ),
                navigationIcon = {
                    if (selecting) {
                        IconButton(onClick = { selectedIds = emptySet() }) {
                            Icon(Icons.Default.Close, contentDescription = "Stop selecting")
                        }
                    }
                },
                title = {
                    if (selecting) {
                        Text("${selected.size} selected")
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
                        IconButton(onClick = { selectedIds = shown.map { it.id }.toSet() }) {
                            Icon(Icons.Default.SelectAll, contentDescription = "Select all")
                        }
                        IconButton(onClick = { qualitySelection = selected }) {
                            Icon(Icons.Default.HighQuality, contentDescription = "Change quality")
                        }
                        IconButton(onClick = { onShare(selected) }) {
                            Icon(Icons.Default.Share, contentDescription = "Share")
                        }
                        IconButton(onClick = { removal = Removal(selected) }) {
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
        },
        floatingActionButton = {
            if (!selecting) {
                FloatingActionButton(
                    onClick = { showAddDialog = true },
                    containerColor = GrabbitColors.Accent,
                    contentColor = GrabbitColors.AccentText
                ) {
                    Icon(Icons.Default.Add, contentDescription = "Add links")
                }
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
                        .padding(horizontal = 12.dp)
                )
            }

            if (jobs.isNotEmpty()) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = 12.dp)
                ) {
                    StatusFilter.entries.forEach { status ->
                        FilterChip(
                            selected = prefs.status == status,
                            onClick = { onPrefsChange(prefs.copy(status = status)) },
                            label = { Text("${status.label} ${counts[status]}") }
                        )
                    }
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp)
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
                val running = jobs.filter { it.status == JobStatus.RUNNING }
                if (running.isNotEmpty()) {
                    val speed = running.sumOf { it.speedBytesPerSec }
                    Text(
                        "${running.size} downloading" +
                            if (speed > 0) " · ${Categories.formatBytes(speed)}/s" else "",
                        style = MaterialTheme.typography.labelMedium,
                        color = GrabbitColors.Accent,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 2.dp)
                    )
                }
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

            if (jobs.isEmpty()) {
                EmptyState(
                    title = "No downloads yet",
                    body = "Tap + to paste links, share from any app, or find videos with the built-in Browser."
                )
            } else if (shown.isEmpty()) {
                EmptyState(title = "Nothing matches", body = "No download fits these filters.") {
                    OutlinedButton(onClick = {
                        closeSearch()
                        onPrefsChange(prefs.copy(status = StatusFilter.ALL, type = null, site = null))
                    }) { Text("Show all") }
                }
            } else {
                LazyColumn(
                    // The bottom space keeps the add button off the last entry's menu.
                    contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 88.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    sections.forEachIndexed { index, (heading, entries) ->
                        if (heading != null) {
                            item(key = "heading-$index-$heading") {
                                Text(
                                    heading,
                                    style = MaterialTheme.typography.labelLarge,
                                    color = GrabbitColors.Muted,
                                    modifier = Modifier.padding(start = 2.dp, top = 4.dp)
                                )
                            }
                        }
                        items(entries, key = { it.id }) { job ->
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
                                onDelete = { removal = Removal(listOf(job)) }
                            )
                        }
                    }
                }
            }
        }
    }

    if (showFilters) {
        FilterSheet(jobs, prefs, onPrefsChange, onDismiss = { showFilters = false })
    }

    removal?.let { request ->
        RemoveDialog(
            request = request,
            onDismiss = { removal = null },
            onConfirm = { deleteFiles ->
                onDelete(request.jobs, deleteFiles)
                selectedIds = emptySet()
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
            title = { Text(if (again) "Download again" else "Change quality") },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    if (again) {
                        Text("Pick a quality for the new copy. Your original file will be kept.")
                    } else {
                        Text(if (eligible == 0) "None of these downloads can change quality. Running jobs and direct video files are untouched."
                            else "$eligible of ${targets.size} selected can change quality. Unstarted downloads keep their queue position.")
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
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = GrabbitColors.Glass) {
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
        containerColor = GrabbitColors.Glass,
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
                        Text("Deleted files cannot be recovered.", color = GrabbitColors.Danger,
                            style = MaterialTheme.typography.labelSmall)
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
        containerColor = GrabbitColors.Glass,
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
