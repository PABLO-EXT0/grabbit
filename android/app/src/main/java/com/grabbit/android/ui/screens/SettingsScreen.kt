package com.grabbit.android.ui.screens

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.grabbit.android.BuildConfig
import com.grabbit.android.core.Quality
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.data.prefs.ThemeMode
import com.grabbit.android.ui.UpdateState
import com.grabbit.android.ui.theme.GrabbitColors
import kotlin.math.roundToInt

private val SPEED_PRESETS = listOf(
    "full" to "Full",
    "half" to "Half",
    "quiet" to "Quiet"
)

@OptIn(ExperimentalMaterial3Api::class)
@Suppress("UNUSED_PARAMETER")
@Composable
fun SettingsScreen(
    settings: GrabbitSettings,
    ytDlpUpdateStatus: String?,
    onSegmentsChange: (Int) -> Unit,
    onMaxConcurrentChange: (Int) -> Unit,
    onMaxHeightChange: (Int?) -> Unit,
    onCategorizeChange: (Boolean) -> Unit,
    onClipboardDetectChange: (Boolean) -> Unit,
    onUpdateYtDlp: () -> Unit,
    onWifiOnlyChange: (Boolean) -> Unit,
    onCompressChange: (com.grabbit.android.data.prefs.CompressMode) -> Unit,
    onCompressTabChange: (com.grabbit.android.data.prefs.CompressMode?) -> Unit,
    onPlaylistLimitChange: (Int) -> Unit,
    update: UpdateState,
    onCheckUpdate: () -> Unit,
    onInstallUpdate: () -> Unit,
    onCheckUpdatesChange: (Boolean) -> Unit,
    onThemeModeChange: (ThemeMode) -> Unit = {},
    cookieStatus: String = "",
    onImportCookies: (Uri) -> Unit = {},
    onClearCookies: () -> Unit = {},
    speedPreset: String = "full",
    onSpeedPresetChange: (String) -> Unit = {},
    defaultSiteConcurrent: Int = 0,
    onDefaultSiteConcurrentChange: (Int) -> Unit = {}
) {
    var query by remember { mutableStateOf("") }
    val q = query.trim()
    fun show(vararg keywords: String) = q.isEmpty() || keywords.any { it.contains(q, ignoreCase = true) }

    val sliderColors = SliderDefaults.colors(
        thumbColor = GrabbitColors.Accent,
        activeTrackColor = GrabbitColors.Accent,
        inactiveTrackColor = GrabbitColors.Elevated,
        activeTickColor = GrabbitColors.AccentText,
        inactiveTickColor = GrabbitColors.Muted
    )

    val switchColors = SwitchDefaults.colors(
        checkedThumbColor = GrabbitColors.AccentText,
        checkedTrackColor = GrabbitColors.Accent,
        uncheckedThumbColor = GrabbitColors.Muted,
        uncheckedTrackColor = GrabbitColors.Elevated,
        uncheckedBorderColor = GrabbitColors.Edge
    )

    val outlinedButtonBorder = BorderStroke(1.dp, GrabbitColors.Edge)
    val outlinedButtonColors = ButtonDefaults.outlinedButtonColors(contentColor = GrabbitColors.Text)

    Scaffold(
        containerColor = Color.Transparent,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Color.Transparent,
                    titleContentColor = GrabbitColors.Text
                ),
                title = { Text("Settings", fontWeight = FontWeight.Bold) }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                singleLine = true,
                shape = RoundedCornerShape(12.dp),
                placeholder = { Text("Search settings", color = GrabbitColors.Muted) },
                leadingIcon = { Icon(Icons.Default.Search, contentDescription = null, tint = GrabbitColors.Muted) },
                trailingIcon = {
                    if (query.isNotEmpty()) {
                        IconButton(onClick = { query = "" }) {
                            Icon(Icons.Default.Close, contentDescription = "Clear search", tint = GrabbitColors.Muted)
                        }
                    }
                },
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = GrabbitColors.Glass,
                    unfocusedContainerColor = GrabbitColors.Glass,
                    focusedBorderColor = GrabbitColors.Accent,
                    unfocusedBorderColor = GrabbitColors.Edge,
                    focusedTextColor = GrabbitColors.Text,
                    unfocusedTextColor = GrabbitColors.Text,
                    cursorColor = GrabbitColors.Accent
                ),
                modifier = Modifier.fillMaxWidth()
            )

            val appearanceShown = show("appearance", "theme", "dark", "obsidian", "gold", "color")
            val downloadsShown = show(
                "connections", "segments", "http", "concurrent", "parallel",
                "speed", "limit", "bandwidth", "throttle", "full", "half", "quiet", "preset",
                "quality", "resolution", "playlist", "wifi", "wi-fi", "network", "metered",
                "compress", "encode", "shrink", "video",
                "categorize", "subfolders", "clipboard", "link", "organization", "downloads", "list", "size", "audio"
            )
            val systemShown = show(
                "background", "battery", "updates", "release", "version",
                "yt-dlp", "engine", "update", "grabbit", "cookies", "sign-in", "sign in", "login", "account"
            )

            if (appearanceShown) GroupHeader("Appearance")
            SettingCard(title = "Theme · Smoked Obsidian Gold (Dark)", visible = appearanceShown) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Box(
                        modifier = Modifier
                            .size(10.dp)
                            .clip(CircleShape)
                            .background(GrabbitColors.Accent)
                    )
                    Text(
                        "Locked to dark smoked-glass palette for consistent contrast.",
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted,
                        modifier = Modifier.weight(1f)
                    )
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .background(GrabbitColors.AccentSoft)
                            .border(1.dp, GrabbitColors.Accent.copy(alpha = 0.45f), RoundedCornerShape(6.dp))
                            .padding(horizontal = 8.dp, vertical = 3.dp)
                    ) {
                        Text(
                            "DARK",
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.Bold,
                            color = GrabbitColors.AccentInk,
                            letterSpacing = 0.8.sp
                        )
                    }
                }
            }

            if (downloadsShown) GroupHeader("Downloads")
            SettingCard(
                title = "Speed Limit",
                visible = show("speed", "limit", "bandwidth", "throttle", "full", "half", "quiet", "preset")
            ) {
                Text(
                    "Choose how aggressively downloads use available bandwidth.",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SPEED_PRESETS.forEach { (key, label) ->
                        val selected = speedPreset.equals(key, ignoreCase = true)
                        FilterChip(
                            selected = selected,
                            onClick = { onSpeedPresetChange(key) },
                            label = {
                                Text(
                                    label,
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
            }

            SettingCard(
                title = "Connections per HTTP file: ${settings.segments}",
                visible = show("connections", "segments", "http")
            ) {
                Slider(
                    value = settings.segments.toFloat(),
                    onValueChange = { onSegmentsChange(it.roundToInt()) },
                    valueRange = 1f..16f,
                    steps = 14,
                    colors = sliderColors
                )
            }

            SettingCard(
                title = "Max concurrent downloads: ${settings.maxConcurrent}",
                visible = show("concurrent", "parallel", "downloads", "site", "host")
            ) {
                Slider(
                    value = settings.maxConcurrent.toFloat(),
                    onValueChange = { onMaxConcurrentChange(it.roundToInt()) },
                    valueRange = 1f..5f,
                    steps = 3,
                    colors = sliderColors
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    "Max concurrent per site",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.Medium,
                    color = GrabbitColors.Text
                )
                Text(
                    "Limit simultaneous downloads from the same host. Override per host in Priority or Activity.",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(0 to "Auto", 1 to "1", 2 to "2", 3 to "3", 4 to "4").forEach { (value, label) ->
                        val selected = defaultSiteConcurrent == value
                        FilterChip(
                            selected = selected,
                            onClick = { onDefaultSiteConcurrentChange(value) },
                            label = {
                                Text(
                                    label,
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
            }

            SettingCard(title = "Default Quality", visible = show("quality", "resolution", "audio")) {
                QualitySelector(
                    quality = settings.maxHeight ?: Quality.BEST,
                    onSelect = { onMaxHeightChange(it.takeIf { chosen -> chosen != Quality.BEST }) }
                )
            }

            SettingCard(
                title = "Auto-compress preset",
                visible = show("compress", "encode", "size", "shrink", "video")
            ) {
                var expanded by remember { mutableStateOf(false) }
                Text(
                    "Used for auto-compress after download only. Off = compress later only (Downloads menu → Compress videos). Otherwise re-encodes right after each download. Uses battery.",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted
                )
                Spacer(Modifier.height(8.dp))
                Box {
                    OutlinedButton(
                        onClick = { expanded = true },
                        border = outlinedButtonBorder,
                        colors = outlinedButtonColors,
                        shape = RoundedCornerShape(10.dp)
                    ) { Text(settings.compress.label) }
                    DropdownMenu(
                        expanded = expanded,
                        onDismissRequest = { expanded = false },
                        containerColor = GrabbitColors.Elevated
                    ) {
                        com.grabbit.android.data.prefs.CompressMode.entries.forEach { mode ->
                            DropdownMenuItem(
                                text = { Text(mode.label, color = GrabbitColors.Text) },
                                onClick = {
                                    onCompressChange(mode)
                                    expanded = false
                                }
                            )
                        }
                    }
                }
            }

            SettingCard(
                title = "Compress tab preset",
                visible = show("compress", "encode", "size", "shrink", "video")
            ) {
                var tabExpanded by remember { mutableStateOf(false) }
                Text(
                    "Used for the Compress tab only. Same as auto-compress preset until you pick one.",
                    style = MaterialTheme.typography.labelSmall,
                    color = GrabbitColors.Muted
                )
                Spacer(Modifier.height(8.dp))
                Box {
                    OutlinedButton(
                        onClick = { tabExpanded = true },
                        border = outlinedButtonBorder,
                        colors = outlinedButtonColors,
                        shape = RoundedCornerShape(10.dp)
                    ) { Text(settings.compressTab?.label ?: "Same as auto-compress") }
                    DropdownMenu(
                        expanded = tabExpanded,
                        onDismissRequest = { tabExpanded = false },
                        containerColor = GrabbitColors.Elevated
                    ) {
                        DropdownMenuItem(
                            text = { Text("Same as auto-compress", color = GrabbitColors.Text) },
                            onClick = {
                                onCompressTabChange(null)
                                tabExpanded = false
                            }
                        )
                        com.grabbit.android.data.prefs.CompressMode.entries
                            .filter { it != com.grabbit.android.data.prefs.CompressMode.OFF }
                            .forEach { mode ->
                                DropdownMenuItem(
                                    text = { Text(mode.label, color = GrabbitColors.Text) },
                                    onClick = {
                                        onCompressTabChange(mode)
                                        tabExpanded = false
                                    }
                                )
                            }
                    }
                }
            }

            SettingCard(title = "Network", visible = show("network", "wifi", "wi-fi", "metered")) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Wi-Fi only", color = GrabbitColors.Text)
                        Text(
                            "Downloads wait while the connection is metered",
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted
                        )
                    }
                    Switch(
                        checked = settings.wifiOnly,
                        onCheckedChange = onWifiOnlyChange,
                        colors = switchColors
                    )
                }
            }

            SettingCard(title = "Playlist List Size", visible = show("playlist", "list", "size")) {
                var expanded by remember { mutableStateOf(false) }
                Box {
                    OutlinedButton(
                        onClick = { expanded = true },
                        border = outlinedButtonBorder,
                        colors = outlinedButtonColors,
                        shape = RoundedCornerShape(10.dp)
                    ) {
                        Text(
                            "List up to ${settings.playlistLimit} videos",
                            style = MaterialTheme.typography.labelLarge.copy(fontFeatureSettings = "tnum")
                        )
                    }
                    DropdownMenu(
                        expanded = expanded,
                        onDismissRequest = { expanded = false },
                        containerColor = GrabbitColors.Elevated
                    ) {
                        PLAYLIST_LIMITS.forEach { limit ->
                            DropdownMenuItem(
                                text = {
                                    Text(
                                        "$limit",
                                        color = GrabbitColors.Text,
                                        style = MaterialTheme.typography.bodyMedium.copy(fontFeatureSettings = "tnum")
                                    )
                                },
                                onClick = {
                                    onPlaylistLimitChange(limit)
                                    expanded = false
                                }
                            )
                        }
                    }
                }
            }

            SettingCard(
                title = "Organization & Link Capture",
                visible = show("categorize", "subfolders", "clipboard", "link", "organization")
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Categorize into subfolders", color = GrabbitColors.Text)
                        Text(
                            "Sort into Video, Audio, Archives, Documents, Other",
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted
                        )
                    }
                    Switch(
                        checked = settings.categorizeByType,
                        onCheckedChange = onCategorizeChange,
                        colors = switchColors
                    )
                }

                Spacer(Modifier.height(10.dp))

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Detect links in clipboard", color = GrabbitColors.Text)
                        Text(
                            "Offer to download copied URLs when opening Grabbit",
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted
                        )
                    }
                    Switch(
                        checked = settings.clipboardAutoDetect,
                        onCheckedChange = onClipboardDetectChange,
                        colors = switchColors
                    )
                }
            }

            if (systemShown) GroupHeader("System")
            SettingCard(
                title = "Sign-in cookies",
                visible = show("cookies", "sign-in", "sign in", "login", "account")
            ) {
                val pickCookies = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
                    if (uri != null) onImportCookies(uri)
                }
                Text(
                    "Import a cookies.txt (Netscape format) to download from sites that need a sign-in. " +
                        "Each cookie is sent only to its own site, and signing in on the Browser tab works too.",
                    style = MaterialTheme.typography.bodySmall,
                    color = GrabbitColors.Muted
                )
                Spacer(Modifier.height(6.dp))
                Text(cookieStatus, style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Text)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = { pickCookies.launch(arrayOf("*/*")) },
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        )
                    ) { Text("Import cookies.txt", fontWeight = FontWeight.SemiBold) }
                    OutlinedButton(
                        onClick = onClearCookies,
                        border = outlinedButtonBorder,
                        colors = outlinedButtonColors,
                        shape = RoundedCornerShape(10.dp)
                    ) { Text("Clear") }
                }
            }

            SettingCard(title = "Background & Battery", visible = show("background", "battery")) {
                val context = LocalContext.current
                val lifecycleOwner = LocalLifecycleOwner.current
                val powerManager = remember { context.getSystemService(PowerManager::class.java) }
                var ignoringBattery by remember {
                    mutableStateOf(powerManager?.isIgnoringBatteryOptimizations(context.packageName) == true)
                }

                DisposableEffect(lifecycleOwner) {
                    val observer = LifecycleEventObserver { _, event ->
                        if (event == Lifecycle.Event.ON_RESUME) {
                            ignoringBattery =
                                powerManager?.isIgnoringBatteryOptimizations(context.packageName) == true
                        }
                    }
                    lifecycleOwner.lifecycle.addObserver(observer)
                    onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
                }

                Text(
                    text = if (ignoringBattery) {
                        "Unrestricted: Android will not throttle downloads in the background."
                    } else {
                        "Battery optimization is active. Disable it so large downloads keep running when the screen is off."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = if (ignoringBattery) GrabbitColors.Success else GrabbitColors.Muted
                )

                if (!ignoringBattery) {
                    Spacer(Modifier.height(10.dp))
                    @SuppressLint("BatteryLife")
                    Button(
                        onClick = {
                            val reqIntent = Intent(
                                Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                                Uri.parse("package:${context.packageName}")
                            )
                            runCatching { context.startActivity(reqIntent) }.onFailure {
                                context.startActivity(
                                    Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                                )
                            }
                        },
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        )
                    ) {
                        Text("Allow Background Downloads", fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            SettingCard(
                title = "Grabbit ${BuildConfig.VERSION_NAME}",
                visible = show("updates", "release", "version", "grabbit")
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Check for updates at startup", color = GrabbitColors.Text)
                        Text(
                            "Asks GitHub for the latest release",
                            style = MaterialTheme.typography.labelSmall,
                            color = GrabbitColors.Muted
                        )
                    }
                    Switch(
                        checked = settings.checkUpdates,
                        onCheckedChange = onCheckUpdatesChange,
                        colors = switchColors
                    )
                }
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = if (update.release == null) onCheckUpdate else onInstallUpdate,
                    enabled = !update.busy,
                    shape = RoundedCornerShape(10.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GrabbitColors.Accent,
                        contentColor = GrabbitColors.AccentText,
                        disabledContainerColor = GrabbitColors.Elevated,
                        disabledContentColor = GrabbitColors.Muted
                    )
                ) {
                    Text(
                        update.release?.let { "Install ${it.version}" } ?: "Check for updates",
                        fontWeight = FontWeight.SemiBold
                    )
                }
                update.status?.let {
                    Spacer(Modifier.height(6.dp))
                    Text(it, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
                }
            }

            SettingCard(title = "yt-dlp Engine", visible = show("yt-dlp", "engine", "update")) {
                Button(
                    onClick = onUpdateYtDlp,
                    shape = RoundedCornerShape(10.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GrabbitColors.Accent,
                        contentColor = GrabbitColors.AccentText
                    )
                ) {
                    Text("Update yt-dlp", fontWeight = FontWeight.SemiBold)
                }
                if (!ytDlpUpdateStatus.isNullOrBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        ytDlpUpdateStatus,
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted
                    )
                }
            }

            if (!appearanceShown && !downloadsShown && !systemShown) {
                Text("No settings match \"$q\"", color = GrabbitColors.Muted)
            }
        }
    }
}

@Composable
private fun GroupHeader(text: String) {
    Text(
        text.uppercase(),
        style = MaterialTheme.typography.labelMedium,
        fontWeight = FontWeight.Bold,
        color = GrabbitColors.AccentInk,
        letterSpacing = 1.sp,
        modifier = Modifier.padding(top = 8.dp, start = 2.dp)
    )
}

@Composable
private fun SettingCard(title: String, visible: Boolean = true, content: @Composable () -> Unit) {
    if (!visible) return
    Card(
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.cardColors(containerColor = GrabbitColors.Glass),
        border = BorderStroke(1.dp, GrabbitColors.Edge),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Text(
                title,
                style = MaterialTheme.typography.titleSmall.copy(fontFeatureSettings = "tnum"),
                fontWeight = FontWeight.SemiBold,
                color = GrabbitColors.Text
            )
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}
