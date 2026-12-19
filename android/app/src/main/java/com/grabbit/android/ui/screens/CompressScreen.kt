package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.ui.theme.GrabbitColors

/** Compress finished videos later: pick videos and a preset; they run one at a time in the background. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CompressScreen(
    jobs: List<DownloadJob>,
    compressed: Set<String>,
    status: Map<Long, String>,
    defaultPreset: CompressMode,
    onCompress: (List<DownloadJob>, CompressMode) -> Unit,
    onBack: () -> Unit
) {
    BackHandler(onBack = onBack)
    val candidates = remember(jobs, compressed) {
        DownloadRules.compressCandidates(jobs, compressed) { java.io.File(it).isFile }
    }
    var picked by remember { mutableStateOf(emptySet<Long>()) }
    var preset by remember { mutableStateOf(defaultPreset.takeIf { it != CompressMode.OFF } ?: CompressMode.BALANCED) }
    val busy = status.values.any { it == "Waiting…" || it == "Compressing…" }

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.Transparent, titleContentColor = GrabbitColors.Text),
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
                title = { Text("Compress") },
                actions = {
                    TextButton(onClick = { picked = if (picked.size == candidates.size) emptySet() else candidates.map { it.id }.toSet() }) {
                        Text(if (picked.size == candidates.size && candidates.isNotEmpty()) "Select none" else "Select all")
                    }
                }
            )
        }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(horizontal = 12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                CompressMode.entries.filter { it != CompressMode.OFF }.forEach { mode ->
                    FilterChip(selected = preset == mode, onClick = { preset = mode }, label = { Text(mode.label) })
                }
            }
            Text(
                "Re-encodes to H.265 in the background, one video at a time. A file is replaced only if the result is smaller.",
                style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted,
                modifier = Modifier.padding(vertical = 8.dp)
            )
            Button(
                enabled = picked.isNotEmpty(),
                onClick = { onCompress(candidates.filter { it.id in picked }, preset); picked = emptySet() },
                modifier = Modifier.fillMaxWidth()
            ) { Text(if (picked.isEmpty()) "Compress selected" else "Compress ${picked.size} selected") }
            if (candidates.isEmpty()) {
                Text(
                    if (busy) "Working…" else "No finished videos waiting to be compressed.",
                    modifier = Modifier.padding(top = 24.dp), color = GrabbitColors.Muted
                )
            }
            LazyColumn(Modifier.fillMaxSize()) {
                items(candidates, key = { it.id }) { job ->
                    val state = status[job.id]
                    val working = state == "Waiting…" || state == "Compressing…"
                    Row(
                        Modifier.fillMaxWidth().clickable(enabled = !working) {
                            picked = if (job.id in picked) picked - job.id else picked + job.id
                        }.padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(checked = job.id in picked, enabled = !working, onCheckedChange = {
                            picked = if (job.id in picked) picked - job.id else picked + job.id
                        })
                        Column(Modifier.weight(1f)) {
                            Text(job.title, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            val size = job.filePath?.let { java.io.File(it).length() } ?: 0L
                            Text(
                                listOfNotNull(state, "%.1f MB".format(size / 1_048_576.0)).joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted
                            )
                        }
                    }
                }
            }
        }
    }
}
