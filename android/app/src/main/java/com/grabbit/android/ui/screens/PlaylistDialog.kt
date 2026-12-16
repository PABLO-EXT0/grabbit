package com.grabbit.android.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.core.Quality
import com.grabbit.android.core.PlaylistEstimateCalculator
import com.grabbit.android.ui.PlaylistUiState
import com.grabbit.android.ui.theme.GrabbitColors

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
    var selectionMode by remember { mutableStateOf(false) }
    var budgetGbText by remember { mutableStateOf("5") }
    var showDownloadConfirmation by remember { mutableStateOf(false) }

    LaunchedEffect(initialUrl) {
        if (initialUrl.isNotBlank() && state.result == null && !state.isLoading && state.error == null) {
            onFetch(initialUrl, limit)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false)
    ) {
        Surface(
            color = GrabbitColors.Bg,
            shape = RoundedCornerShape(16.dp),
            border = BorderStroke(1.dp, GrabbitColors.Border),
            modifier = Modifier
                .fillMaxWidth(0.95f)
                .fillMaxHeight(0.88f)
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(16.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "Playlist & Channel Downloader",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = GrabbitColors.Text,
                        modifier = Modifier.weight(1f)
                    )
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Default.Close, contentDescription = "Close", tint = GrabbitColors.Muted)
                    }
                }

                Spacer(Modifier.height(8.dp))

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedTextField(
                        value = urlInput,
                        onValueChange = { urlInput = it },
                        label = { Text("Playlist, channel, or profile URL") },
                        singleLine = true,
                        modifier = Modifier.weight(1f)
                    )
                    Button(
                        onClick = { if (urlInput.isNotBlank()) onFetch(urlInput.trim(), limit) },
                        enabled = urlInput.isNotBlank() && !state.isLoading,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        )
                    ) {
                        Text("Fetch")
                    }
                }

                Spacer(Modifier.height(8.dp))

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    LimitSelector(limit = limit, onSelect = { limit = it })
                    QualitySelector(quality = quality, onSelect = { quality = it })
                }

                Spacer(Modifier.height(10.dp))

                when {
                    state.isLoading -> {
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentAlignment = Alignment.Center
                        ) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                CircularProgressIndicator(color = GrabbitColors.Accent)
                                Spacer(Modifier.height(12.dp))
                                Text("Listing videos on page…", color = GrabbitColors.Muted)
                            }
                        }
                    }
                    state.error != null -> {
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(state.error, color = GrabbitColors.Danger)
                        }
                    }
                    state.result != null -> {
                        val res = state.result
                        val filtered = remember(res.entries, filterQuery) {
                            if (filterQuery.isBlank()) res.entries
                            else res.entries.filter {
                                it.title.contains(filterQuery, ignoreCase = true)
                            }
                        }

                        if (res.note.isNotBlank()) {
                            Text(
                                res.note,
                                style = MaterialTheme.typography.labelSmall,
                                color = GrabbitColors.Warning,
                                modifier = Modifier.padding(bottom = 6.dp)
                            )
                        }

                        OutlinedTextField(
                            value = filterQuery,
                            onValueChange = { filterQuery = it },
                            label = { Text("Filter ${res.entries.size} videos") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth()
                        )

                        Spacer(Modifier.height(6.dp))

                        Row(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            if (selectionMode) OutlinedButton(onClick = { selectionMode = false }) { Text("First N") }
                            else Button(
                                onClick = { selectionMode = false },
                                colors = ButtonDefaults.buttonColors(containerColor = GrabbitColors.Accent, contentColor = GrabbitColors.AccentText)
                            ) { Text("First N") }
                            if (selectionMode) Button(
                                onClick = { selectionMode = true },
                                colors = ButtonDefaults.buttonColors(containerColor = GrabbitColors.Accent, contentColor = GrabbitColors.AccentText)
                            ) { Text("Storage budget") }
                            else OutlinedButton(onClick = { selectionMode = true }) { Text("Storage budget") }
                        }
                        Spacer(Modifier.height(6.dp))

                        if (!selectionMode) Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            OutlinedTextField(
                                value = firstCountText,
                                onValueChange = { firstCountText = it.filter(Char::isDigit).take(5) },
                                label = { Text("First #") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                                modifier = Modifier.width(112.dp)
                            )
                            OutlinedButton(
                                onClick = {
                                    val count = firstCountText.toIntOrNull()?.coerceIn(1, res.entries.size)
                                    if (count != null) {
                                        firstCountText = count.toString()
                                        onSelectFirst(count)
                                    }
                                },
                                enabled = res.entries.isNotEmpty() && firstCountText.toIntOrNull() != null
                            ) { Text("Select first") }
                            Text("in listed order", style = MaterialTheme.typography.labelSmall, color = GrabbitColors.Muted)
                        } else {
                            val budgetBytes = PlaylistEstimateCalculator.parseBudgetBytes(budgetGbText)
                            val budgetSelection = budgetBytes?.let {
                                PlaylistEstimateCalculator.selectWithinBudget(res.entries, quality, it)
                            }
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                OutlinedTextField(
                                    value = budgetGbText,
                                    onValueChange = { budgetGbText = it.filter { ch -> ch.isDigit() || ch == '.' }.take(18) },
                                    label = { Text("Budget (GB)") },
                                    singleLine = true,
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                    modifier = Modifier.width(150.dp)
                                )
                                OutlinedButton(
                                    onClick = { budgetBytes?.let { onSelectWithinBudget(it, quality) } },
                                    enabled = budgetBytes != null
                                ) { Text("Select to fit") }
                            }
                            if (budgetSelection != null) {
                                Text(
                                    "${budgetSelection.entries.size} selected · ~${formatBytes(budgetSelection.bytes)}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Muted
                                )
                                val skipped = budgetSelection.unknownCount + budgetSelection.duplicateCount + budgetSelection.downloadedCount
                                if (skipped > 0) Text(
                                    "$skipped skipped (unknown size, duplicates, or already downloaded)",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Muted
                                )
                                Text(
                                    "Estimate only; actual downloads may use more or less storage.",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GrabbitColors.Muted
                                )
                            } else {
                                Text("Enter a valid budget greater than 0 GB.", style = MaterialTheme.typography.labelSmall, color = GrabbitColors.Warning)
                            }
                        }
                        Text(
                            "Already-downloaded videos are skipped, not replaced by later videos.",
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted,
                            modifier = Modifier.padding(top = 2.dp)
                        )

                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            TextButton(onClick = { onSelectAll(true, filtered.map { it.url }) }) {
                                Text("Select All", color = GrabbitColors.Accent)
                            }
                            TextButton(onClick = { onSelectAll(false, filtered.map { it.url }) }) {
                                Text("Deselect All", color = GrabbitColors.Muted)
                            }
                            Spacer(Modifier.weight(1f))
                            Text("Numbered", style = MaterialTheme.typography.labelSmall, color = GrabbitColors.Muted)
                            Spacer(Modifier.width(6.dp))
                            Switch(checked = numbered, onCheckedChange = { numbered = it })
                        }

                        LazyColumn(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            items(filtered, key = { it.url }) { entry ->
                                val checked = entry.url in state.selectedUrls
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clickable { onToggleEntry(entry.url) }
                                        .padding(vertical = 4.dp)
                                ) {
                                    Checkbox(
                                        checked = checked,
                                        onCheckedChange = { onToggleEntry(entry.url) }
                                    )
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            text = "${entry.number}. ${entry.title}",
                                            style = MaterialTheme.typography.bodyMedium,
                                            color = GrabbitColors.Text,
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                        if (entry.alreadyDownloaded) {
                                            Text(
                                                "Already in downloads",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = GrabbitColors.Success
                                            )
                                        }
                                    }
                                }
                            }
                        }

                        Spacer(Modifier.height(10.dp))

                        val selectedCount = state.selectedUrls.size
                        Button(
                            onClick = { showDownloadConfirmation = true },
                            enabled = selectedCount > 0,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = GrabbitColors.Accent,
                                contentColor = GrabbitColors.AccentText
                            ),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Text("Download Selected ($selectedCount)")
                        }

                        if (showDownloadConfirmation) {
                            val selectedEntries = res.entries.filter { it.url in state.selectedUrls }
                            val estimate = PlaylistEstimateCalculator.calculate(selectedEntries, quality)
                            AlertDialog(
                                onDismissRequest = { showDownloadConfirmation = false },
                                title = { Text("Confirm playlist download") },
                                text = {
                                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                        Text("${res.title} · ${res.entries.size} videos listed")
                                        Text("Selected: $selectedCount videos")
                                        Text("Estimated download: ~${formatBytes(estimate.bytes)} (approximate)")
                                        if (estimate.unknownCount > 0) {
                                            Text("${estimate.unknownCount} video(s) have no duration, so they aren't included in the estimate.")
                                        }
                                        state.availableSharedBytes?.let {
                                            Text("Free shared storage: ${formatBytes(it)}")
                                            Text("Available space can differ for this destination due to Android storage access limits.")
                                        }
                                    }
                                },
                                confirmButton = {
                                    Button(
                                        onClick = {
                                            showDownloadConfirmation = false
                                            onDownloadSelected(numbered, quality)
                                        },
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = GrabbitColors.Accent,
                                            contentColor = GrabbitColors.AccentText
                                        )
                                    ) { Text("Download $selectedCount") }
                                },
                                dismissButton = {
                                    TextButton(onClick = { showDownloadConfirmation = false }) { Text("Back") }
                                }
                            )
                        }
                    }
                    else -> {
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(
                                "Paste a playlist, channel, or profile URL and tap Fetch.",
                                color = GrabbitColors.Muted
                            )
                        }
                    }
                }
            }
        }
    }
}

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
        OutlinedButton(onClick = { expanded = true }) {
            Text("List up to: $limit", style = MaterialTheme.typography.labelMedium)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            options.forEach { opt ->
                DropdownMenuItem(
                    text = { Text("$opt videos") },
                    onClick = {
                        onSelect(opt)
                        expanded = false
                    }
                )
            }
        }
    }
}
