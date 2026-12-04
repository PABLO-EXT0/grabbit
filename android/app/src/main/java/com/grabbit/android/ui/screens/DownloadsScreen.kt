package com.grabbit.android.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DeleteSweep
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.PlaylistPlay
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.theme.GrabbitColors

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DownloadsScreen(
    jobs: List<DownloadJob>,
    ytDlpReady: Boolean,
    ytDlpInitError: String? = null,
    clipboardBannerUrl: String?,
    onDismissClipboard: () -> Unit,
    onAddUrl: (String) -> Unit,
    onOpenPlaylistUrl: (String) -> Unit,
    onPause: (Long) -> Unit,
    onResume: (Long) -> Unit,
    onPauseAll: () -> Unit,
    onResumeAll: () -> Unit,
    onCancel: (Long) -> Unit,
    onRemove: (Long) -> Unit,
    onClearCompleted: () -> Unit
) {
    var showAddDialog by remember { mutableStateOf(false) }

    Scaffold(
        containerColor = GrabbitColors.Bg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = GrabbitColors.Bg,
                    titleContentColor = GrabbitColors.Text
                ),
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Grabbit", fontWeight = FontWeight.Bold)
                        Spacer(Modifier.width(10.dp))
                        Surface(
                            color = when {
                                ytDlpReady -> GrabbitColors.Success.copy(alpha = 0.16f)
                                ytDlpInitError != null -> GrabbitColors.Danger.copy(alpha = 0.16f)
                                else -> GrabbitColors.Warning.copy(alpha = 0.16f)
                            },
                            shape = RoundedCornerShape(6.dp)
                        ) {
                            Text(
                                text = when {
                                    ytDlpReady -> "yt-dlp ready"
                                    ytDlpInitError != null -> "Engine error"
                                    else -> "Loading engine…"
                                },
                                color = when {
                                    ytDlpReady -> GrabbitColors.Success
                                    ytDlpInitError != null -> GrabbitColors.Danger
                                    else -> GrabbitColors.Warning
                                },
                                style = MaterialTheme.typography.labelSmall,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                            )
                        }
                    }
                },
                actions = {
                    if (jobs.any { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }) {
                        IconButton(onClick = onPauseAll) {
                            Icon(
                                Icons.Default.Pause,
                                contentDescription = "Pause All",
                                tint = GrabbitColors.Warning
                            )
                        }
                    }
                    if (jobs.any { it.status == JobStatus.PAUSED }) {
                        IconButton(onClick = onResumeAll) {
                            Icon(
                                Icons.Default.PlayArrow,
                                contentDescription = "Resume All",
                                tint = GrabbitColors.Accent
                            )
                        }
                    }
                    IconButton(onClick = { onOpenPlaylistUrl("") }) {
                        Icon(
                            Icons.Default.PlaylistPlay,
                            contentDescription = "Add Playlist",
                            tint = GrabbitColors.Text
                        )
                    }
                    if (jobs.any { it.status == JobStatus.DONE || it.status == JobStatus.CANCELLED }) {
                        IconButton(onClick = onClearCompleted) {
                            Icon(
                                Icons.Default.DeleteSweep,
                                contentDescription = "Clear Completed",
                                tint = GrabbitColors.Muted
                            )
                        }
                    }
                }
            )
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = { showAddDialog = true },
                containerColor = GrabbitColors.Accent,
                contentColor = GrabbitColors.AccentText
            ) {
                Icon(Icons.Default.Add, contentDescription = "Add URL")
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            if (clipboardBannerUrl != null) {
                ClipboardBanner(
                    url = clipboardBannerUrl,
                    onDownload = {
                        onAddUrl(clipboardBannerUrl)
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
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        modifier = Modifier.padding(32.dp)
                    ) {
                        Icon(
                            Icons.Default.Download,
                            contentDescription = null,
                            tint = GrabbitColors.Muted,
                            modifier = Modifier.size(48.dp)
                        )
                        Spacer(Modifier.height(12.dp))
                        Text(
                            "No downloads yet",
                            style = MaterialTheme.typography.titleMedium,
                            color = GrabbitColors.Text
                        )
                        Spacer(Modifier.height(6.dp))
                        Text(
                            "Tap + to paste a video or playlist link, share from any app, or use the built-in Browser to sniff streams.",
                            style = MaterialTheme.typography.bodySmall,
                            color = GrabbitColors.Muted
                        )
                    }
                }
            } else {
                LazyColumn(
                    contentPadding = PaddingValues(12.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    items(jobs, key = { it.id }) { job ->
                        JobCard(
                            job = job,
                            onPause = { onPause(job.id) },
                            onResume = { onResume(job.id) },
                            onCancel = { onCancel(job.id) },
                            onRemove = { onRemove(job.id) }
                        )
                    }
                }
            }
        }
    }

    if (showAddDialog) {
        AddUrlDialog(
            onDismiss = { showAddDialog = false },
            onDownloadSingle = { url ->
                showAddDialog = false
                onAddUrl(url)
            },
            onFetchPlaylist = { url ->
                showAddDialog = false
                onOpenPlaylistUrl(url)
            }
        )
    }
}

@Composable
private fun ClipboardBanner(
    url: String,
    onDownload: () -> Unit,
    onPlaylist: () -> Unit,
    onDismiss: () -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = GrabbitColors.Surface),
        border = BorderStroke(1.dp, GrabbitColors.Accent.copy(alpha = 0.5f)),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 6.dp)
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    Icons.Default.ContentPaste,
                    contentDescription = null,
                    tint = GrabbitColors.Accent,
                    modifier = Modifier.size(18.dp)
                )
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
                Button(
                    onClick = onDownload,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GrabbitColors.Accent,
                        contentColor = GrabbitColors.AccentText
                    ),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp)
                ) {
                    Text("Download Video", style = MaterialTheme.typography.labelMedium)
                }
                OutlinedButton(
                    onClick = onPlaylist,
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp)
                ) {
                    Text("List Playlist", style = MaterialTheme.typography.labelMedium)
                }
            }
        }
    }
}

@Composable
private fun JobCard(
    job: DownloadJob,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onCancel: () -> Unit,
    onRemove: () -> Unit
) {
    val statusColor = when (job.status) {
        JobStatus.DONE -> GrabbitColors.Success
        JobStatus.FAILED -> GrabbitColors.Danger
        JobStatus.PAUSED -> GrabbitColors.Warning
        JobStatus.RUNNING -> GrabbitColors.Accent
        JobStatus.QUEUED -> GrabbitColors.Muted
        JobStatus.CANCELLED -> GrabbitColors.Muted
    }

    Card(
        colors = CardDefaults.cardColors(containerColor = GrabbitColors.Surface),
        border = BorderStroke(1.dp, GrabbitColors.Border),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = job.title,
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.Medium,
                        color = GrabbitColors.Text,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis
                    )
                    Spacer(Modifier.height(2.dp))
                    val sizeText = if (job.totalBytes > 0) {
                        "${Categories.formatBytes(job.downloadedBytes)} / ${Categories.formatBytes(job.totalBytes)}"
                    } else if (job.downloadedBytes > 0) {
                        Categories.formatBytes(job.downloadedBytes)
                    } else {
                        job.kind.name
                    }
                    val speedText = if (job.status == JobStatus.RUNNING && job.speedBytesPerSec > 0) {
                        " · ${Categories.formatBytes(job.speedBytesPerSec)}/s"
                    } else ""
                    Text(
                        text = "${job.status.name} · $sizeText$speedText",
                        style = MaterialTheme.typography.labelSmall,
                        color = statusColor
                    )
                }

                when (job.status) {
                    JobStatus.RUNNING, JobStatus.QUEUED -> {
                        IconButton(onClick = onPause) {
                            Icon(Icons.Default.Pause, contentDescription = "Pause", tint = GrabbitColors.Text)
                        }
                        IconButton(onClick = onCancel) {
                            Icon(Icons.Default.Close, contentDescription = "Cancel", tint = GrabbitColors.Muted)
                        }
                    }
                    JobStatus.PAUSED, JobStatus.FAILED, JobStatus.CANCELLED -> {
                        IconButton(onClick = onResume) {
                            Icon(
                                if (job.status == JobStatus.FAILED) Icons.Default.Refresh else Icons.Default.PlayArrow,
                                contentDescription = "Resume",
                                tint = GrabbitColors.Accent
                            )
                        }
                        IconButton(onClick = onRemove) {
                            Icon(Icons.Default.Delete, contentDescription = "Remove", tint = GrabbitColors.Muted)
                        }
                    }
                    JobStatus.DONE -> {
                        IconButton(onClick = onRemove) {
                            Icon(Icons.Default.Delete, contentDescription = "Remove", tint = GrabbitColors.Muted)
                        }
                    }
                }
            }

            if (job.status == JobStatus.RUNNING || (job.status == JobStatus.PAUSED && job.progressPercent > 0f)) {
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(
                    progress = { (job.progressPercent / 100f).coerceIn(0f, 1f) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(5.dp),
                    color = statusColor,
                    trackColor = GrabbitColors.Bg
                )
            }

            if (job.status == JobStatus.DONE && !job.filePath.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "Saved: ${job.filePath}",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }

            if (job.status == JobStatus.FAILED && !job.error.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = job.error,
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Danger,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    }
}

@Composable
fun AddUrlDialog(
    initialUrl: String = "",
    onDismiss: () -> Unit,
    onDownloadSingle: (String) -> Unit,
    onFetchPlaylist: (String) -> Unit
) {
    var urlText by remember { mutableStateOf(initialUrl) }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = GrabbitColors.Surface,
        title = { Text("Add Link or Playlist", color = GrabbitColors.Text) },
        text = {
            Column {
                OutlinedTextField(
                    value = urlText,
                    onValueChange = { urlText = it },
                    label = { Text("Video, file, or playlist URL") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
            }
        },
        confirmButton = {
            Button(
                onClick = { if (urlText.isNotBlank()) onDownloadSingle(urlText.trim()) },
                enabled = urlText.isNotBlank(),
                colors = ButtonDefaults.buttonColors(
                    containerColor = GrabbitColors.Accent,
                    contentColor = GrabbitColors.AccentText
                )
            ) {
                Text("Download")
            }
        },
        dismissButton = {
            Row {
                TextButton(
                    onClick = { if (urlText.isNotBlank()) onFetchPlaylist(urlText.trim()) },
                    enabled = urlText.isNotBlank()
                ) {
                    Text("List Playlist", color = GrabbitColors.Accent)
                }
                TextButton(onClick = onDismiss) {
                    Text("Cancel", color = GrabbitColors.Muted)
                }
            }
        }
    )
}
