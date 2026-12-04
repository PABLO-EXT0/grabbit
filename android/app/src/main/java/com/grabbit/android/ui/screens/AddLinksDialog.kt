package com.grabbit.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Links
import com.grabbit.android.core.Quality
import com.grabbit.android.ui.theme.GrabbitColors

@Composable
fun AddLinksDialog(
    initialText: String = "",
    defaultQuality: Int?,
    onDismiss: () -> Unit,
    onDownload: (urls: List<String>, quality: Int) -> Unit,
    onFetchPlaylist: (String) -> Unit
) {
    var text by rememberSaveable(initialText) { mutableStateOf(initialText) }
    var quality by rememberSaveable { mutableIntStateOf(defaultQuality ?: Quality.BEST) }
    val links = remember(text) { Links.extract(text) }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = { Text("Add links", color = GrabbitColors.Text) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it },
                    label = { Text("One link per line") },
                    minLines = 3,
                    maxLines = 8,
                    modifier = Modifier.fillMaxWidth()
                )
                if (text.isNotBlank() && links.isEmpty()) {
                    Text(
                        "No link found in this text.",
                        style = MaterialTheme.typography.labelSmall,
                        color = GrabbitColors.Warning
                    )
                }
                QualitySelector(quality = quality, onSelect = { quality = it })
            }
        },
        confirmButton = {
            Button(onClick = { onDownload(links, quality) }, enabled = links.isNotEmpty()) {
                Text(if (links.size > 1) "Download ${links.size}" else "Download")
            }
        },
        dismissButton = {
            Row {
                TextButton(onClick = { onFetchPlaylist(links.single()) }, enabled = links.size == 1) {
                    Text("List playlist")
                }
                TextButton(onClick = onDismiss) { Text("Cancel", color = GrabbitColors.Muted) }
            }
        }
    )
}

@Composable
fun QualitySelector(quality: Int, onSelect: (Int) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { expanded = true }) {
            Text("Quality: ${Quality.label(quality)}", style = MaterialTheme.typography.labelMedium)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            Quality.options.forEach { (value, label) ->
                DropdownMenuItem(
                    text = { Text(label) },
                    onClick = {
                        onSelect(value)
                        expanded = false
                    }
                )
            }
        }
    }
}
