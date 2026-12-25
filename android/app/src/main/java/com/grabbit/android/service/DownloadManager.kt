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
import com.grabbit.android.core.Torrents
import com.grabbit.android.core.Underpass
import com.grabbit.android.engine.TorrentContents
import com.grabbit.android.engine.TorrentEngine
import com.grabbit.android.engine.TorrentException
import com.grabbit.android.engine.TorrentStore
import com.grabbit.android.engine.TunnelGone
import android.net.NetworkRequest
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
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.NonCancellable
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

    private val tasks = TaskBook(scope)
    private val torrentStore = TorrentStore(File(context.filesDir, "torrents"))
    private val torrents = TorrentEngine(torrentStore, File(context.cacheDir, "torrents"))
    private val torrentTasks = ConcurrentHashMap.newKeySet<Long>()
    private val _torrentNotice = MutableStateFlow<TorrentNotice?>(null)

    /** "Torrent mode on" and "off", said by itself as torrents start and stop. */
    val torrentNotice: StateFlow<TorrentNotice?> = _torrentNotice.asStateFlow()
    private var tunnelWatch: Job? = null
    private val retries = ConcurrentHashMap<Long, Int>()
    private var recovered = false
    @Volatile
    private var online = true
    /** Set once every running job has only been waiting for a Browser tab for [TAB_WAIT_MS]. */
    @Volatile
    private var tabWaitExpired = false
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
        // Waiting for a tab is not downloading: after a while it must not hold the foreground service, whose
        // background time Android limits. A short wait keeps it, so the process is not frozen mid-playlist.
        scope.launch {
            jobs.map { onlyWaitingForTab(it) }.distinctUntilChanged().collectLatest { waiting ->
                if (waiting) delay(TAB_WAIT_MS)
                if (tabWaitExpired != waiting) {
                    tabWaitExpired = waiting
                    pumpQueue()
                }
            }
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

    /** Holds or releases the queue when the network comes, goes, or turns metered or back. */
    // shortcut: noticed only while the app process lives; use WorkManager if held downloads must start unattended.
    fun watchNetwork() {
        val manager = connectivity ?: return
        online = manager.activeNetwork != null
        var metered = manager.isActiveNetworkMetered
        fun check(connected: Boolean) {
            val back = connected && !online
            online = connected
            val now = manager.isActiveNetworkMetered
            val changed = now != metered
            metered = now
            if (back) pumpQueue()
            else if (changed) scope.launch { if (settingsRepository.settings.first().wifiOnly) pumpQueue() }
        }
        val vpn = NetworkRequest.Builder()
            .addTransportType(NetworkCapabilities.TRANSPORT_VPN)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
            .build()
        manager.registerNetworkCallback(vpn, object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) = pumpQueue()
            override fun onLost(network: Network) {
                // At once, without waiting for the queue.
                torrents.halt()
                pumpQueue()
            }
        })
        manager.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) = check(true)
            override fun onLost(network: Network) = check(false)
        })
    }

    /** Removes staging folders left by removed jobs and killed compressions. */
    suspend fun sweepStaging() = compressMutex.withLock {
        runCatching { sweepStagingDir(StorageHelper.stagingDir(context)) { dao.getById(it) != null } }
        Unit
    }

    /** Android's background time for the service ran out: everything stops, resumable. */
    fun onBackgroundTimeout() {
        runCatching { Alerts.stopped(context) }
        scope.launch {
            tasks.mutex.withLock {
                for (jobId in tasks.ids) {
                    tasks.stop(jobId)
                    YtDlpEngine.cancel(jobId)
                }
                dao.pauseAllActive()
            }
            // Only after the pause: ending the last compression pumps the queue.
            for (id in compressJobs.keys.toList()) cancelCompress(id)
            pumpQueue()
        }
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

    fun underpass(): Underpass.State = Underpass.ask(context)

    fun readTorrent(data: ByteArray): TorrentContents = torrents.read(data)

    /** What a magnet link holds, asked of the swarm through Underpass. */
    suspend fun torrentContents(magnet: String): TorrentContents {
        val on = withContext(Dispatchers.IO) { underpass() } as? Underpass.State.On ?: throw TunnelGone()
        return torrents.metadata(on.address, magnet)
    }

    /**
     * Puts a torrent in the list: [data] is its .torrent file when there is one, [chosen] the numbers of
     * the files to fetch (null: all). Returns false when it is in the list already.
     */
    suspend fun enqueueTorrent(magnet: String, data: ByteArray?, chosen: Set<Int>?): Boolean {
        val hash = data?.let { torrents.read(it).hash } ?: Torrents.hashOf(magnet)
            ?: throw TorrentException("That magnet link can't be read.")
        val same = dao.getAll().filter { it.kind == JobKind.TORRENT && Torrents.hashOf(it.url) == hash }
        if (same.any { it.status != JobStatus.DONE }) return false
        withContext(Dispatchers.IO) {
            data?.let { torrentStore.save(hash, it) }
            torrentStore.choose(hash, chosen)
        }
        val contents = torrentStore.load(hash)?.let { torrents.read(it) }
        val settings = settingsRepository.settings.first()
        dao.insert(
            DownloadJob(
                url = magnet,
                title = contents?.name ?: Torrents.nameOf(magnet),
                destDir = "Downloads/Grabbit",
                kind = JobKind.TORRENT,
                totalBytes = contents?.files?.filter { chosen == null || it.index in chosen }?.sumOf { it.size } ?: -1L,
                categorize = settings.categorizeByType
            )
        )
        pumpQueue()
        return true
    }

    /** Looks once a second while torrents wait or run: the tunnel can go without Android saying so. */
    private fun watchTunnel(seen: Underpass.State) {
        if (tunnelWatch?.isActive == true) return
        tunnelWatch = scope.launch(Dispatchers.IO) {
            var last = seen
            while (true) {
                if (dao.getPendingJobs().none { it.kind == JobKind.TORRENT }) break
                val now = underpass()
                if (now != last) {
                    if (now !is Underpass.State.On) torrents.halt()
                    pumpQueue()
                }
                last = now
                delay(1000)
            }
        }
    }

    /** Stops running torrents while the tunnel is away, and says which of [pending] may start. Holds the mutex. */
    private suspend fun gateTorrents(pending: List<DownloadJob>): List<DownloadJob> {
        if (pending.none { it.kind == JobKind.TORRENT }) return pending
        val state = withContext(Dispatchers.IO) { underpass() }
        watchTunnel(state)
        if (state !is Underpass.State.Off) return pending
        torrents.halt()
        val waiting = "$WAITING_FOR_UNDERPASS: ${state.why}"
        for (job in pending.filter { it.kind == JobKind.TORRENT }) {
            if (tasks.isActive(job.id)) {
                tasks.stop(job.id)
                if (torrentTasks.remove(job.id)) _torrentNotice.value = TorrentNotice("Torrent mode paused: Underpass disconnected")
                dao.updateStatus(job.id, JobStatus.QUEUED, waiting)
            } else if (job.error != waiting) {
                dao.updateStatus(job.id, JobStatus.QUEUED, waiting)
            }
        }
        return pending.filter { it.kind != JobKind.TORRENT }
    }

    private fun torrentEnded(jobId: Long, why: String? = null) {
        if (torrentTasks.remove(jobId) && torrentTasks.isEmpty()) {
            _torrentNotice.value = TorrentNotice(why ?: "Torrent mode off ✓")
        }
    }

    /** Call with [tasks]' mutex held. */
    private suspend fun halt(jobId: Long, status: JobStatus) {
        tasks.stop(jobId)
        YtDlpEngine.cancel(jobId)
        dao.updateStatus(jobId, status, null)
    }

    fun pause(jobId: Long) {
        scope.launch {
            tasks.mutex.withLock {
                // It may have finished a moment ago: a saved file must not turn Paused and be fetched again.
                if (dao.getById(jobId)?.status != JobStatus.DONE) halt(jobId, JobStatus.PAUSED)
            }
            pumpQueue()
        }
    }

    fun resume(jobId: Long) {
        scope.launch {
            dao.updateStatus(jobId, JobStatus.QUEUED, null)
            pumpQueue()
        }
    }

    /** Puts a waiting download at the head of the queue: it is the next to start. */
    fun goFirst(jobId: Long) {
        scope.launch {
            memory.addGoFirst(jobId, dao.getPendingJobs().mapTo(HashSet()) { it.id })
            pumpQueue()
        }
    }

    fun pauseAll() {
        scope.launch {
            tasks.mutex.withLock {
                for (jobId in tasks.ids) {
                    tasks.stop(jobId)
                    YtDlpEngine.cancel(jobId)
                }
                dao.pauseAllActive()
            }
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
            tasks.mutex.withLock {
                for (jobId in ids) {
                    val job = dao.getById(jobId) ?: continue
                    if (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED) halt(jobId, JobStatus.PAUSED)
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
            tasks.mutex.withLock {
                for (job in dao.getAll()) {
                    val host = SiteQueueOps.hostOf(job)
                    if (host == target && job.status == JobStatus.PAUSED) {
                        retries.remove(job.id)
                        dao.updateStatus(job.id, JobStatus.QUEUED, null)
                    } else if (host != target && (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED)) {
                        halt(job.id, JobStatus.PAUSED)
                    }
                }
            }
            pumpQueue()
        }
    }

    fun pauseExceptSite(site: String) {
        val target = SiteQueueOps.normalizeSiteHost(site)
        if (target.isEmpty()) return
        scope.launch {
            tasks.mutex.withLock {
                for (job in dao.getAll()) {
                    val host = SiteQueueOps.hostOf(job)
                    if (host != target && (job.status == JobStatus.RUNNING || job.status == JobStatus.QUEUED)) {
                        halt(job.id, JobStatus.PAUSED)
                    }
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
            tasks.mutex.withLock {
                if (dao.getById(jobId)?.status != JobStatus.DONE) halt(jobId, JobStatus.CANCELLED)
            }
            pumpQueue()
        }
    }

    fun removeAll(jobIds: List<Long>) {
        scope.launch {
            tasks.mutex.withLock {
                for (jobId in jobIds) {
                    tasks.stop(jobId)
                    YtDlpEngine.cancel(jobId)
                    val job = dao.getById(jobId)
                    job?.takeIf { it.status == JobStatus.DONE }?.let { memory.addFinished(it.url, it.filePath) }
                    dao.deleteById(jobId)
                    val hash = job?.takeIf { it.kind == JobKind.TORRENT }?.let { Torrents.hashOf(it.url) }
                    if (hash != null && dao.getAll().none { it.kind == JobKind.TORRENT && Torrents.hashOf(it.url) == hash }) {
                        torrentStore.forget(hash)
                    }
                }
            }
            for (jobId in jobIds) {
                if (compressJobs.containsKey(jobId)) cancelCompress(jobId)
                // After the stopped task has ended, so it cannot write the partial file back.
                launch { tasks.turn(jobId) { YtDlpEngine.discardPartial(context, jobId) } }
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
        val result = tasks.mutex.withLock {
            var updated = 0
            var copied = 0
            for (id in ids) {
                val job = dao.getById(id) ?: continue
                if (!canRequestQualityChange(job) || tasks.isActive(id)) continue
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
        return tasks.mutex.withLock {
            var updated = 0
            for (id in ids) {
                val job = dao.getById(id) ?: continue
                if (tasks.isActive(id)) continue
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
    fun compressLater(jobs: List<DownloadJob>, mode: CompressMode) = queueCompress(jobs, mode, auto = false)

    /** [auto]: asked for by the setting right after the download, so its outcome also goes on the job card. */
    private fun queueCompress(jobs: List<DownloadJob>, mode: CompressMode, auto: Boolean) {
        if (!DownloadRules.shouldCompressAfterDownload(mode)) return
        val todo = jobs.filter { _compressStatus.value[it.id] == null || _compressStatus.value[it.id] !in BUSY }
        if (todo.isEmpty()) return
        _compressStatus.update { m -> m + todo.associate { it.id to "Waiting…" } }
        for (job in todo) {
            val task = scope.launch(start = CoroutineStart.LAZY) {
                var savedAt = job.filePath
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
                            runCatching { DownloadService.update(context, tasks.size.coerceAtLeast(1), 100, "Compressing… ${fresh.title}") }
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
                            var failure: String? = null
                            val result = VideoCompressor.compress(context, workFile.absolutePath, chosen ?: mode) { failure = it }
                            val afterBytes = File(result).length()
                            if (failure != null) {
                                compressFailed(job.id, failure!!, auto)
                            } else if (result == workFile.absolutePath || (beforeBytes > 0L && afterBytes >= beforeBytes)) {
                                setCompress(job.id, "Not smaller — kept original")
                            } else if (isMediaStore) {
                                val outFile = File(result).also { stagedOutput = it }
                                // Not cancellable: the swap and the record of where the video is belong together.
                                val newPath = withContext(NonCancellable) {
                                    Files.replaceFromStaging(context, path, outFile) { moved ->
                                        savedAt = moved
                                        dao.updateFileInfo(job.id, moved, moved.substringAfterLast('/'))
                                    }
                                }
                                if (newPath == null) {
                                    compressFailed(job.id, "Could not replace file", auto)
                                } else {
                                    memory.addCompressed(newPath)
                                    memory.addFinished(fresh.url, newPath)
                                    setCompress(job.id, formatCompressedStatus(beforeBytes, afterBytes))
                                }
                            } else {
                                savedAt = result
                                dao.updateFileInfo(job.id, result, result.substringAfterLast('/').ifBlank { fresh.title })
                                memory.addCompressed(result)
                                memory.addFinished(fresh.url, result)
                                setCompress(job.id, formatCompressedStatus(beforeBytes, afterBytes))
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Throwable) {
                            compressFailed(job.id, formatCompressFailure(e).removePrefix("Failed: "), auto)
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
                    // Only now, so that tapping the notification opens the file that stayed.
                    val path = savedAt
                    if (auto && path != null) {
                        runCatching { Alerts.finished(context, job.id, path.substringAfterLast('/'), path) }
                    }
                    currentCoroutineContext()[Job]?.let { compressJobs.remove(job.id, it) }
                }
            }
            compressJobs[job.id] = task
            task.start()
        }
    }

    private suspend fun compressFailed(jobId: Long, reason: String, auto: Boolean) {
        setCompress(jobId, "Failed: ${reason.take(60)}")
        // The job card shows this message.
        if (auto) dao.updateStatus(jobId, JobStatus.DONE, "Auto-compress failed, kept the original: $reason")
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
            tasks.mutex.withLock {
                // Before the first start, so that no job this process runs is mistaken for an interrupted one.
                if (!recovered) {
                    dao.requeueInterrupted()
                    recovered = true
                }
                val settings = settingsRepository.settings.first()
                val held = settings.wifiOnly && connectivity?.isActiveNetworkMetered == true
                if (held) {
                    for (id in tasks.ids) {
                        tasks.stop(id)
                        YtDlpEngine.cancel(id)
                        dao.updateStatus(id, JobStatus.QUEUED, null)
                    }
                }
                val offline = !online
                val pending = dao.getPendingJobs()
                val startable = if (held) pending else gateTorrents(pending)
                val orderedPending = SiteQueueOps.queueOrder(startable, siteOrder, memory.goFirst.value)
                _heldForWifi.value = held && pending.isNotEmpty()
                val availableSlots = if (held || offline) 0 else (settings.maxConcurrent - tasks.size).coerceAtLeast(0)

                val effectiveSiteConcurrency = if (siteConcurrencySet) siteConcurrency else settings.siteConcurrency
                val effectiveDefaultSiteConcurrent = if (siteConcurrencySet) defaultSiteConcurrent else settings.defaultSiteConcurrent
                val toStart = pickStarts(
                    orderedPending,
                    tasks.ids,
                    availableSlots,
                    siteConcurrency = effectiveSiteConcurrency,
                    defaultSiteConcurrent = effectiveDefaultSiteConcurrent
                )

                for (job in toStart) {
                    dao.updateStatus(job.id, JobStatus.RUNNING, null)
                    tasks.start(job.id) { runJob(job) }
                }

                val compressing = _compressStatus.value.values.any { it in BUSY }
                // Waiting for Underpass is not work: it must not use up the service's background time.
                if (!needsService(startable, tasks.ids, held, offline, compressing, tabWaitExpired)) {
                    runCatching { DownloadService.stop(context) }
                } else {
                    val first = toStart.firstOrNull() ?: pending.firstOrNull()
                    if (first != null) {
                        runCatching {
                            DownloadService.update(
                                context,
                                tasks.size.coerceAtLeast(1),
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
            // Stopped while it waited for its earlier task to end.
            currentCoroutineContext().ensureActive()
            // ... and that earlier task may have saved the file after all.
            if (dao.getById(job.id)?.status == JobStatus.DONE) return
            var streamSize: Long? = null
            var extras = emptyList<Pair<String, Long>>()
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
                JobKind.TORRENT -> {
                    val saved = runTorrent(job)
                    extras = saved.drop(1)
                    streamSize = saved.first().second
                    saved.first().first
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
                        YtDlpEngine.stoppable(kill = { YtDlpEngine.cancel(job.id) }) { stopped ->
                            YtDlpEngine.download(
                                context = context,
                                job = job,
                                stopped = stopped,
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
                    }
                    streamSize = size
                    path
                }
            }
            // The file is saved: record it even if a pause arrived just now, or resuming would fetch a second copy.
            withContext(NonCancellable) {
                tasks.mutex.withLock {
                    recordDone(job, exportedPath, streamSize)
                    for ((path, size) in extras) recordExtra(job, path, size)
                }
            }
        } catch (_: CancellationException) {
            // Pause or cancel already updated status
        } catch (_: TunnelGone) {
            torrentEnded(job.id, "Torrent mode paused: Underpass disconnected")
            record { dao.updateStatus(job.id, JobStatus.QUEUED, "$WAITING_FOR_UNDERPASS: ${Underpass.NOT_CONNECTED}") }
        } catch (e: Throwable) {
            // Pause/cancel kills yt-dlp, which throws its own exception: that is not a failure.
            currentCoroutineContext().ensureActive()
            if (job.kind == JobKind.TORRENT) {
                val reason = (e as? TorrentException)?.message ?: e.message ?: "Download failed"
                record { dao.updateStatus(job.id, JobStatus.FAILED, reason) }
                runCatching { Alerts.failed(context, job.id, job.title, reason) }
                return
            }
            // Interrupted (screen off, network dropped): wait and queue it again instead of failing it.
            Pacing.report(Pacing.hostFor(job.url, job.pageUrl), e.message)
            val tried = retries[job.id] ?: 0
            when (RetryPolicy.next(e, tried, online)) {
                RetryPolicy.Next.WAIT_FOR_NETWORK -> record { dao.updateStatus(job.id, JobStatus.QUEUED, WAITING_FOR_NETWORK) }
                RetryPolicy.Next.RETRY -> {
                    retries[job.id] = tried + 1
                    delay(RetryPolicy.backoffMs(tried + 1))
                    record { dao.updateStatus(job.id, JobStatus.QUEUED, null) }
                }
                RetryPolicy.Next.FAIL -> {
                    retries.remove(job.id)
                    val reason = YtDlpEngine.errorMessage(e.message)
                    record { dao.updateStatus(job.id, JobStatus.FAILED, reason) }
                    runCatching { Alerts.failed(context, job.id, job.title, reason) }
                }
            }
        } finally {
            torrentEnded(job.id)
            currentCoroutineContext()[Job]?.let { tasks.done(job.id, it) }
            pumpQueue()
        }
    }

    /** Returns what was saved, largest file first, as saved path and size. */
    private suspend fun runTorrent(job: DownloadJob): List<Pair<String, Long>> {
        val on = withContext(Dispatchers.IO) { underpass() } as? Underpass.State.On ?: throw TunnelGone()
        StorageHelper.requireDownloadsAccess(context)
        val staging = File(StorageHelper.stagingDir(context), "job_${job.id}")
        // A resumed or earlier task of this job may still be listed: its notice is this one's now.
        if (torrentTasks.isEmpty()) _torrentNotice.value = TorrentNotice("Torrent mode on ✓")
        torrentTasks.add(job.id)
        var written = 0L
        val (name, files) = torrents.download(
            address = on.address,
            magnet = job.url,
            into = staging,
            limit = { SpeedLimit.shared.current },
            alive = { Underpass.ask(context) == on },
        ) { done, total, speed ->
            val now = System.currentTimeMillis()
            if (now - written >= 500L) {
                written = now
                val percent = if (total > 0) done * 100f / total else 0f
                dao.updateProgress(job.id, done, total, percent, speed)
                maybeNotify("Torrent mode on · ${job.title}", percent.toInt())
            }
        }
        // Every byte is here: moving it to Downloads is not to be cut in half.
        return withContext(NonCancellable + Dispatchers.IO) {
            dao.updateFileInfo(job.id, staging.path, name)
            val folder = if (files.size > 1) TorrentEngine.folderName(name) else null
            val saved = files.map { file ->
                val size = file.length()
                StorageHelper.exportToDownloads(context, file, folder, job.categorize) to size
            }.sortedByDescending { it.second }
            staging.deleteRecursively()
            saved
        }
    }

    /** A torrent's other files get entries of their own, so each can be opened, sent and deleted. */
    private suspend fun recordExtra(job: DownloadJob, path: String, size: Long) {
        val name = path.substringAfterLast('/')
        val id = dao.insert(
            job.copy(
                id = 0, title = name, filePath = path, status = JobStatus.DONE, error = null,
                totalBytes = size, downloadedBytes = size, progressPercent = 100f, speedBytesPerSec = 0,
                createdAt = System.currentTimeMillis()
            )
        )
        val mode = settingsRepository.settings.first().compress
        if (DownloadRules.shouldCompressAfterDownload(mode) && VideoCompressor.isVideo(path)) {
            queueCompress(listOfNotNull(dao.getById(id)), mode, auto = true)
        }
    }

    /** Writes how a task ended, unless the job was paused or cancelled meanwhile. */
    private suspend fun record(write: suspend () -> Unit) = tasks.mutex.withLock {
        currentCoroutineContext().ensureActive()
        write()
    }

    private suspend fun recordDone(job: DownloadJob, path: String, streamSize: Long?) {
        retries.remove(job.id)
        Pacing.succeeded(Pacing.hostFor(job.url, job.pageUrl))
        // Removed meanwhile: there is no entry to finish.
        val stored = dao.getById(job.id) ?: return
        val name = path.substringAfterLast('/').ifBlank { job.title }
        dao.updateFileInfo(job.id, path, name)
        // updateProgress only takes a running job.
        dao.updateStatus(job.id, JobStatus.RUNNING, null)
        val size = (streamSize ?: stored.totalBytes.takeIf { it > 0 } ?: job.totalBytes).coerceAtLeast(1L)
        dao.updateProgress(job.id, size, size, 100f, 0L)
        dao.updateStatus(job.id, JobStatus.DONE, null)
        memory.addFinished(job.url, path)
        // Compression runs after the job is done, on the saved file: pausing or a kill cannot cost the download.
        val mode = settingsRepository.settings.first().compress
        if (DownloadRules.shouldCompressAfterDownload(mode) && VideoCompressor.isVideo(path)) {
            queueCompress(listOf(job.copy(filePath = path, title = name, compressPreset = null)), mode, auto = true)
        } else {
            runCatching { Alerts.finished(context, job.id, name, path) }
        }
    }

    private fun maybeNotify(title: String, percent: Int) {
        val now = System.currentTimeMillis()
        if (now - lastNotificationMs >= 750L) {
            lastNotificationMs = now
            runCatching {
                DownloadService.update(context, tasks.size.coerceAtLeast(1), percent, title)
            }
        }
    }

    companion object {
        // Sites refuse a burst of page requests, which is what a big playlist looks like.
        // shortcut: fixed limits for every site; make them settings if one still refuses.
        private val BUSY = setOf("Waiting…", "Compressing…")
        internal const val WAITING_FOR_NETWORK = "Waiting for a connection"
        internal const val WAITING_FOR_UNDERPASS = "Waiting for Underpass"
        private const val TAB_WAIT_MS = 10 * 60_000L
        private val TAB_WAIT_PREFIX = InBrowser.waitingText("")

        /** True when downloads are running and every one of them is only waiting for a Browser tab. */
        internal fun onlyWaitingForTab(jobs: List<DownloadJob>): Boolean {
            val running = jobs.filter { it.status == JobStatus.RUNNING }
            val prefix = TAB_WAIT_PREFIX.trimEnd()
            return running.isNotEmpty() &&
                running.all { it.kind == JobKind.WEBVIEW && it.error?.startsWith(prefix) == true }
        }

        /** Whether the foreground service has work to protect. */
        internal fun needsService(
            pending: List<DownloadJob>,
            active: Set<Long>,
            held: Boolean,
            offline: Boolean,
            compressing: Boolean,
            tabWaitExpired: Boolean
        ): Boolean = when {
            compressing -> true
            // Stay, so the queue can go on when the connection returns.
            offline && !held && pending.isNotEmpty() -> true
            tabWaitExpired -> false
            else -> active.isNotEmpty() || keepServiceFor(pending, held)
        }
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
            JobKind.FILE, JobKind.WEBVIEW, JobKind.TORRENT -> false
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
        if (job.kind == JobKind.TORRENT) "" else normalizeSiteHost(job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url)

    fun siteRank(host: String, siteOrder: List<String>): Int {
        val normalized = normalizeSiteHost(host)
        if (normalized.isEmpty()) return siteOrder.size + UNRANKED_OFFSET
        val idx = siteOrder.indexOfFirst { normalizeSiteHost(it) == normalized }
        return if (idx >= 0) idx else siteOrder.size + UNRANKED_OFFSET
    }

    fun sortBySitePriority(jobs: List<DownloadJob>, siteOrder: List<String>): List<DownloadJob> =
        jobs.sortedWith(compareBy({ siteRank(hostOf(it), siteOrder) }, { it.id }))

    /** The order the queue starts in: those told to go first, then by the sites' order. */
    fun queueOrder(jobs: List<DownloadJob>, siteOrder: List<String>, first: List<Long>): List<DownloadJob> {
        val sites = siteOrder.withIndex().associate { (i, site) -> normalizeSiteHost(site) to i }
        val place = first.withIndex().associate { (i, id) -> id to i }
        return jobs.map { Triple(it, place[it.id] ?: Int.MAX_VALUE, if (sites.isEmpty()) 0 else sites[hostOf(it)] ?: Int.MAX_VALUE) }
            .sortedWith(compareBy({ it.second }, { it.third }, { it.first.id })).map { it.first }
    }
}

/** A short word over the screen about torrent mode; [at] makes a repeated one show again. */
data class TorrentNotice(val text: String, val at: Long = System.nanoTime())

data class BatchItem(
    val url: String,
    val title: String,
    val kind: JobKind,
    val headersJson: String = "{}",
    val maxHeight: Int? = null,
    val pageUrl: String? = null
)
