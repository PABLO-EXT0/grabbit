package com.grabbit.android.service

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Files
import com.grabbit.android.core.HostPacer
import com.grabbit.android.core.InBrowser
import com.grabbit.android.core.Pacing
import com.grabbit.android.core.Progress
import com.grabbit.android.core.Quality
import com.grabbit.android.core.RetryPolicy
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.core.DownloadRules
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.data.prefs.DownloadMemory
import com.grabbit.android.data.prefs.SettingsRepository
import com.grabbit.android.engine.VideoCompressor
import com.grabbit.android.engine.InBrowserDownloader
import com.grabbit.android.engine.SegmentedDownloader
import com.grabbit.android.engine.SpeedLimit
import com.grabbit.android.engine.YtDlpEngine
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.withContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.OkHttpClient
import java.io.File
import java.util.concurrent.ConcurrentHashMap

class DownloadManager(
    private val context: Context,
    private val dao: JobDao,
    private val httpClient: OkHttpClient,
    private val settingsRepository: SettingsRepository,
    private val scope: CoroutineScope,
    val memory: DownloadMemory,
    private val awaitEngine: suspend () -> Unit
) {
    val jobs: Flow<List<DownloadJob>> = dao.observeAll()

    private val activeTasks = ConcurrentHashMap<Long, Job>()
    private val retries = ConcurrentHashMap<Long, Int>()
    private val queueMutex = Mutex()
    private var lastNotificationMs = 0L
    @Volatile
    private var siteOrder: List<String> = emptyList()
    @Volatile
    private var siteConcurrency: Map<String, Int> = emptyMap()
    @Volatile
    private var defaultSiteConcurrent: Int = 0
    @Volatile
    private var siteConcurrencySet: Boolean = false

    init {
        // Running downloads follow a change of the Speed Limit at once (yt-dlp ones from their next start).
        scope.launch {
            settingsRepository.settings.collect { SpeedLimit.shared.setRate(SpeedLimit.rateFor(it.speedPreset)) }
        }
    }

    fun setSiteOrder(order: List<String>) {
        siteOrder = order
            .map { SiteQueueOps.normalizeSiteHost(it) }
            .filter { it.isNotEmpty() }
            .distinct()
        pumpQueue()
    }

    fun setSiteConcurrency(map: Map<String, Int>, defaultCap: Int) {
        siteConcurrency = map.entries
            .mapNotNull { (k, v) ->
                val host = SiteQueueOps.normalizeSiteHost(k)
                if (host.isEmpty() || v <= 0) null else host to v.coerceIn(1, 10)
            }
            .toMap()
        defaultSiteConcurrent = defaultCap.coerceIn(0, 10)
        siteConcurrencySet = true
        pumpQueue()
    }

    private val connectivity by lazy { context.getSystemService(ConnectivityManager::class.java) }
    private val _heldForWifi = MutableStateFlow(false)

    /** True while queued downloads wait because only Wi-Fi is allowed and the network is metered. */
    val heldForWifi: StateFlow<Boolean> = _heldForWifi.asStateFlow()

    /** Holds or releases the queue when the network turns metered or back. */
    // shortcut: noticed only while the app process lives; use WorkManager if held downloads must start unattended.
    fun watchNetwork() {
        val manager = connectivity ?: return
        var metered = manager.isActiveNetworkMetered
        fun check() {
            val now = manager.isActiveNetworkMetered
            if (now == metered) return
            metered = now
            scope.launch { if (settingsRepository.settings.first().wifiOnly) pumpQueue() }
        }
        manager.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) = check()
            override fun onLost(network: Network) = check()
        })
    }

    suspend fun enqueue(
        url: String,
        title: String = "",
        kind: JobKind? = null,
        headersJson: String = "{}",
        destSubFolder: String = "",
        maxHeight: Int? = null,
        pageUrl: String? = null
    ): Long {
        val settings = settingsRepository.settings.first()
        val quality = Quality.resolve(maxHeight, settings.maxHeight)
        val resolvedKind = kindFor(url, kind ?: inferKind(url), quality, pageUrl)
        val resolvedTitle = title.ifBlank { inferTitleFromUrl(url) }
        val job = DownloadJob(
            url = url.trim(),
            title = resolvedTitle,
            headersJson = headersJson,
            destDir = destSubFolder.ifBlank { "Downloads/Grabbit" },
            kind = resolvedKind,
            status = JobStatus.QUEUED,
            segments = settings.segments,
            maxHeight = quality,
            pageUrl = pageUrl,
            categorize = settings.categorizeByType
        )
        val id = dao.insert(job)
        pumpQueue()
        return id
    }

    suspend fun enqueueBatch(items: List<BatchItem>, destSubFolder: String) {
        val settings = settingsRepository.settings.first()
        for (item in items) {
            val quality = Quality.resolve(item.maxHeight, settings.maxHeight)
            val job = DownloadJob(
                url = item.url.trim(),
                title = item.title,
                headersJson = item.headersJson,
                destDir = destSubFolder,
                kind = kindFor(item.url, item.kind, quality, item.pageUrl),
                status = JobStatus.QUEUED,
                segments = settings.segments,
                maxHeight = quality,
                pageUrl = item.pageUrl,
                categorize = settings.categorizeByType
            )
            dao.insert(job)
        }
        pumpQueue()
    }

    fun pause(jobId: Long) {
        scope.launch {
            activeTasks.remove(jobId)?.cancel()
            YtDlpEngine.cancel(jobId)
            dao.updateStatus(jobId, JobStatus.PAUSED, null)
            pumpQueue()
        }
    }

    fun resume(jobId: Long) {
        scope.launch {
            dao.updateStatus(jobId, JobStatus.QUEUED, null)
            pumpQueue()
        }
    }

    fun pauseAll() {
        scope.launch {
            val ids = activeTasks.keys.toList()
            for (jobId in ids) {
                activeTasks.remove(jobId)?.cancel()
                YtDlpEngine.cancel(jobId)
            }
            dao.pauseAllActive()
            pumpQueue()
        }
    }

    fun resumeAll() {
        scope.launch {
            dao.resumeAllPaused()
            pumpQueue()
        }
    }

    fun pauseJobs(ids: Set<Long>) {
        if (ids.isEmpty()) return
        scope.launch {
            for (jobId in ids) {
                val job = dao.getById(jobId) ?: continue
                if (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED) {
                    activeTasks.remove(jobId)?.cancel()
                    YtDlpEngine.cancel(jobId)
                    dao.updateStatus(jobId, JobStatus.PAUSED, null)
                }
            }
            pumpQueue()
        }
    }

    fun resumeJobs(ids: Set<Long>) {
        if (ids.isEmpty()) return
        scope.launch {
            for (jobId in ids) {
                val job = dao.getById(jobId) ?: continue
                if (job.status == JobStatus.PAUSED || job.status == JobStatus.FAILED || job.status == JobStatus.CANCELLED) {
                    retries.remove(jobId)
                    dao.updateStatus(jobId, JobStatus.QUEUED, null)
                }
            }
            pumpQueue()
        }
    }

    fun resumeOnlySite(site: String) {
        val target = SiteQueueOps.normalizeSiteHost(site)
        if (target.isEmpty()) return
        scope.launch {
            for (job in dao.getAll()) {
                val host = SiteQueueOps.hostOf(job)
                if (host == target && job.status == JobStatus.PAUSED) {
                    retries.remove(job.id)
                    dao.updateStatus(job.id, JobStatus.QUEUED, null)
                } else if (host != target && (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED)) {
                    activeTasks.remove(job.id)?.cancel()
                    YtDlpEngine.cancel(job.id)
                    dao.updateStatus(job.id, JobStatus.PAUSED, null)
                }
            }
            pumpQueue()
        }
    }

    fun pauseExceptSite(site: String) {
        val target = SiteQueueOps.normalizeSiteHost(site)
        if (target.isEmpty()) return
        scope.launch {
            for (job in dao.getAll()) {
                val host = SiteQueueOps.hostOf(job)
                if (host != target && (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED)) {
                    activeTasks.remove(job.id)?.cancel()
                    YtDlpEngine.cancel(job.id)
                    dao.updateStatus(job.id, JobStatus.PAUSED, null)
                }
            }
            pumpQueue()
        }
    }

    fun retryAllFailed() {
        scope.launch {
            for (job in dao.getAll()) {
                if (job.status == JobStatus.FAILED) {
                    retries.remove(job.id)
                    dao.updateStatus(job.id, JobStatus.QUEUED, null)
                }
            }
            pumpQueue()
        }
    }

    fun cancel(jobId: Long) {
        scope.launch {
            activeTasks.remove(jobId)?.cancel()
            YtDlpEngine.cancel(jobId)
            dao.updateStatus(jobId, JobStatus.CANCELLED, null)
            pumpQueue()
        }
    }

    fun removeAll(jobIds: List<Long>) {
        scope.launch {
            for (jobId in jobIds) {
                activeTasks.remove(jobId)?.cancel()
                YtDlpEngine.cancel(jobId)
                dao.getById(jobId)?.takeIf { it.status == JobStatus.DONE }?.let { memory.addFinished(it.url, it.filePath) }
                dao.deleteById(jobId)
            }
            pumpQueue()
        }
    }

    suspend fun changeQueuedQuality(
        jobIds: List<Long>,
        choice: Int,
        copyPausedPartials: Boolean
    ): QualityChangeResult {
        val ids = jobIds.distinct()
        if (Quality.options.none { it.first == choice }) return QualityChangeResult(0, 0, ids.size)
        val height = Quality.resolve(choice, null)
        val result = queueMutex.withLock {
            var updated = 0
            var copied = 0
            for (id in ids) {
                val job = dao.getById(id) ?: continue
                if (!canRequestQualityChange(job) || activeTasks.containsKey(id)) continue
                val hasStaging = YtDlpEngine.hasStagedDownload(context, id)
                if (canChangeQueuedQuality(job) && !hasStaging) {
                    updated += dao.updateQueuedQuality(id, height)
                } else if (job.status == JobStatus.PAUSED && copyPausedPartials) {
                    // A distinct job ID keeps the original paused job and its staging untouched.
                    dao.insert(newQualityCopy(job, height))
                    copied++
                }
            }
            QualityChangeResult(updated, copied, ids.size - updated - copied)
        }
        if (result.copied > 0) pumpQueue()
        return result
    }

    /** Sets connections per file for queued or paused jobs that have not started. Returns how many changed. */
    suspend fun setSegments(jobIds: List<Long>, segments: Int): Int {
        val ids = jobIds.distinct()
        val count = clampSegments(segments)
        return queueMutex.withLock {
            var updated = 0
            for (id in ids) {
                val job = dao.getById(id) ?: continue
                if (activeTasks.containsKey(id)) continue
                if (!canChangeSegments(job, hasSegmentRows = dao.getSegments(id).isNotEmpty())) continue
                updated += dao.updateQueuedSegments(id, count)
            }
            updated
        }
    }

    suspend fun redownloadWithQuality(jobId: Long, choice: Int): Boolean {
        if (Quality.options.none { it.first == choice }) return false
        val job = dao.getById(jobId) ?: return false
        val copy = qualityRedownload(job, choice) ?: return false
        dao.insert(copy)
        pumpQueue()
        return true
    }

    /** Queues the same link again, with the same choices, as a new entry. */
    fun redownload(job: DownloadJob) {
        scope.launch {
            dao.insert(
                job.copy(
                    id = 0, status = JobStatus.QUEUED, filePath = null, error = null,
                    totalBytes = -1, downloadedBytes = 0, progressPercent = 0f, speedBytesPerSec = 0,
                    createdAt = System.currentTimeMillis()
                )
            )
            pumpQueue()
        }
    }

    /** Links not to add again (see [DownloadRules.skipUrls]). */
    suspend fun knownUrls(): Set<String> = withContext(Dispatchers.IO) {
        DownloadRules.skipUrls(dao.getAll(), memory.finished()) { path -> !path.startsWith("/") || java.io.File(path).exists() }
    }

    private val _compressStatus = MutableStateFlow<Map<Long, String>>(emptyMap())
    /** Live text per job being compressed from the Compress screen. */
    val compressStatus: StateFlow<Map<Long, String>> = _compressStatus.asStateFlow()
    private val compressMutex = Mutex()
    private val compressJobs = ConcurrentHashMap<Long, Job>()

    /** Cancels a queued or active background compression job and clears its status. */
    fun cancelCompress(jobId: Long) {
        compressJobs.remove(jobId)?.cancel()
        _compressStatus.update { it - jobId }
        if (_compressStatus.value.values.none { it in BUSY }) pumpQueue()
    }

    /** Compresses finished videos one at a time in the background; the file is swapped only when the result is smaller. */
    fun compressLater(jobs: List<DownloadJob>, mode: CompressMode) {
        if (!DownloadRules.shouldCompressAfterDownload(mode)) return
        val todo = jobs.filter { _compressStatus.value[it.id] == null || _compressStatus.value[it.id] !in BUSY }
        if (todo.isEmpty()) return
        _compressStatus.update { m -> m + todo.associate { it.id to "Waiting…" } }
        for (job in todo) {
            val task = scope.launch(start = CoroutineStart.LAZY) {
                try {
                    runCatching { dao.setCompressPreset(job.id, mode.name) }
                    compressMutex.withLock {
                        var stagedInput: File? = null
                        var stagedOutput: File? = null
                        try {
                            val fresh = dao.getById(job.id)
                            val path = fresh?.filePath
                            if (fresh == null || path == null || !Files.exists(context, path)) {
                                setCompress(job.id, "Failed: File missing"); return@withLock
                            }
                            setCompress(job.id, "Compressing…")
                            runCatching { DownloadService.update(context, activeTasks.size.coerceAtLeast(1), 100, "Compressing… ${fresh.title}") }
                            // Read the preset now: the user may have changed it while the job was waiting.
                            val chosen = dao.getById(job.id)?.compressPreset
                                ?.let { name -> CompressMode.entries.firstOrNull { it.name == name } }
                                ?.takeIf { it != CompressMode.OFF }
                            val isMediaStore = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && path.startsWith("Downloads/")
                            val workFile = if (isMediaStore) {
                                Files.copyToStaging(context, path)?.also { stagedInput = it }
                            } else {
                                File(path).takeIf { it.isFile }
                            }
                            if (workFile == null) {
                                setCompress(job.id, "Failed: File missing"); return@withLock
                            }
                            val beforeBytes = workFile.length()
                            val result = VideoCompressor.compress(context, workFile.absolutePath, chosen ?: mode)
                            val afterBytes = File(result).length()
                            if (result == workFile.absolutePath || (beforeBytes > 0L && afterBytes >= beforeBytes)) {
                                setCompress(job.id, "Not smaller — kept original")
                            } else if (isMediaStore) {
                                val outFile = File(result).also { stagedOutput = it }
                                val newPath = Files.replaceFromStaging(context, path, outFile)
                                if (newPath == null) {
                                    setCompress(job.id, "Failed: Could not replace file")
                                } else {
                                    dao.updateFileInfo(job.id, newPath, newPath.substringAfterLast('/').ifBlank { fresh.title })
                                    memory.addCompressed(newPath)
                                    setCompress(job.id, formatCompressedStatus(beforeBytes, afterBytes))
                                }
                            } else {
                                dao.updateFileInfo(job.id, result, result.substringAfterLast('/').ifBlank { fresh.title })
                                memory.addCompressed(result)
                                setCompress(job.id, formatCompressedStatus(beforeBytes, afterBytes))
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Throwable) {
                            setCompress(job.id, formatCompressFailure(e))
                        } finally {
                            stagedOutput?.delete()
                            stagedInput?.let { file ->
                                val parent = file.parentFile
                                file.delete()
                                val stagingRoot = runCatching { StorageHelper.stagingDir(context) }.getOrNull()
                                if (parent != null && stagingRoot != null && parent != stagingRoot && parent.name.startsWith("compress-")) {
                                    parent.deleteRecursively()
                                }
                            }
                            if (_compressStatus.value.values.none { it in BUSY }) pumpQueue()
                        }
                    }
                } finally {
                    currentCoroutineContext()[Job]?.let { compressJobs.remove(job.id, it) }
                }
            }
            compressJobs[job.id] = task
            task.start()
        }
    }

    private fun formatCompressedStatus(beforeBytes: Long, afterBytes: Long): String {
        if (beforeBytes > 0L && afterBytes in 1L until beforeBytes) {
            val pct = ((beforeBytes - afterBytes) * 100L / beforeBytes).toInt()
            return "Compressed (-$pct%)"
        }
        return "Compressed"
    }

    private fun formatCompressFailure(e: Throwable): String {
        val raw = e.message?.replace(Regex("\\s+"), " ")?.trim()
            ?.takeIf { it.isNotEmpty() }
            ?: e::class.simpleName
            ?: "Unknown error"
        val short = raw.take(60)
        return "Failed: $short"
    }

    /** Saves a new preset on a video that is still waiting; one already compressing keeps its own. */
    fun setQueuedCompressPreset(jobId: Long, mode: CompressMode) {
        if (mode == CompressMode.OFF || _compressStatus.value[jobId] != "Waiting…") return
        scope.launch { dao.setCompressPreset(jobId, mode.name) }
    }

    private fun setCompress(id: Long, text: String) = _compressStatus.update { it + (id to text) }

    fun pumpQueue() {
        scope.launch {
            queueMutex.withLock {
                val settings = settingsRepository.settings.first()
                val held = settings.wifiOnly && connectivity?.isActiveNetworkMetered == true
                if (held) {
                    for (id in activeTasks.keys.toList()) {
                        val task = activeTasks.remove(id) ?: continue
                        task.cancel()
                        YtDlpEngine.cancel(id)
                        dao.updateStatus(id, JobStatus.QUEUED, null)
                    }
                }
                val pending = dao.getPendingJobs()
                val orderedPending = SiteQueueOps.sortBySitePriority(pending, siteOrder)
                _heldForWifi.value = held && pending.isNotEmpty()
                val availableSlots = if (held) 0 else (settings.maxConcurrent - activeTasks.size).coerceAtLeast(0)

                val effectiveSiteConcurrency = if (siteConcurrencySet) siteConcurrency else settings.siteConcurrency
                val effectiveDefaultSiteConcurrent = if (siteConcurrencySet) defaultSiteConcurrent else settings.defaultSiteConcurrent
                val toStart = pickStarts(
                    orderedPending,
                    activeTasks.keys.toSet(),
                    availableSlots,
                    siteConcurrency = effectiveSiteConcurrency,
                    defaultSiteConcurrent = effectiveDefaultSiteConcurrent
                )

                for (job in toStart) {
                    dao.updateStatus(job.id, JobStatus.RUNNING, null)
                    val task = scope.launch(start = CoroutineStart.LAZY) {
                        runJob(job)
                    }
                    activeTasks[job.id] = task
                    task.start()
                }

                if (activeTasks.isEmpty() && !keepServiceFor(pending, held)) {
                    runCatching { DownloadService.stop(context) }
                } else {
                    val first = toStart.firstOrNull() ?: pending.firstOrNull()
                    if (first != null) {
                        runCatching {
                            DownloadService.update(
                                context,
                                activeTasks.size.coerceAtLeast(1),
                                first.progressPercent.toInt(),
                                first.title
                            )
                        }
                    }
                }
            }
        }
    }

    private suspend fun runJob(job: DownloadJob) {
        try {
            val exportedPath = when (job.kind) {
                JobKind.FILE -> {
                    // No extra spacing normally; waits out a host that is being backed off (429/403, Retry-After).
                    Pacing.pass(Pacing.hostFor(job.url, job.pageUrl), 0L)
                    SegmentedDownloader.download(
                        context = context,
                        httpClient = httpClient,
                        dao = dao,
                        job = job,
                        onProgress = { downloaded, total, percent, speed ->
                            dao.updateProgress(job.id, downloaded, total, percent, speed)
                            maybeNotify(job.title, percent.toInt())
                        }
                    )
                }
                JobKind.WEBVIEW -> {
                    InBrowserDownloader.download(
                        context = context,
                        httpClient = httpClient,
                        dao = dao,
                        job = job,
                        onProgress = { downloaded, total, percent, speed ->
                            dao.updateProgress(job.id, downloaded, total, percent, speed)
                            maybeNotify(job.title, percent.toInt())
                        }
                    )
                }
                JobKind.STREAM, JobKind.YTDLP -> {
                    awaitEngine()
                    var lastWriteMs = 0L
                    val host = Pacing.hostFor(job.url, job.pageUrl)
                    val (path, size) = YtDlpEngine.retryDeadLinks(
                        beforeRetry = { YtDlpEngine.discardPartial(context, job.id) },
                        host = host
                    ) {
                        Pacing.pass(host, if (job.kind == JobKind.YTDLP) Pacing.PAGE_GAP_MS else 0L)
                        YtDlpEngine.download(
                            context = context,
                            job = job,
                            onProgress = { percent, _, line ->
                                val report = Progress.parse(line)
                                val now = System.currentTimeMillis()
                                if (report.totalBytes != null && now - lastWriteMs >= 500L) {
                                    lastWriteMs = now
                                    // Written on yt-dlp's own thread, so reports stay in order.
                                    val done = (report.totalBytes * (percent / 100.0)).toLong()
                                    runBlocking {
                                        dao.updateProgress(job.id, done, report.totalBytes, percent, report.speed ?: 0L)
                                    }
                                }
                                maybeNotify(job.title, percent.toInt())
                            }
                        )
                    }
                    dao.updateProgress(job.id, size, size, 100f, 0L)
                    path
                }
            }

            val compressMode = settingsRepository.settings.first().compress
            var compressFailure: String? = null
            val finalPath = if (DownloadRules.shouldCompressAfterDownload(compressMode)) {
                runCatching { DownloadService.update(context, activeTasks.size.coerceAtLeast(1), 100, "Compressing… ${job.title}") }
                VideoCompressor.compress(context, exportedPath, compressMode) {
                    compressFailure = "Auto-compress failed, kept the original: $it"
                }.also { if (it != exportedPath) memory.addCompressed(it) }
            } else exportedPath

            val finalName = finalPath.substringAfterLast('/')
            dao.updateFileInfo(job.id, finalPath, finalName.ifBlank { job.title })
            val size = (dao.getById(job.id)?.totalBytes ?: job.totalBytes).coerceAtLeast(1L)
            dao.updateProgress(job.id, size, size, 100f, 0L)
            retries.remove(job.id)
            dao.updateStatus(job.id, JobStatus.DONE, compressFailure) // the job card shows this message
            memory.addFinished(job.url, finalPath)
            Pacing.succeeded(Pacing.hostFor(job.url, job.pageUrl))
            runCatching { Alerts.finished(context, job.id, finalName.ifBlank { job.title }, finalPath) }
        } catch (_: CancellationException) {
            // Pause or cancel already updated status
        } catch (e: Throwable) {
            // Pause/cancel kills yt-dlp, which throws its own exception: that is not a failure.
            currentCoroutineContext().ensureActive()
            // Interrupted (screen off, network dropped): wait and queue it again instead of failing it.
            Pacing.report(Pacing.hostFor(job.url, job.pageUrl), e.message)
            val tried = retries[job.id] ?: 0
            if (RetryPolicy.shouldRetry(e, tried)) {
                retries[job.id] = tried + 1
                delay(RetryPolicy.backoffMs(tried + 1))
                dao.updateStatus(job.id, JobStatus.QUEUED, null)
                return
            }
            retries.remove(job.id)
            val reason = YtDlpEngine.errorMessage(e.message)
            dao.updateStatus(job.id, JobStatus.FAILED, reason)
            runCatching { Alerts.failed(context, job.id, job.title, reason) }
        } finally {
            // A resumed job may already have a newer task under this id; only remove our own.
            currentCoroutineContext()[Job]?.let { activeTasks.remove(job.id, it) }
            pumpQueue()
        }
    }

    private fun maybeNotify(title: String, percent: Int) {
        val now = System.currentTimeMillis()
        if (now - lastNotificationMs >= 750L) {
            lastNotificationMs = now
            runCatching {
                DownloadService.update(context, activeTasks.size.coerceAtLeast(1), percent, title)
            }
        }
    }

    companion object {
        // Sites refuse a burst of page requests, which is what a big playlist looks like.
        // shortcut: fixed limits for every site; make them settings if one still refuses.
        private val BUSY = setOf("Waiting…", "Compressing…")
        const val MAX_SEGMENTS = 16

        internal fun clampSegments(segments: Int): Int = segments.coerceIn(1, MAX_SEGMENTS)

        /** Queued or paused, and nothing downloaded or segmented yet, so the connection count can still change. */
        internal fun canChangeSegments(job: DownloadJob, hasSegmentRows: Boolean = false): Boolean =
            (job.status == JobStatus.QUEUED || job.status == JobStatus.PAUSED) &&
                isUntouched(job) && !hasSegmentRows

        /**
         * In-browser (webview) jobs queued or running keep the foreground service alive even in the gaps
         * between jobs, so the process (and the WebView doing the work) isn't killed in the background.
         */
        internal fun keepServiceFor(pending: List<DownloadJob>, held: Boolean): Boolean =
            !held && pending.any { it.kind == JobKind.WEBVIEW && (it.status == JobStatus.QUEUED || it.status == JobStatus.RUNNING) }

        /**
         * The queued jobs to start now: oldest first, honoring optional per-site concurrency limits
         * ([siteConcurrency], [defaultSiteConcurrent] where 0 means follow [slots]) and holding any host
         * to one job while it is being backed off ([pacer] widened after a 429/403).
         */
        internal fun pickStarts(
            pending: List<DownloadJob>,
            active: Set<Long>,
            slots: Int,
            pacer: HostPacer = Pacing.shared,
            siteConcurrency: Map<String, Int> = emptyMap(),
            defaultSiteConcurrent: Int = 0
        ): List<DownloadJob> {
            fun hostOf(j: DownloadJob) = SiteQueueOps.hostOf(j)
            val allJobs = HashMap<String, Int>()
            for (j in pending) if (j.id in active) {
                val h = hostOf(j)
                if (h.isNotEmpty()) allJobs.merge(h, 1, Int::plus)
            }
            val normalizedLimits = siteConcurrency.entries
                .mapNotNull { (k, v) ->
                    val key = SiteQueueOps.normalizeSiteHost(k)
                    if (key.isEmpty() || v <= 0) null else key to v.coerceIn(1, 10)
                }
                .toMap()
            val defaultLimit = defaultSiteConcurrent.takeIf { it > 0 }?.coerceIn(1, 10)
            val picked = mutableListOf<DownloadJob>()
            for (job in pending) {
                if (picked.size >= slots) break
                if (job.status != JobStatus.QUEUED || job.id in active) continue
                val host = hostOf(job)
                if (host.isNotEmpty()) {
                    val current = allJobs[host] ?: 0
                    val pacingHost = Pacing.hostFor(job.url, job.pageUrl) ?: ""
                    if (pacingHost.isNotEmpty() && pacer.widened(pacingHost) && current >= pacer.cap(pacingHost, Int.MAX_VALUE)) continue
                    val siteCap = normalizedLimits[host] ?: defaultLimit
                    if (siteCap != null && current >= siteCap) continue
                }
                if (host.isNotEmpty()) allJobs.merge(host, 1, Int::plus)
                picked += job
            }
            return picked
        }

        private val FILE_EXTS = setOf(
            "mp4", "m4v", "webm", "mkv", "mov", "avi", "flv", "mp3", "m4a", "aac", "ogg", "opus",
            "flac", "wav", "zip", "rar", "7z", "tar", "gz", "iso", "pdf", "epub", "apk"
        )
        private val STREAM_EXTS = setOf("m3u8", "mpd")

        /** A plain video file wanted as audio only has to go through yt-dlp, which can extract it. */
        internal fun kindFor(url: String, kind: JobKind, quality: Int?, pageUrl: String? = null): JobKind {
            if (kind != JobKind.STREAM && kind != JobKind.WEBVIEW && InBrowser.routes(url, pageUrl)) return JobKind.WEBVIEW
            val name = url.substringBefore('?').substringBefore('#').substringAfterLast('/')
            val video = Categories.categoryForFile(name) == "Video"
            return if (quality == Quality.AUDIO && kind == JobKind.FILE && video) JobKind.STREAM else kind
        }

        internal fun supportsQuality(job: DownloadJob): Boolean = when (job.kind) {
            JobKind.FILE, JobKind.WEBVIEW -> false
            // Direct video files can enter STREAM for audio extraction only.
            JobKind.STREAM -> inferKind(job.url) == JobKind.STREAM
            JobKind.YTDLP -> inferKind(job.url) == JobKind.YTDLP
        }

        internal fun canRequestQualityChange(job: DownloadJob): Boolean = supportsQuality(job) &&
            (job.status == JobStatus.PAUSED || (job.status == JobStatus.QUEUED && isUntouched(job)))

        private fun isUntouched(job: DownloadJob): Boolean = job.downloadedBytes == 0L &&
            job.progressPercent == 0f && job.filePath == null

        internal fun canChangeQueuedQuality(job: DownloadJob): Boolean =
            canRequestQualityChange(job) && isUntouched(job)

        internal fun newQualityCopy(job: DownloadJob, height: Int?): DownloadJob = job.copy(
            id = 0, status = JobStatus.QUEUED, filePath = null, error = null,
            title = if (job.status == JobStatus.DONE) job.title.substringBeforeLast('.', job.title) else job.title,
            totalBytes = -1, downloadedBytes = 0, progressPercent = 0f, speedBytesPerSec = 0,
            maxHeight = height, createdAt = System.currentTimeMillis()
        )

        internal fun qualityRedownload(job: DownloadJob, choice: Int): DownloadJob? {
            if (job.status != JobStatus.DONE || !supportsQuality(job)) return null
            return newQualityCopy(job, Quality.resolve(choice, null))
        }

        fun inferKind(url: String): JobKind {
            val path = url.substringBefore('?').substringBefore('#').lowercase()
            val ext = path.substringAfterLast('.', "")
            return when {
                ext in STREAM_EXTS -> JobKind.STREAM
                ext in FILE_EXTS -> JobKind.FILE
                else -> JobKind.YTDLP
            }
        }

        fun inferTitleFromUrl(url: String): String {
            val clean = url.substringBefore('?').substringBefore('#').trimEnd('/')
            return clean.substringAfterLast('/', "Download").ifBlank { "Download" }
        }
    }
}

data class QualityChangeResult(val updated: Int, val copied: Int, val skipped: Int)

object SiteQueueOps {
    private const val UNRANKED_OFFSET = 1000

    fun normalizeSiteHost(url: String): String {
        val raw = url.trim()
        if (raw.isEmpty()) return ""
        val host = runCatching {
            val candidate = if (raw.contains("://")) raw else "https://$raw"
            java.net.URI(candidate).host
        }.getOrNull()
            ?: raw
                .substringAfter("://", raw)
                .substringBefore('/')
                .substringBefore('?')
                .substringBefore('#')
                .substringAfterLast('@')
                .substringBefore(':')
        return host.trim().lowercase().removePrefix("www.")
    }

    internal fun hostOf(job: DownloadJob): String =
        normalizeSiteHost(job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url)

    fun siteRank(host: String, siteOrder: List<String>): Int {
        val normalized = normalizeSiteHost(host)
        if (normalized.isEmpty()) return siteOrder.size + UNRANKED_OFFSET
        val idx = siteOrder.indexOfFirst { normalizeSiteHost(it) == normalized }
        return if (idx >= 0) idx else siteOrder.size + UNRANKED_OFFSET
    }

    fun sortBySitePriority(jobs: List<DownloadJob>, siteOrder: List<String>): List<DownloadJob> =
        jobs.sortedWith(compareBy({ siteRank(hostOf(it), siteOrder) }, { it.id }))
}

data class BatchItem(
    val url: String,
    val title: String,
    val kind: JobKind,
    val headersJson: String = "{}",
    val maxHeight: Int? = null,
    val pageUrl: String? = null
)
