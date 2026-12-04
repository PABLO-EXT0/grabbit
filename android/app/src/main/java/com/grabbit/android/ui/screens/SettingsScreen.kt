package com.grabbit.android.ui.screens

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.grabbit.android.BuildConfig
import com.grabbit.android.core.Quality
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.ui.UpdateState
import com.grabbit.android.ui.theme.GrabbitColors
import kotlin.math.roundToInt

@OptIn(ExperimentalMaterial3Api::class)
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
    onPlaylistLimitChange: (Int) -> Unit,
    update: UpdateState,
    onCheckUpdate: () -> Unit,
    onInstallUpdate: () -> Unit,
    onCheckUpdatesChange: (Boolean) -> Unit
) {
    Scaffold(
        containerColor = GrabbitColors.Bg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = GrabbitColors.Bg,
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
            SettingCard(title = "Connections per HTTP file: ${settings.segments}") {
                Slider(
                    value = settings.segments.toFloat(),
                    onValueChange = { onSegmentsChange(it.roundToInt()) },
                    valueRange = 1f..16f,
                    steps = 14
                )
            }

            SettingCard(title = "Max concurrent downloads: ${settings.maxConcurrent}") {
                Slider(
                    value = settings.maxConcurrent.toFloat(),
                    onValueChange = { onMaxConcurrentChange(it.roundToInt()) },
                    valueRange = 1f..5f,
                    steps = 3
                )
            }

            SettingCard(title = "Default Quality") {
                QualitySelector(
                    quality = settings.maxHeight ?: Quality.BEST,
                    onSelect = { onMaxHeightChange(it.takeIf { chosen -> chosen != Quality.BEST }) }
                )
            }

            SettingCard(title = "Network") {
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
                    Switch(checked = settings.wifiOnly, onCheckedChange = onWifiOnlyChange)
                }
            }

            SettingCard(title = "Playlist List Size") {
                var expanded by remember { mutableStateOf(false) }
                Box {
                    OutlinedButton(onClick = { expanded = true }) {
                        Text("List up to ${settings.playlistLimit} videos")
                    }
                    DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                        PLAYLIST_LIMITS.forEach { limit ->
                            DropdownMenuItem(
                                text = { Text("$limit") },
                                onClick = {
                                    onPlaylistLimitChange(limit)
                                    expanded = false
                                }
                            )
                        }
                    }
                }
            }

            SettingCard(title = "Organization & Link Capture") {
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
                    Switch(checked = settings.categorizeByType, onCheckedChange = onCategorizeChange)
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
                    Switch(checked = settings.clipboardAutoDetect, onCheckedChange = onClipboardDetectChange)
                }
            }

            SettingCard(title = "Background & Battery") {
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
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GrabbitColors.Accent,
                            contentColor = GrabbitColors.AccentText
                        )
                    ) {
                        Text("Allow Background Downloads")
                    }
                }
            }

            SettingCard(title = "Grabbit ${BuildConfig.VERSION_NAME}") {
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
                    Switch(checked = settings.checkUpdates, onCheckedChange = onCheckUpdatesChange)
                }
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = if (update.release == null) onCheckUpdate else onInstallUpdate,
                    enabled = !update.busy,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GrabbitColors.Accent,
                        contentColor = GrabbitColors.AccentText
                    )
                ) {
                    Text(update.release?.let { "Install ${it.version}" } ?: "Check for updates")
                }
                update.status?.let {
                    Spacer(Modifier.height(6.dp))
                    Text(it, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted)
                }
            }

            SettingCard(title = "yt-dlp Engine") {
                Button(
                    onClick = onUpdateYtDlp,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GrabbitColors.Accent,
                        contentColor = GrabbitColors.AccentText
                    )
                ) {
                    Text("Update yt-dlp")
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
        }
    }
}

@Composable
private fun SettingCard(title: String, content: @Composable () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = GrabbitColors.Surface),
        border = BorderStroke(1.dp, GrabbitColors.Border),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Text(
                title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
                color = GrabbitColors.Text
            )
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}
