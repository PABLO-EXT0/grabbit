package com.grabbit.android.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.core.PlaylistEstimateCalculator
import com.grabbit.android.core.Quality
import com.grabbit.android.engine.PlaylistEntry
import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.ui.PlaylistUiState
import com.grabbit.android.ui.common.Ask
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.OnPaper
import com.grabbit.android.ui.common.OnPaperMuted
import com.grabbit.android.ui.common.PaperItem
import com.grabbit.android.ui.common.PaperMenu
import com.grabbit.android.ui.common.RiverPicture
import com.grabbit.android.ui.common.SquareButton
import com.grabbit.android.ui.common.SquareCheck
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.SmallVesselShape
import com.grabbit.android.ui.theme.inkFor

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PlaylistDialog(
    initialUrl: String,
    defaultLimit: Int,
    defaultMaxHeight: Int?,
    state: PlaylistUiState,
    onFetch: (url: String, limit: Int) -> Unit,
    onToggleEntry: (String) -> Unit,
    onSelectAll: (Boolean, List<String>) -> Unit,
    onSelectFirst: (Int) -> Unit,
    onSelectWithinBudget: (Long, Int?) -> Unit,
    onDownloadSelected: (numbered: Boolean, quality: Int) -> Unit,
    onDismiss: () -> Unit
) {
    var urlInput by remember { mutableStateOf(initialUrl) }
    var limit by remember { mutableIntStateOf(defaultLimit) }
    var filterQuery by remember { mutableStateOf("") }
    var numbered by remember { mutableStateOf(true) }
    var quality by remember { mutableIntStateOf(defaultMaxHeight ?: Quality.BEST) }
    var firstCountText by remember { mutableStateOf("50") }
    // Which picking tool is open: null = none, false = first N, true = storage budget.
    var selectionMode by remember { mutableStateOf<Boolean?>(null) }
    var budgetGbText by remember { mutableStateOf("5") }
    var showDownloadConfirmation by remember { mutableStateOf(false) }
    var showLink by remember { mutableStateOf(false) }

    LaunchedEffect(initialUrl) {
        if (initialUrl.isNotBlank() && state.result == null && !state.isLoading && state.error == null) {
            onFetch(initialUrl, limit)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)
    ) {
        BigPage(Modifier.safeDrawingPadding()) {
            val res = state.result.takeIf { !state.isLoading && state.error == null }
            val filtered = remember(res?.entries, filterQuery) {
                val entries = res?.entries.orEmpty()
                if (filterQuery.isBlank()) entries
                else entries.filter { it.title.contains(filterQuery, ignoreCase = true) }
            }
            val site = remember(urlInput) { SiteQueueOps.normalizeSiteHost(urlInput) }
            val selected = res?.entries.orEmpty().filter { it.url in state.selectedUrls }
            val estimate = remember(selected, quality) { PlaylistEstimateCalculator.calculate(selected, quality) }
            val selectedCount = state.selectedUrls.size

            Column(Modifier.fillMaxSize()) {
                LazyColumn(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 16.dp)
                ) {
                    item(key = "head") {
                        Row(verticalAlignment = Alignment.Top) {
                            SquareButton(Icons.AutoMirrored.Filled.ArrowBack, "Close", onDismiss, size = 44.dp)
                            Column(Modifier.weight(1f).padding(start = 12.dp)) {
                                Text(
                                    res?.title ?: if (state.isLoading) "Reading the list" else "Playlist",
                                    style = MaterialTheme.typography.headlineMedium,
                                    maxLines = 3,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Text(
                                    res?.let { playlistSummary(it.entries.size, it.entries.count { e -> e.alreadyDownloaded }) }
                                        ?: if (state.isLoading) "One moment" else "Paste a playlist, channel or profile link",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = GrabbitColors.Muted
                                )
                                if (res != null) {
                                    Text(
                                        if (showLink) "Hide link" else "Change link or list size",
                                        style = MaterialTheme.typography.bodyMedium,
                                        textDecoration = TextDecoration.Underline,
                                        modifier = Modifier.clickable { showLink = !showLink }.padding(vertical = 8.dp)
                                    )
                                }
                            }
                        }
                    }
                    if (res == null || showLink) {
                        item(key = "link") {
                            Column(
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                                modifier = Modifier.padding(top = 12.dp)
                            ) {
                                LineField(urlInput, { urlInput = it }, "Playlist, channel or profile link", Modifier.fillMaxWidth(), clearable = true)
                                Row(
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    FlatButton(
                                        "List videos",
                                        onClick = { onFetch(urlInput.trim(), limit) },
                                        enabled = urlInput.isNotBlank() && !state.isLoading,
                                        main = res == null
                                    )
                                    LimitSelector(limit = limit, onSelect = { limit = it })
                                }
                            }
                        }
                    }
                    when {
                        state.isLoading -> item(key = "loading") {
                            Box(Modifier.fillMaxWidth().padding(48.dp), contentAlignment = Alignment.Center) {
                                CircularProgressIndicator(color = GrabbitColors.Accent)
                            }
                        }
                        state.error != null -> item(key = "error") {
                            Text(
                                state.error,
                                color = GrabbitColors.Danger,
                                style = MaterialTheme.typography.bodyLarge,
                                modifier = Modifier.padding(top = 20.dp)
                            )
                        }
                        res != null -> {
                            item(key = "tools") {
                                Column(
                                    verticalArrangement = Arrangement.spacedBy(8.dp),
                                    modifier = Modifier.padding(top = 14.dp, bottom = 8.dp)
                                ) {
                                    if (res.note.isNotBlank()) {
                                        Text(res.note, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Warning)
                                    }
                                    FlowRow(
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                        verticalArrangement = Arrangement.spacedBy(6.dp)
                                    ) {
                                        FlatButton("All", { onSelectAll(true, filtered.map { it.url }) }, Modifier.weight(1f), padding = 10.dp)
                                        FlatButton("None", { onSelectAll(false, filtered.map { it.url }) }, Modifier.weight(1f), padding = 10.dp)
                                        FlatButton(
                                            "First N",
                                            { selectionMode = if (selectionMode == false) null else false },
                                            Modifier.weight(1.2f),
                                            padding = 10.dp
                                        )
                                        FlatButton(
                                            "Budget",
                                            { selectionMode = if (selectionMode == true) null else true },
                                            Modifier.weight(1.2f),
                                            padding = 10.dp
                                        )
                                    }
                                    if (selectionMode == false) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                                        ) {
                                            LineField(
                                                firstCountText,
                                                { firstCountText = it.filter(Char::isDigit).take(5) },
                                                "How many",
                                                Modifier.width(96.dp),
                                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                                            )
                                            FlatButton(
                                                "Pick the first",
                                                onClick = {
                                                    val count = firstCountText.toIntOrNull()?.coerceIn(1, res.entries.size)
                                                    if (count != null) {
                                                        firstCountText = count.toString()
                                                        onSelectFirst(count)
                                                    }
                                                },
                                                enabled = res.entries.isNotEmpty() && firstCountText.toIntOrNull() != null
                                            )
                                        }
                                    } else if (selectionMode == true) {
                                        val budgetBytes = PlaylistEstimateCalculator.parseBudgetBytes(budgetGbText)
                                        val fit = budgetBytes?.let {
                                            PlaylistEstimateCalculator.selectWithinBudget(res.entries, quality, it)
                                        }
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                                        ) {
                                            LineField(
                                                budgetGbText,
                                                { budgetGbText = it.filter { ch -> ch.isDigit() || ch == '.' }.take(18) },
                                                "GB",
                                                Modifier.width(96.dp),
                                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal)
                                            )
                                            Text("GB", style = MaterialTheme.typography.bodyLarge)
                                            FlatButton(
                                                "Pick what fits",
                                                onClick = { budgetBytes?.let { onSelectWithinBudget(it, quality) } },
                                                enabled = budgetBytes != null
                                            )
                                        }
                                        if (fit != null) {
                                            val skipped = fit.unknownCount + fit.duplicateCount + fit.downloadedCount
                                            Text(
                                                "${plural(fit.entries.size, "video")} fit, about ${formatBytes(fit.bytes)}. " +
                                                    (if (skipped > 0) "$skipped skipped (unknown size, duplicates, or already downloaded). " else "") +
                                                    "An estimate, real files may differ.",
                                                style = MaterialTheme.typography.bodySmall,
                                                color = GrabbitColors.Muted
                                            )
                                        } else {
                                            Text(
                                                "Enter a budget above 0 GB.",
                                                style = MaterialTheme.typography.bodySmall,
                                                color = GrabbitColors.Warning
                                            )
                                        }
                                    }
                                    if (selectionMode != null) {
                                        Text(
                                            "Videos you already have are skipped, later ones do not take their place.",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = GrabbitColors.Muted
                                        )
                                    }
                                    LineField(
                                        filterQuery, { filterQuery = it }, "Filter by title", Modifier.fillMaxWidth(),
                                        icon = Icons.Default.Search, clearable = true
                                    )
                                }
                            }
                            items(filtered, key = { it.url }) { entry ->
                                EntryRow(entry, entry.url in state.selectedUrls, site) { onToggleEntry(entry.url) }
                            }
                        }
                    }
                }

                if (res != null) {
                    Tray(
                        count = selectedCount,
                        estimate = estimateLine(selectedCount, estimate.bytes, estimate.unknownCount),
                        quality = quality,
                        onQuality = { quality = it },
                        numbered = numbered,
                        onNumbered = { numbered = it },
                        onDownload = { showDownloadConfirmation = true }
                    )
                }
            }

            if (showDownloadConfirmation && res != null) {
                Ask(
                    "Download ${plural(selectedCount, "video")}?",
                    yes = "Download $selectedCount",
                    onYes = {
                        showDownloadConfirmation = false
                        onDownloadSelected(numbered, quality)
                    },
                    onClose = { showDownloadConfirmation = false },
                    no = "Back"
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("${res.title}, ${res.entries.size} videos listed")
                        Text("About ${formatBytes(estimate.bytes)} in ${Quality.label(quality)}")
                        if (estimate.unknownCount > 0) {
                            Text("${estimate.unknownCount} video(s) have no duration, so they aren't included in the estimate.")
                        }
                        state.availableSharedBytes?.let {
                            Text("Free shared storage: ${formatBytes(it)}")
                            Text("Available space can differ for this destination due to Android storage access limits.")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun EntryRow(entry: PlaylistEntry, checked: Boolean, site: String, onToggle: () -> Unit) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .toggleable(value = checked, role = Role.Checkbox) { onToggle() }
            .padding(vertical = 8.dp)
    ) {
        SquareCheck(checked)
        RiverPicture(
            null,
            remember(site) { inkFor(site) },
            entry.ext.uppercase().takeIf { it.length in 1..4 } ?: "MP4",
            Modifier.padding(start = 12.dp).width(80.dp).aspectRatio(16f / 9f),
            level = if (checked) 1f else 0f,
            shape = SmallVesselShape
        )
        Column(Modifier.weight(1f).padding(start = 12.dp)) {
            Text(
                "${entry.number}. ${entry.title}",
                style = MaterialTheme.typography.bodyMedium,
                color = if (checked) GrabbitColors.Text else GrabbitColors.Muted,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis
            )
            val length = entry.durationSec?.takeIf { it > 0 }?.let { formatLength(it) }
            val line = listOfNotNull("Already in downloads".takeIf { entry.alreadyDownloaded }, length).joinToString(", ")
            if (line.isNotEmpty()) {
                Text(
                    line,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (entry.alreadyDownloaded) GrabbitColors.Success else GrabbitColors.Muted
                )
            }
        }
    }
}

/** The tray at the foot, under a line of ink: what is picked, how big, in which quality, and Download. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Tray(
    count: Int,
    estimate: String,
    quality: Int,
    onQuality: (Int) -> Unit,
    numbered: Boolean,
    onNumbered: (Boolean) -> Unit,
    onDownload: () -> Unit
) {
    var menu by remember { mutableStateOf(false) }
    val line = GrabbitColors.Text
    Column(
        Modifier.fillMaxWidth()
            .drawBehind { drawLine(line, Offset.Zero, Offset(size.width, 0f), 3.dp.toPx()) }
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        // With large text the choices drop under the count instead of squeezing it.
        FlowRow(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Column(Modifier.align(Alignment.CenterVertically)) {
                Text(plural(count, "video"), style = MaterialTheme.typography.titleLarge, color = OnPaper)
                Text(estimate, style = MaterialTheme.typography.bodySmall, color = OnPaperMuted)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .toggleable(value = numbered, role = Role.Checkbox, onValueChange = onNumbered)
                    .padding(horizontal = 8.dp, vertical = 8.dp)
                    .semantics { contentDescription = "Number the files" }
            ) {
                SquareCheck(numbered)
                Text("Number", style = MaterialTheme.typography.bodyMedium, color = OnPaper, modifier = Modifier.padding(start = 6.dp))
            }
            Box {
                FlatButton(Quality.label(quality), { menu = true })
                PaperMenu(menu, { menu = false }) {
                    Quality.options.forEach { (value, label) ->
                        PaperItem(label) {
                            menu = false
                            onQuality(value)
                        }
                    }
                }
            }
            }
        }
        FlatButton("Download $count", onDownload, Modifier.fillMaxWidth().heightIn(min = 54.dp), main = true, enabled = count > 0)
    }
}

private fun formatLength(seconds: Long): String =
    if (seconds >= 3600) "%d:%02d:%02d".format(java.util.Locale.US, seconds / 3600, seconds / 60 % 60, seconds % 60)
    else "%d:%02d".format(java.util.Locale.US, seconds / 60, seconds % 60)

private fun formatBytes(bytes: Long): String {
    if (bytes <= 0L) return "0 B"
    val units = listOf("B", "KB", "MB", "GB", "TB")
    var value = bytes.toDouble()
    var unit = 0
    while (value >= 1024 && unit < units.lastIndex) {
        value /= 1024
        unit++
    }
    return if (unit == 0) "${value.toLong()} ${units[unit]}" else "%.1f %s".format(java.util.Locale.US, value, units[unit])
}

internal val PLAYLIST_LIMITS = listOf(200, 500, 1000, 5000)

@Composable
private fun LimitSelector(limit: Int, onSelect: (Int) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val options = PLAYLIST_LIMITS
    Box {
        FlatButton("List up to $limit", onClick = { expanded = true })
        PaperMenu(expanded, { expanded = false }) {
            options.forEach { opt ->
                PaperItem("$opt videos") {
                    onSelect(opt)
                    expanded = false
                }
            }
        }
    }
}
