package com.grabbit.android

import android.Manifest
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.core.content.ContextCompat
import com.grabbit.android.ui.MainViewModel
import com.grabbit.android.ui.screens.AddUrlDialog
import com.grabbit.android.ui.screens.BrowserSnifferScreen
import com.grabbit.android.ui.screens.DownloadsScreen
import com.grabbit.android.ui.screens.PlaylistDialog
import com.grabbit.android.ui.screens.SettingsScreen
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.GrabbitTheme

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()

    private val notificationPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { _ -> }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        handleShareIntent(intent)

        setContent {
            GrabbitTheme {
                val jobs by viewModel.jobs.collectAsState()
                val settings by viewModel.settings.collectAsState()
                val ytDlpReady by viewModel.ytDlpReady.collectAsState()
                val ytDlpInitError by viewModel.ytDlpInitError.collectAsState()
                val clipboardBannerUrl by viewModel.clipboardBannerUrl.collectAsState()
                val pendingIncomingUrl by viewModel.pendingIncomingUrl.collectAsState()
                val playlistState by viewModel.playlistState.collectAsState()
                val sniffedMedia by viewModel.sniffedMedia.collectAsState()
                val browserUrl by viewModel.browserUrl.collectAsState()
                val browserTitle by viewModel.browserTitle.collectAsState()
                val ytDlpUpdateStatus by viewModel.ytDlpUpdateStatus.collectAsState()

                var currentTab by remember { mutableStateOf("downloads") }
                var playlistDialogUrl by remember { mutableStateOf<String?>(null) }

                Scaffold(
                    containerColor = GrabbitColors.Bg,
                    bottomBar = {
                        NavigationBar(containerColor = GrabbitColors.Surface) {
                            NavigationBarItem(
                                selected = currentTab == "downloads",
                                onClick = { currentTab = "downloads" },
                                icon = { Icon(Icons.Default.Download, contentDescription = null) },
                                label = { Text("Downloads") }
                            )
                            NavigationBarItem(
                                selected = currentTab == "browser",
                                onClick = { currentTab = "browser" },
                                icon = { Icon(Icons.Default.Language, contentDescription = null) },
                                label = { Text("Browser") }
                            )
                            NavigationBarItem(
                                selected = currentTab == "settings",
                                onClick = { currentTab = "settings" },
                                icon = { Icon(Icons.Default.Settings, contentDescription = null) },
                                label = { Text("Settings") }
                            )
                        }
                    }
                ) { innerPadding ->
                    androidx.compose.foundation.layout.Box(modifier = Modifier.padding(innerPadding)) {
                        when (currentTab) {
                            "downloads" -> DownloadsScreen(
                                jobs = jobs,
                                ytDlpReady = ytDlpReady,
                                ytDlpInitError = ytDlpInitError,
                                clipboardBannerUrl = clipboardBannerUrl,
                                onDismissClipboard = viewModel::dismissClipboardBanner,
                                onAddUrl = { url -> viewModel.enqueueSingle(url) },
                                onOpenPlaylistUrl = { url -> playlistDialogUrl = url },
                                onPause = viewModel::pauseJob,
                                onResume = viewModel::resumeJob,
                                onPauseAll = viewModel::pauseAll,
                                onResumeAll = viewModel::resumeAll,
                                onCancel = viewModel::cancelJob,
                                onRemove = viewModel::removeJob,
                                onClearCompleted = viewModel::clearCompleted
                            )
                            "browser" -> BrowserSnifferScreen(
                                currentUrl = browserUrl,
                                currentTitle = browserTitle,
                                sniffedMedia = sniffedMedia,
                                onPageChanged = viewModel::updateBrowserPage,
                                onMediaSniffed = viewModel::onMediaSniffed,
                                onDownloadSniffed = { media ->
                                    viewModel.enqueueSingle(
                                        url = media.url,
                                        title = media.title,
                                        kind = media.kind,
                                        headersJson = media.headersJson,
                                        pageUrl = media.pageUrl
                                    )
                                    currentTab = "downloads"
                                },
                                onDownloadCurrentPage = { url, title ->
                                    viewModel.enqueueSingle(url = url, title = title)
                                    currentTab = "downloads"
                                },
                                onGetPlaylistFromPage = { url ->
                                    playlistDialogUrl = url
                                },
                                onClearSniffed = viewModel::clearSniffedMedia,
                                onNukeSession = viewModel::resetBrowserUrl
                            )
                            "settings" -> SettingsScreen(
                                settings = settings,
                                ytDlpUpdateStatus = ytDlpUpdateStatus,
                                onSegmentsChange = viewModel::updateSegments,
                                onMaxConcurrentChange = viewModel::updateMaxConcurrent,
                                onMaxHeightChange = viewModel::updateMaxHeight,
                                onCategorizeChange = viewModel::updateCategorize,
                                onClipboardDetectChange = viewModel::updateClipboardDetect,
                                onUpdateYtDlp = viewModel::updateYtDlp
                            )
                        }
                    }
                }

                // Incoming Share Sheet URL dialog
                if (pendingIncomingUrl != null) {
                    AddUrlDialog(
                        initialUrl = pendingIncomingUrl!!,
                        onDismiss = { viewModel.setIncomingUrl(null) },
                        onDownloadSingle = { url ->
                            viewModel.setIncomingUrl(null)
                            viewModel.enqueueSingle(url)
                            currentTab = "downloads"
                        },
                        onFetchPlaylist = { url ->
                            viewModel.setIncomingUrl(null)
                            playlistDialogUrl = url
                        }
                    )
                }

                // Playlist / Channel / Page-links picker dialog
                if (playlistDialogUrl != null) {
                    PlaylistDialog(
                        initialUrl = playlistDialogUrl!!,
                        defaultLimit = settings.playlistLimit,
                        defaultMaxHeight = settings.maxHeight,
                        state = playlistState,
                        onFetch = viewModel::fetchPlaylist,
                        onToggleEntry = viewModel::togglePlaylistEntry,
                        onSelectAll = viewModel::setAllPlaylistSelected,
                        onDownloadSelected = { numbered, maxHeight ->
                            viewModel.downloadSelectedPlaylist(numbered, maxHeight)
                            playlistDialogUrl = null
                            currentTab = "downloads"
                        },
                        onDismiss = {
                            viewModel.clearPlaylistState()
                            playlistDialogUrl = null
                        }
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShareIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        checkClipboardForUrl()
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
            val url = extractFirstUrl(shared) ?: return
            viewModel.setIncomingUrl(url)
        }
    }

    private fun checkClipboardForUrl() {
        if (!viewModel.settings.value.clipboardAutoDetect) return
        val clipboard = getSystemService(ClipboardManager::class.java) ?: return
        val clip = clipboard.primaryClip ?: return
        if (clip.itemCount == 0) return
        val text = clip.getItemAt(0).text?.toString() ?: return
        val url = extractFirstUrl(text) ?: return
        viewModel.onClipboardUrlDetected(url)
    }

    private fun extractFirstUrl(text: String): String? {
        val match = Regex("https?://\\S+").find(text)
        return match?.value?.trimEnd('.', ',', ')', ']', '"', '\'')
    }
}
