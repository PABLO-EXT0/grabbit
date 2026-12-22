package com.grabbit.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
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
import com.grabbit.android.ui.common.Choice
import com.grabbit.android.ui.common.FlatButton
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
        title = {
            Text("Add links", style = MaterialTheme.typography.headlineSmall, color = GrabbitColors.Text)
        },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it },
                    label = { Text("One link per line") },
                    minLines = 2,
                    maxLines = 5,
                    modifier = Modifier.fillMaxWidth()
                )
                if (text.isNotBlank() && links.isEmpty()) {
                    Text(
                        "No link found in this text.",
                        style = MaterialTheme.typography.labelSmall,
                        color = GrabbitColors.Warning
                    )
                }
                // Best and audio get a row of their own, the heights sit between.
                val (heights, ends) = Quality.options.partition { it.first > 0 }
                (heights.chunked(3) + listOf(ends)).forEach { row ->
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        row.forEach { (value, label) ->
                            Choice(label, quality == value, Modifier.weight(1f)) { quality = value }
                        }
                        repeat((if (row.first().first > 0) 3 else row.size) - row.size) {
                            Spacer(Modifier.weight(1f))
                        }
                    }
                }
            }
        },
        confirmButton = {
            FlatButton(
                if (links.size > 1) "Download ${links.size}" else "Download",
                { onDownload(links, quality) },
                main = true,
                enabled = links.isNotEmpty()
            )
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
