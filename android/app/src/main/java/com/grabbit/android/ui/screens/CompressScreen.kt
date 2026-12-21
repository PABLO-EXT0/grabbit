package com.grabbit.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.core.Files
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.ui.theme.GlowProgress
import com.grabbit.android.ui.theme.GrabbitColors

private val ObsidianCyan = Color(0xFF4FD1E8)

/** Compress finished videos later: pick videos and a preset; they run one at a time in the background. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CompressScreen(
    jobs: List<DownloadJob>,
    compressed: Set<String>,
    status: Map<Long, String>,
    defaultPreset: CompressMode,
    onCompress: (List<DownloadJob>, CompressMode) -> Unit,
    onQueuedPreset: (Long, CompressMode) -> Unit = { _, _ -> },
    onCancelCompress: (Long) -> Unit = {},
    onBack: () -> Unit
) {
    BackHandler(onBack = onBack)
    val context = LocalContext.current
    val candidates = remember(jobs, compressed, context) {
        DownloadRules.compressCandidates(jobs, compressed) { Files.exists(context, it) }
    }
    var picked by remember { mutableStateOf(emptySet<Long>()) }
    var preset by remember { mutableStateOf(defaultPreset.takeIf { it != CompressMode.OFF } ?: CompressMode.BALANCED) }
    val waitingCount = status.values.count { it == "Waiting…" }
    val compressingCount = status.values.count { it == "Compressing…" }
    val workingCount = waitingCount + compressingCount
    val busy = workingCount > 0
    val selectedSizeBytes = candidates.filter { it.id in picked }
        .sumOf { it.filePath?.let { p -> Files.sizeBytes(context, p) } ?: 0L }
    val autoCompressText = if (defaultPreset == CompressMode.OFF) {
        "Auto-compress on download: Off (compress here manually)"
    } else {
        "Auto-compress on download: ${defaultPreset.label}"
    }
    val queueSummaryText = if (busy) "Compressing $compressingCount · $waitingCount queued" else "Idle"

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Color.Transparent,
                    titleContentColor = GrabbitColors.Text,
                    navigationIconContentColor = GrabbitColors.Text
                ),
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
                title = {
                    Text("Compress", fontWeight = FontWeight.Bold)
                },
                actions = {
                    TextButton(
                        enabled = candidates.isNotEmpty(),
                        onClick = {
                            picked = if (picked.size == candidates.size) emptySet()
                            else candidates.map { it.id }.toSet()
                        }
                    ) {
                        Text(
                            if (picked.size == candidates.size && candidates.isNotEmpty()) "Select none" else "Select all",
                            color = if (candidates.isNotEmpty()) GrabbitColors.Accent else GrabbitColors.Muted,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Card(
                shape = RoundedCornerShape(12.dp),
                colors = CardDefaults.cardColors(containerColor = GrabbitColors.Glass),
                border = BorderStroke(1.dp, GrabbitColors.Edge),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        autoCompressText,
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Text,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f).padding(end = 10.dp)
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(7.dp)
                                .clip(CircleShape)
                                .background(
                                    when {
                                        compressingCount > 0 -> GrabbitColors.Accent
                                        waitingCount > 0 -> GrabbitColors.Warning
                                        else -> GrabbitColors.Muted
                                    }
                                )
                        )
                        Text(
                            queueSummaryText,
                            style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                            color = when {
                                compressingCount > 0 -> GrabbitColors.Accent
                                waitingCount > 0 -> GrabbitColors.Warning
                                else -> GrabbitColors.Muted
                            },
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false
                        )
                    }
                }
            }

            Card(
                shape = RoundedCornerShape(12.dp),
                colors = CardDefaults.cardColors(containerColor = GrabbitColors.Surface),
                border = BorderStroke(1.dp, GrabbitColors.Edge),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(modifier = Modifier.padding(14.dp)) {
                    Text(
                        "COMPRESSION PRESET",
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Bold,
                        color = GrabbitColors.AccentInk,
                        letterSpacing = 1.sp
                    )
                    Text(
                        "Used for the Compress tab. Auto-compress after download has its own preset in Settings.",
                        style = MaterialTheme.typography.labelSmall,
                        color = GrabbitColors.Muted
                    )
                    Spacer(Modifier.height(8.dp))
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        CompressMode.entries.filter { it != CompressMode.OFF }.forEach { mode ->
                            val selected = preset == mode
                            FilterChip(
                                selected = selected,
                                onClick = { preset = mode },
                                label = {
                                    Text(
                                        mode.label,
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
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Re-encodes to H.265 in the background, one video at a time. A file is replaced only if the result is smaller.",
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted
                    )
                    if (picked.isNotEmpty()) {
                        Spacer(Modifier.height(6.dp))
                        Text(
                            "${picked.size} selected · %.1f MB".format(selectedSizeBytes / 1_048_576.0),
                            style = MaterialTheme.typography.labelMedium.copy(fontFeatureSettings = "tnum"),
                            color = GrabbitColors.AccentInk,
                            fontWeight = FontWeight.Medium
                        )
                    }
                    Spacer(Modifier.height(10.dp))
                    Button(
                        enabled = picked.isNotEmpty(),
                        onClick = {
                            onCompress(candidates.filter { it.id in picked }, preset)
                            picked = emptySet()
                        },
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText,
                            disabledContainerColor = GrabbitColors.Elevated,
                            disabledContentColor = GrabbitColors.Muted
                        ),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(
                            if (picked.isEmpty()) "Compress selected" else "Compress ${picked.size} selected",
                            style = MaterialTheme.typography.labelLarge.copy(fontFeatureSettings = "tnum"),
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                    if (busy) {
                        Spacer(Modifier.height(12.dp))
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(7.dp)
                                    .clip(CircleShape)
                                    .background(ObsidianCyan)
                            )
                            Text(
                                if (compressingCount > 0) "Compressing $compressingCount · $waitingCount queued"
                                else "$waitingCount queued",
                                style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                                color = if (compressingCount > 0) GrabbitColors.Accent else GrabbitColors.Warning
                            )
                        }
                        Spacer(Modifier.height(6.dp))
                        val progressRatio = if (candidates.isNotEmpty()) {
                            (compressed.size.toFloat() / (compressed.size + workingCount).coerceAtLeast(1)).coerceIn(0.18f, 1f)
                        } else {
                            0.5f
                        }
                        GlowProgress(
                            progress = progressRatio,
                            fill = GrabbitColors.Accent,
                            track = GrabbitColors.Elevated,
                            active = true,
                            barHeight = 6.dp,
                            modifier = Modifier.fillMaxWidth()
                        )
                    }
                }
            }

            if (candidates.isEmpty()) {
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = GrabbitColors.Surface),
                    border = BorderStroke(1.dp, GrabbitColors.Edge),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        if (busy) "Working on queued videos…" else "No finished videos waiting to be compressed.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = GrabbitColors.Muted,
                        modifier = Modifier.padding(18.dp)
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(candidates, key = { it.id }) { job ->
                        val state = status[job.id]
                        val working = state == "Waiting…" || state == "Compressing…"
                        val isCompressing = state == "Compressing…"
                        val isSelected = job.id in picked
                        Card(
                            shape = RoundedCornerShape(12.dp),
                            colors = CardDefaults.cardColors(
                                containerColor = if (isSelected) GrabbitColors.AccentSoft.copy(alpha = 0.45f)
                                else GrabbitColors.Surface
                            ),
                            border = BorderStroke(
                                1.dp,
                                when {
                                    isCompressing -> ObsidianCyan.copy(alpha = 0.55f)
                                    isSelected -> GrabbitColors.Accent.copy(alpha = 0.65f)
                                    else -> GrabbitColors.Edge
                                }
                            ),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable(enabled = !working) {
                                    picked = if (isSelected) picked - job.id else picked + job.id
                                }
                        ) {
                            Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 10.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Checkbox(
                                        checked = isSelected,
                                        enabled = !working,
                                        onCheckedChange = {
                                            picked = if (isSelected) picked - job.id else picked + job.id
                                        },
                                        colors = CheckboxDefaults.colors(
                                            checkedColor = GrabbitColors.Accent,
                                            checkmarkColor = GrabbitColors.AccentText,
                                            uncheckedColor = GrabbitColors.Muted,
                                            disabledCheckedColor = GrabbitColors.Muted,
                                            disabledUncheckedColor = GrabbitColors.Border
                                        )
                                    )
                                    Column(modifier = Modifier.weight(1f).padding(end = 6.dp)) {
                                        Text(
                                            job.title,
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = FontWeight.Medium,
                                            color = GrabbitColors.Text,
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                        Spacer(Modifier.height(2.dp))
                                        val size = job.filePath?.let { Files.sizeBytes(context, it) } ?: 0L
                                        val sizeText = "%.1f MB".format(size / 1_048_576.0)
                                        val stateColor = when {
                                            state == "Compressing…" -> GrabbitColors.Accent
                                            state == "Waiting…" || state?.startsWith("Not smaller") == true -> GrabbitColors.Warning
                                            state?.startsWith("Compressed") == true -> GrabbitColors.Success
                                            state?.startsWith("Failed") == true -> GrabbitColors.Danger
                                            else -> GrabbitColors.Muted
                                        }
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                                        ) {
                                            if (state != null) {
                                                Box(
                                                    modifier = Modifier
                                                        .clip(RoundedCornerShape(6.dp))
                                                        .background(stateColor.copy(alpha = 0.16f))
                                                        .padding(horizontal = 6.dp, vertical = 2.dp)
                                                ) {
                                                    Text(
                                                        state,
                                                        style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                                                        color = stateColor,
                                                        fontWeight = FontWeight.SemiBold,
                                                        maxLines = 1,
                                                        overflow = TextOverflow.Ellipsis
                                                    )
                                                }
                                            }
                                            Text(
                                                sizeText,
                                                style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                                                color = GrabbitColors.Muted
                                            )
                                        }
                                    }
                                    if (isCompressing) {
                                        TextButton(onClick = { onCancelCompress(job.id) }) {
                                            Text(
                                                "Cancel",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = GrabbitColors.Muted
                                            )
                                        }
                                    }
                                }
                                if (state == "Waiting…") {
                                    // A waiting video keeps its own preset; the choice is saved to this job.
                                    val own = job.compressPreset?.let { n -> CompressMode.entries.firstOrNull { it.name == n } } ?: preset
                                    Spacer(Modifier.height(6.dp))
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Row(
                                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                                            verticalAlignment = Alignment.CenterVertically
                                        ) {
                                            CompressMode.entries.filter { it != CompressMode.OFF }.forEach { mode ->
                                                val selected = own == mode
                                                FilterChip(
                                                    selected = selected,
                                                    onClick = { onQueuedPreset(job.id, mode) },
                                                    label = {
                                                        Text(
                                                            mode.label,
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
                                        TextButton(onClick = { onCancelCompress(job.id) }) {
                                            Text(
                                                "Cancel",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = GrabbitColors.Danger,
                                                fontWeight = FontWeight.SemiBold
                                            )
                                        }
                                    }
                                }
                                if (working) {
                                    Spacer(Modifier.height(8.dp))
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .height(4.dp)
                                            .clip(RoundedCornerShape(2.dp))
                                            .background(GrabbitColors.Elevated)
                                    ) {
                                        Box(
                                            modifier = Modifier
                                                .fillMaxWidth(if (isCompressing) 0.65f else 0.25f)
                                                .height(4.dp)
                                                .clip(RoundedCornerShape(2.dp))
                                                .background(
                                                    Brush.horizontalGradient(
                                                        listOf(GrabbitColors.Accent, ObsidianCyan)
                                                    )
                                                )
                                        )
                                    }
                                }
                            }
                        }
                    }
                    item { Spacer(Modifier.height(12.dp)) }
                }
            }
        }
    }
}
