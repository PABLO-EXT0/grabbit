package com.grabbit.android

import android.app.Application
import androidx.room.Room
import com.grabbit.android.data.db.GrabbitDatabase
import com.grabbit.android.data.db.MIGRATION_1_2
import com.grabbit.android.data.db.MIGRATION_2_3
import com.grabbit.android.data.prefs.SettingsRepository
import com.grabbit.android.service.DownloadManager
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import okhttp3.ConnectionPool
import okhttp3.Dispatcher
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class GrabbitApp : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    lateinit var database: GrabbitDatabase
        private set
    lateinit var settingsRepository: SettingsRepository
        private set
    lateinit var httpClient: OkHttpClient
        private set
    lateinit var downloadManager: DownloadManager
        private set

    private val _ytDlpReady = MutableStateFlow(false)
    val ytDlpReady: StateFlow<Boolean> = _ytDlpReady.asStateFlow()

    private val _ytDlpInitError = MutableStateFlow<String?>(null)
    val ytDlpInitError: StateFlow<String?> = _ytDlpInitError.asStateFlow()

    // Completed once yt-dlp is unpacked and the startup update has been tried.
    private val engine = CompletableDeferred<Unit>()

    suspend fun awaitEngine() {
        withTimeoutOrNull(ENGINE_WAIT_MS) { engine.await() }
        check(_ytDlpReady.value) {
            "yt-dlp engine is not ready" + (_ytDlpInitError.value?.let { ": $it" } ?: ". Try again in a moment.")
        }
    }

    override fun onCreate() {
        super.onCreate()
        // GeckoView runs pages and extensions in further processes of this app; none of them may start
        // the database, the downloader or yt-dlp a second time.
        if (!isMainProcess()) return
        instance = this
        com.grabbit.android.core.Cookies.init(noBackupFilesDir)

        database = Room.databaseBuilder(
            applicationContext,
            GrabbitDatabase::class.java,
            "grabbit.db"
        ).addMigrations(MIGRATION_1_2, MIGRATION_2_3).build()

        settingsRepository = SettingsRepository(applicationContext)

        val dispatcher = Dispatcher().apply {
            maxRequests = 64
            maxRequestsPerHost = 16
        }

        httpClient = OkHttpClient.Builder()
            .dispatcher(dispatcher)
            .connectionPool(ConnectionPool(16, 5, TimeUnit.MINUTES))
            .followRedirects(true)
            .followSslRedirects(true)
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .build()

        downloadManager = DownloadManager(
            context = applicationContext,
            dao = database.jobDao(),
            httpClient = httpClient,
            settingsRepository = settingsRepository,
            scope = appScope,
            memory = com.grabbit.android.data.prefs.DownloadMemory(applicationContext),
            awaitEngine = ::awaitEngine
        )

        downloadManager.watchNetwork()

        appScope.launch {
            downloadManager.sweepStaging()
            initYoutubeDl()
            // Sites change faster than app releases: an old yt-dlp is the usual reason downloads fail.
            if (_ytDlpReady.value) {
                updateYoutubeDl().onFailure { android.util.Log.w("GrabbitApp", "yt-dlp update skipped", it) }
            }
            engine.complete(Unit)
        }
        // Whatever was queued or cut off when the process last ended goes on now (stream jobs wait for the engine).
        downloadManager.pumpQueue()
    }

    private fun isMainProcess(): Boolean {
        val name = if (android.os.Build.VERSION.SDK_INT >= 28) getProcessName() else runCatching {
            File("/proc/self/cmdline").readText().trim('\u0000', ' ')
        }.getOrDefault(packageName)
        return name == packageName
    }

    private fun initYoutubeDl() {
        try {
            dropStaleYtDlp()
            YoutubeDL.getInstance().init(this)
            FFmpeg.getInstance().init(this)
            _ytDlpReady.value = true
            _ytDlpInitError.value = null
        } catch (e: Throwable) {
            android.util.Log.e("GrabbitApp", "initYoutubeDl failed", e)
            val detail = buildString {
                append(e::class.simpleName ?: "Error")
                if (!e.message.isNullOrBlank()) append(": ").append(e.message)
                e.cause?.let { c ->
                    append(" (")
                    append(c::class.simpleName ?: "Cause")
                    if (!c.message.isNullOrBlank()) append(": ").append(c.message)
                    append(")")
                }
            }
            _ytDlpInitError.value = detail
        }
    }

    // The library keeps an already unpacked yt-dlp across app upgrades, so a new APK would keep the old one.
    private fun dropStaleYtDlp() {
        val installed = packageManager.getPackageInfo(packageName, 0).lastUpdateTime
        val prefs = getSharedPreferences("engine", MODE_PRIVATE)
        if (prefs.getLong("apk", 0L) != installed) {
            File(noBackupFilesDir, "${YoutubeDL.baseName}/${YoutubeDL.ytdlpDirName}").deleteRecursively()
            // The updater trusts this remembered version, so it must be forgotten along with the file.
            getSharedPreferences("youtubedl-android", MODE_PRIVATE)
                .edit().remove("dlpVersion").remove("dlpVersionName").apply()
            prefs.edit().putLong("apk", installed).apply()
        }
    }

    suspend fun updateYoutubeDl(): Result<YoutubeDL.UpdateStatus?> = withContext(Dispatchers.IO) {
        try {
            val status = YoutubeDL.getInstance().updateYoutubeDL(this@GrabbitApp, YoutubeDL.UpdateChannel.STABLE)
            Result.success(status)
        } catch (e: Throwable) {
            Result.failure(e)
        }
    }

    companion object {
        private const val ENGINE_WAIT_MS = 90_000L

        lateinit var instance: GrabbitApp
            private set
    }
}
