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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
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
    onDownloadSelected: (numbered: Boolean, maxHeight: Int?) -> Unit,
    onDismiss: () -> Unit
) {
    var urlInput by remember { mutableStateOf(initialUrl) }
    var limit by remember { mutableIntStateOf(defaultLimit) }
    var filterQuery by remember { mutableStateOf("") }
    var numbered by remember { mutableStateOf(true) }
    var selectedMaxHeight by remember { mutableStateOf(defaultMaxHeight) }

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
                    QualitySelector(maxHeight = selectedMaxHeight, onSelect = { selectedMaxHeight = it })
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
                            onClick = { onDownloadSelected(numbered, selectedMaxHeight) },
                            enabled = selectedCount > 0,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = GrabbitColors.Accent,
                                contentColor = GrabbitColors.AccentText
                            ),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Text("Download Selected ($selectedCount)")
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

@Composable
private fun LimitSelector(limit: Int, onSelect: (Int) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val options = listOf(200, 500, 1000, 5000)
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

@Composable
private fun QualitySelector(maxHeight: Int?, onSelect: (Int?) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val options = listOf(null to "Best", 2160 to "2160p", 1080 to "1080p", 720 to "720p", 480 to "480p", 360 to "360p")
    val label = options.firstOrNull { it.first == maxHeight }?.second ?: "Best"
    Box {
        OutlinedButton(onClick = { expanded = true }) {
            Text("Quality: $label", style = MaterialTheme.typography.labelMedium)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            options.forEach { (h, text) ->
                DropdownMenuItem(
                    text = { Text(text) },
                    onClick = {
                        onSelect(h)
                        expanded = false
                    }
                )
            }
        }
    }
}
