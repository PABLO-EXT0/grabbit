package com.grabbit.android.ui.screens

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.grabbit.android.BuildConfig
import com.grabbit.android.core.Quality
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.data.prefs.ThemeMode
import com.grabbit.android.ui.UpdateState
import com.grabbit.android.ui.common.BigPage
import com.grabbit.android.ui.common.FieldRow
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.common.SquareSwitch
import com.grabbit.android.ui.common.Stepper
import com.grabbit.android.ui.common.Stones
import com.grabbit.android.ui.theme.GrabbitColors

private val SPEED_PRESETS = listOf(
    "full" to "Full",
    "half" to "Half",
    "quiet" to "Quiet"
)

private val LOOKS = listOf(ThemeMode.AUTO to "System", ThemeMode.LIGHT to "Light", ThemeMode.DARK to "Dark")
private const val LOOK_WORDS = "look theme day night dark light mode system colours colors appearance"

private val SITE_LIMITS = listOf(0 to "Auto", 1 to "1", 2 to "2", 3 to "3", 4 to "4")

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
    val pickCookies = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) onImportCookies(uri)
    }

    var query by rememberSaveable { mutableStateOf("") }
    fun shows(words: String) = settingMatches(query, words)

    BigPage {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(start = 16.dp, end = 16.dp, bottom = 32.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Column(Modifier.widthIn(max = 900.dp).fillMaxWidth()) {
                PageTitle("Settings", "Changes are saved as you make them", Modifier.padding(top = 12.dp, bottom = 8.dp))
                LineField(
                    query, { query = it }, "Search settings", Modifier.fillMaxWidth(),
                    icon = Icons.Default.Search, clearable = true
                )

                if (shows(LOOK_WORDS)) {
                    GroupHeading("Look")
                    FieldRow("Day or night", "System follows your phone") {
                        Segmented(LOOKS, settings.themeMode, onThemeModeChange)
                    }
                }
                if (listOf(
                    "speed limit bandwidth quiet half full",
                    "connections segments per file",
                    "downloads at once concurrent parallel",
                    "site host per concurrent at once",
                    "quality resolution audio video",
                    "playlist channel list size videos",
                    "wi-fi wifi only metered network mobile data",
                    "sort folders categorize subfolders organization",
                    "clipboard copied link detect"
                ).any(::shows)) GroupHeading("Downloads")
                if (shows("speed limit bandwidth quiet half full")) {
                    FieldRow("Speed") {
                        Segmented(SPEED_PRESETS, speedPreset.lowercase(), onSpeedPresetChange)
                    }
                }
                if (shows("connections segments per file")) {
                    FieldRow("Connections per file", inline = true) {
                        Stepper(settings.segments, 1..16, onSegmentsChange, "connections")
                    }
                }
                if (shows("downloads at once concurrent parallel")) {
                    FieldRow("Downloads at once", "The rest wait in line") {
                        Stones(settings.maxConcurrent, 5, onMaxConcurrentChange, "downloads at once")
                    }
                }
                if (shows("site host per concurrent at once")) {
                    FieldRow("At once from one site", "A limit set for a single site wins") {
                        Segmented(SITE_LIMITS, defaultSiteConcurrent, onDefaultSiteConcurrentChange)
                    }
                }
                if (shows("quality resolution audio video")) {
                    FieldRow("Quality") {
                        Segmented(
                            Quality.options,
                            settings.maxHeight ?: Quality.BEST,
                            { onMaxHeightChange(it.takeIf { chosen -> chosen != Quality.BEST }) },
                            columns = 4
                        )
                    }
                }
                if (shows("playlist channel list size videos")) {
                    FieldRow("Playlists list up to", "Videos") {
                        Segmented(PLAYLIST_LIMITS.map { it to "$it" }, settings.playlistLimit, onPlaylistLimitChange)
                    }
                }
                if (shows("wi-fi wifi only metered network mobile data")) {
                    FieldRow("Wi-Fi only", "Downloads wait while the connection is metered", inline = true) {
                        SquareSwitch(settings.wifiOnly, onWifiOnlyChange, "Wi-Fi only")
                    }
                }
                if (shows("sort folders categorize subfolders organization")) {
                    FieldRow("Sort into folders", "Video, Audio, Archives, Documents, Other", inline = true) {
                        SquareSwitch(settings.categorizeByType, onCategorizeChange, "Sort into folders")
                    }
                }
                if (shows("clipboard copied link detect")) {
                    FieldRow("Watch the clipboard", "Offers to download a copied link when you open Grabbit", inline = true) {
                        SquareSwitch(settings.clipboardAutoDetect, onClipboardDetectChange, "Watch the clipboard")
                    }
                }

                if (shows("compress auto re-encode smaller after download") || shows("compress page tab preset")) GroupHeading("Compress")
                if (shows("compress auto re-encode smaller after download")) {
                    FieldRow("After each download", "Re-encodes to make it smaller. Uses battery.") {
                        Segmented(CompressMode.entries.map { it to it.label }, settings.compress, onCompressChange)
                    }
                }
                if (shows("compress page tab preset")) {
                    FieldRow("On the Compress page", "Same follows the choice above") {
                        Segmented(
                            listOf<Pair<CompressMode?, String>>(null to "Same") +
                                CompressMode.entries.filter { it != CompressMode.OFF }.map { it to it.label },
                            settings.compressTab,
                            onCompressTabChange
                        )
                    }
                }

                if (shows("cookies.txt sign-in login netscape import")) GroupHeading("Sign-in")
                if (shows("cookies.txt sign-in login netscape import")) {
                    FieldRow(
                        "cookies.txt",
                        "For sites that need a sign-in, in Netscape format. Each cookie goes only to its own site, " +
                            "and signing in on the Browser tab works too."
                    ) {
                        if (cookieStatus.isNotBlank()) {
                            Text(cookieStatus, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(bottom = 8.dp))
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FlatButton("Choose file", onClick = { pickCookies.launch(arrayOf("*/*")) })
                            FlatButton("Clear", onClick = onClearCookies)
                        }
                    }
                }

                if (shows("background battery screen off") || shows("check updates startup release github") || shows("grabbit version update install about") || shows("yt-dlp video site engine update support")) GroupHeading("This app")
                if (shows("background battery screen off")) {
                    BackgroundField()
                }
                if (BuildConfig.UPDATES_ENABLED && shows("check updates startup release github")) {
                    FieldRow("Check for updates at startup", "Asks GitHub for the latest release", inline = true) {
                        SquareSwitch(settings.checkUpdates, onCheckUpdatesChange, "Check for updates at startup")
                    }
                }
                if (shows("grabbit version update install about")) {
                    FieldRow("Grabbit ${BuildConfig.VERSION_NAME}") {
                        if (!BuildConfig.UPDATES_ENABLED) {
                            StatusText("Test copy: updates are off.")
                        } else FlatButton(
                            update.release?.let { "Install ${it.version}" } ?: "Check for updates",
                            onClick = if (update.release == null) onCheckUpdate else onInstallUpdate,
                            enabled = !update.busy,
                            main = update.release != null
                        )
                        update.status?.let { StatusText(it) }
                    }
                }
                if (listOf(
                    LOOK_WORDS,
                    "speed limit bandwidth quiet half full",
                    "connections segments per file",
                    "downloads at once concurrent parallel",
                    "site host per concurrent at once",
                    "quality resolution audio video",
                    "playlist channel list size videos",
                    "wi-fi wifi only metered network mobile data",
                    "sort folders categorize subfolders organization",
                    "clipboard copied link detect",
                    "compress auto re-encode smaller after download",
                    "compress page tab preset",
                    "cookies.txt sign-in login netscape import",
                    "background battery screen off",
                    "check updates startup release github",
                    "grabbit version update install about",
                    "yt-dlp video site engine update support"
                ).none(::shows)) {
                    Text(
                        "No settings match \"${query.trim()}\".",
                        style = MaterialTheme.typography.bodyLarge,
                        color = GrabbitColors.Muted,
                        modifier = Modifier.padding(top = 24.dp)
                    )
                }
                if (shows("yt-dlp video site engine update support")) {
                    FieldRow("Video site support", "yt-dlp, the part that reads video pages") {
                        FlatButton("Update yt-dlp", onClick = onUpdateYtDlp)
                        if (!ytDlpUpdateStatus.isNullOrBlank()) StatusText(ytDlpUpdateStatus)
                    }
                }
            }
        }
    }
}

@Composable
private fun GroupHeading(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.headlineSmall,
        modifier = Modifier.fillMaxWidth().padding(top = 32.dp, bottom = 4.dp).semantics { heading() }
    )
}

@Composable
private fun StatusText(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.bodySmall,
        color = GrabbitColors.Muted,
        modifier = Modifier.padding(top = 6.dp)
    )
}

@Composable
private fun BackgroundField() {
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

    FieldRow(
        "Downloads in the background",
        if (ignoringBattery) "Allowed, Android will not slow them down"
        else "Android may stop large downloads when the screen is off"
    ) {
        if (!ignoringBattery) {
            @SuppressLint("BatteryLife")
            FlatButton("Allow background downloads", onClick = {
                val reqIntent = Intent(
                    Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:${context.packageName}")
                )
                runCatching { context.startActivity(reqIntent) }.onFailure {
                    context.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                }
            })
        } else {
            Text("Unrestricted", style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Success)
        }
    }
}
