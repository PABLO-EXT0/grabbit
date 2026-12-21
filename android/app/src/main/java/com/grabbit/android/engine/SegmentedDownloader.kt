package com.grabbit.android.engine

import com.grabbit.android.core.Pacing
import com.grabbit.android.core.InBrowser
import android.content.Context
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Cookies
import com.grabbit.android.core.DirectDiagnostics
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.SegmentEntity
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Response
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.net.URLDecoder
import java.util.concurrent.atomic.AtomicLong

/**
 * Multi-connection segmented HTTP(S) downloader with Room-persisted segment offsets
 * so pause & resume survive app restarts.
 */
object SegmentedDownloader {

    suspend fun download(
        context: Context,
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): String {
        StorageHelper.requireDownloadsAccess(context)
        val workDir = File(StorageHelper.stagingDir(context), "job_${job.id}")
        val host = Pacing.hostFor(job.url, job.pageUrl)
        val start = if (needsFreshLinkAtStart(job, System.currentTimeMillis())) {
            // Lazy link: paced on the page's host like any other page read; on any trouble the queued link is tried as it is.
            Pacing.pass(Pacing.hostFor(job.pageUrl), Pacing.PAGE_GAP_MS)
            val began = System.currentTimeMillis()
            val fresh = try { freshLink(job, httpClient) } catch (e: Exception) { currentCoroutineContext().ensureActive(); null }
            fresh?.let { Pacing.shared.reply(Pacing.hostFor(job.pageUrl) ?: "", System.currentTimeMillis() - began, Pacing.PAGE_GAP_MS) }
            fresh ?: job
        } else job
        val finished = withFreshLink(
            start,
            resolve = { old -> freshLink(old, httpClient) },
            discard = { dao.deleteSegments(job.id); workDir.deleteRecursively() }
        ) { current -> fetch(httpClient, dao, current, workDir, onProgress = onProgress) }
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exported = StorageHelper.exportToDownloads(
            context = context,
            sourceFile = finished,
            subFolder = subFolder,
            categorize = job.categorize
        )
        workDir.deleteRecursively()
        Pacing.succeeded(host)
        return exported
    }

    const val RELINK_TRIES = 2

    /** A queued link older than this is read again from its page before the job starts (signed links expire). */
    const val STALE_LINK_MS = 60_000L

    /**
     * Lazy link: true when the job should read its page for a fresh link before the first byte. Only jobs that
     * remember their page, haven't started yet and have waited in the queue long enough for the link to go stale.
     */
    internal fun needsFreshLinkAtStart(job: DownloadJob, now: Long): Boolean =
        !job.pageUrl.isNullOrBlank() && job.downloadedBytes == 0L && now - job.createdAt >= STALE_LINK_MS &&
            KvsResolver.isVideoUrl(job.pageUrl)

    /** A 429/403/503 answer widens the host's gap (Retry-After honoured); the pacer decides how it is paced. */
    private fun reportPushback(url: String, code: Int, retryAfter: String?) {
        if (code != 429 && code != 403 && code != 503) return
        val host = Pacing.hostFor(url) ?: return
        Pacing.shared.limited(host, retryAfter?.trim()?.toLongOrNull()?.times(1000))
    }

    /**
     * A link that stopped working ("Link expired") is read again from the video page, at most [RELINK_TRIES]
     * times. [resolve] returns the job with a new link, or null when the page has none; a bot check is never retried.
     */
    internal suspend fun <T> withFreshLink(
        job: DownloadJob,
        resolve: suspend (DownloadJob) -> DownloadJob?,
        discard: suspend () -> Unit = {},
        run: suspend (DownloadJob) -> T
    ): T {
        var current = job
        var relinks = 0
        while (true) {
            try {
                return run(current)
            } catch (e: IllegalStateException) {
                currentCoroutineContext().ensureActive()
                if (relinks >= RELINK_TRIES || job.pageUrl.isNullOrBlank() || e.message != KvsResolver.LINK_EXPIRED) throw e
                relinks++
                current = resolve(current) ?: throw e
                discard()  // the partial file belongs to the old link
            }
        }
    }

    /** The page's current link for [job], read with the in-app browser's session if the job came from there. */
    private suspend fun freshLink(job: DownloadJob, httpClient: OkHttpClient): DownloadJob? = withContext(Dispatchers.IO) {
        val page = job.pageUrl ?: return@withContext null
        val headers = parseHeaders(job.headersJson)
        val cookie = Cookies.forUrl(page, useWebView = BrowserSession.HEADER in headers)
        val resolved = try {
            KvsResolver.resolveWithCookies(page, cookie, headers["User-Agent"], httpClient)
        } catch (e: KvsResolver.NoVideoException) {
            return@withContext null
        }  // a ChallengeException passes up: the bot check is reported, not solved
        KvsResolver.pick(resolved.variants, job.maxHeight)?.let { job.copy(url = it.url) }
    }

    /** Downloads job.url into workDir and returns the file only if every byte arrived. */
    internal suspend fun fetch(
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        workDir: File,
        cookieFor: (String) -> String? = { Cookies.forUrl(it) },
        forceSingle: Boolean = false,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): File {
        val net = Net(httpClient, job.url, cookieFor)
        // identity: transparent gzip would make Content-Length and byte offsets meaningless.
        val headers = parseHeaders(job.headersJson)
            .filterKeys { !it.equals("Range", true) && it != BrowserSession.HEADER } +
            ("Accept-Encoding" to "identity")
        val urlName = job.url.substringBefore('#').substringBefore('?').substringAfterLast('/')
        if (forceSingle || isPlayerSigned(job.url)) return fetchSingle(net, dao, job, headers, workDir, urlName, onProgress)
        val probe = probeUrl(net, job.url, headers)
        val expectsFile = urlName.substringAfterLast('.', "").lowercase() !in setOf("html", "htm", "php")
        check(!(expectsFile && probe.contentType == "text/html" && probe.fileName == null)) {
            Cookies.withSignInHint("The server sent a web page instead of the file (expired link, or the site needs a sign-in).", job.url)
        }

        workDir.mkdirs()
        // A fixed temp name, so a resume finds it even if the server names the file differently now.
        val tempFile = File(workDir, "download.part")
        var ranged = probe.supportsRanges && probe.totalBytes > 0

        var segments = dao.getSegments(job.id)
        val usable = ranged && tempFile.length() == probe.totalBytes && coversFile(segments, probe.totalBytes)
        if (!usable) {
            dao.deleteSegments(job.id)
            tempFile.delete()
            val count = if (ranged && probe.totalBytes > 256 * 1024) job.segments.coerceIn(1, 16) else 1
            segments = buildSegments(job.id, probe.totalBytes, count)
            dao.insertSegments(segments)
        }

        try {
            transfer(net, dao, job, headers, tempFile, segments, probe.totalBytes, ranged, onProgress)
        } catch (_: ConnectionRefused) {
            // Some signed links allow one connection only: redo it on a single ranged connection.
            dao.deleteSegments(job.id)
            tempFile.delete()
            segments = buildSegments(job.id, probe.totalBytes, 1)
            dao.insertSegments(segments)
            transfer(net, dao, job, headers, tempFile, segments, probe.totalBytes, ranged, onProgress)
        } catch (_: RangeIgnored) {
            // The server advertised ranges but answered with the whole file: start over on one connection.
            ranged = false
            dao.deleteSegments(job.id)
            tempFile.delete()
            segments = buildSegments(job.id, probe.totalBytes, 1)
            dao.insertSegments(segments)
            transfer(net, dao, job, headers, tempFile, segments, probe.totalBytes, ranged, onProgress)
        }
        check(tempFile.length() > 0) { "The server sent an empty file." }

        val finalFile = File(workDir, fileName(job, probe, urlName))
        finalFile.delete()
        check(tempFile.renameTo(finalFile)) { "Could not rename the downloaded file." }
        return finalFile
    }

    private fun fileName(job: DownloadJob, probe: ProbeResult, urlName: String): String {
        probe.fileName?.let { return Categories.safeFileName(it) }
        val urlExt = urlName.substringAfterLast('.', "").lowercase()
            .takeIf { Categories.categoryForFile("x.$it") != "Other" || it == "apk" }
        val ext = urlExt ?: TYPE_EXTS[probe.contentType]
        val title = YtDlpEngine.chosenTitle(job)
        return when {
            title != null && ext != null -> Categories.withExtension(title, ext)
            ext != null -> Categories.withExtension(urlName.ifBlank { "download" }, ext)
            else -> Categories.safeFileName(title ?: urlName)
        }
    }

    /** A byte range being downloaded. [stop] shrinks when a finished connection takes over its tail. */
    private class LiveSegment(val idx: Int, val start: Long, stopAt: Long?, doneAt: Long) {
        @Volatile var stop: Long? = stopAt   // exclusive; null if the size is unknown
        @Volatile var done: Long = doneAt    // bytes that reached the file, from [start]

        /** Bytes still owed to this range (0 when the size is unknown). */
        fun unfinished(): Long = stop?.let { (it - start - done).coerceAtLeast(0L) } ?: 0L
        fun complete(): Boolean = stop?.let { done >= it - start } ?: false
        fun entity(jobId: Long) = SegmentEntity(jobId, idx, start, stop, done)
    }

    private suspend fun transfer(
        net: Net,
        dao: JobDao,
        job: DownloadJob,
        headers: Map<String, String>,
        tempFile: File,
        segments: List<SegmentEntity>,
        totalBytes: Long,
        ranged: Boolean,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ) {
        if (totalBytes > 0) RandomAccessFile(tempFile, "rw").use { it.setLength(totalBytes) }
        val totalDone = AtomicLong(segments.sumOf { it.doneBytes })
        val startTimeMs = System.currentTimeMillis()
        val initialBytes = totalDone.get()
        // Guards the range list, every range's stop, and every file write, so a takeover never overlaps a write.
        val lock = Mutex()
        val live = segments.mapTo(mutableListOf()) { LiveSegment(it.idx, it.startByte, it.stopByte, it.doneBytes) }

        coroutineScope {
            live.toList().map { first ->
                async(Dispatchers.IO) {
                    var seg: LiveSegment? = first
                    while (seg != null) {
                        val current: LiveSegment = seg
                        var attempt = 0
                        while (!current.complete()) {
                            try {
                                downloadSegment(net, job.url, headers, tempFile, current, lock, ranged, segments.size) { delta, segDone ->
                                    val nowDone = totalDone.addAndGet(delta)
                                    dao.updateSegmentDone(job.id, current.idx, segDone)
                                    val elapsedSec = ((System.currentTimeMillis() - startTimeMs) / 1000.0).coerceAtLeast(0.25)
                                    val speed = ((nowDone - initialBytes) / elapsedSec).toLong().coerceAtLeast(0L)
                                    val pct = if (totalBytes > 0) nowDone * 100f / totalBytes else 0f
                                    onProgress(nowDone, totalBytes, pct.coerceIn(0f, 100f), speed)
                                }
                                if (current.stop == null) break
                                if (!current.complete()) {
                                    throw IOException("Connection closed early (${current.done} of ${current.stop!! - current.start} bytes)")
                                }
                            } catch (e: IOException) {
                                if (!ranged || ++attempt >= MAX_ATTEMPTS) throw e
                                delay(500L * attempt)
                            }
                        }
                        // A finished connection takes over part of the slowest remaining range, if there is one.
                        seg = if (ranged) steal(lock, live, job.id, dao) else null
                    }
                }
            }.awaitAll()
        }
    }

    /**
     * Cuts the second half of the unfinished part of the slowest range into a new range, which the caller downloads.
     * The victim keeps the first half. Both rows are saved together, so a restart resumes every byte exactly once.
     */
    private suspend fun steal(lock: Mutex, live: MutableList<LiveSegment>, jobId: Long, dao: JobDao): LiveSegment? =
        lock.withLock {
            val victim = live.maxByOrNull { it.unfinished() } ?: return@withLock null
            val stop = victim.stop ?: return@withLock null
            val split = stealSplit(stop, victim.start + victim.done) ?: return@withLock null
            val stolen = LiveSegment(live.maxOf { it.idx } + 1, split, stop, 0L)
            victim.stop = split
            live.add(stolen)
            dao.insertSegments(listOf(victim.entity(jobId), stolen.entity(jobId)))
            stolen
        }

    private suspend fun downloadSegment(
        net: Net,
        url: String,
        headers: Map<String, String>,
        tempFile: File,
        segment: LiveSegment,
        lock: Mutex,
        ranged: Boolean,
        segmentCount: Int,
        onBytes: suspend (delta: Long, segTotalDone: Long) -> Unit
    ) {
        val offset = if (ranged) segment.start + segment.done else 0L
        val stopAtOpen = segment.stop
        val range = if (ranged) "bytes=$offset-${stopAtOpen!! - 1}" else null

        net.open("GET", url, headers, range).use { opened ->
            val response = opened.response
            if (!response.isSuccessful) {
                // Overload answers are worth another try.
                reportPushback(url, response.code, response.header("Retry-After"))
                if (response.code == 429 || response.code >= 500) throw IOException("HTTP ${response.code} ${response.message}${InBrowser.retryAfterSuffix(response.header("Retry-After"))}".trim())
                opened.recordFailure()
                // Several connections at once can be what the server refuses; one connection is tried next.
                if (response.code == 403 && segmentCount > 1) throw ConnectionRefused()
                error(refusal(response.code))
            }
            if (ranged) {
                val wholeFile = segment.start == 0L && offset == 0L &&
                    response.body?.contentLength() == stopAtOpen
                if (response.code != 206 && !wholeFile) throw RangeIgnored()
                if (response.code == 206 && response.header("Content-Range")?.startsWith("bytes $offset-") != true) {
                    throw RangeIgnored()
                }
            }
            val stream = (response.body ?: throw IOException("Empty HTTP response body")).byteStream()
            val buffer = ByteArray(128 * 1024)
            var pendingDelta = 0L
            var lastReportMs = System.currentTimeMillis()

            RandomAccessFile(tempFile, "rw").use { raf ->
                raf.seek(offset)
                try {
                    while (!segment.complete()) {
                        currentCoroutineContext().ensureActive()
                        // Never read past the range's current end, which another connection may have cut short.
                        val want = segment.stop?.let { minOf(buffer.size.toLong(), it - segment.start - segment.done).toInt() } ?: buffer.size
                        if (want <= 0) break
                        val read = stream.read(buffer, 0, want)
                        if (read == -1) break
                        val wrote = lock.withLock {
                            // The end may have moved while this chunk was on the wire: write only what is still ours.
                            val fit = segment.stop?.let { minOf(read.toLong(), it - segment.start - segment.done).toInt() } ?: read
                            if (fit > 0) {
                                raf.write(buffer, 0, fit)
                                segment.done += fit
                            }
                            fit
                        }
                        pendingDelta += wrote

                        val now = System.currentTimeMillis()
                        if (now - lastReportMs >= 250L) {
                            onBytes(pendingDelta, segment.done)
                            pendingDelta = 0L
                            lastReportMs = now
                        }
                        if (wrote < read) break
                    }
                } finally {
                    // Record what reached disk even when the connection drops, so the retry resumes there.
                    if (pendingDelta > 0L) withContext(NonCancellable) { onBytes(pendingDelta, segment.done) }
                }
            }
        }
    }

    /** Media links the page's own player signed (KVS style): one connection, ranged GET only, no HEAD. */
    internal fun isPlayerSigned(url: String): Boolean {
        val path = url.substringAfter("://", url).substringBefore('?').substringAfter('/', "")
        return "/get_video/" in "/$path" || "/get_file/" in "/$path"
    }

    internal fun refusal(code: Int): String =
        if (code == 410) KvsResolver.LINK_EXPIRED else "Server refused the download (HTTP $code)"

    /** An open answer plus what was sent; [close] releases the connection. */
    internal class Opened(
        val response: Response, val method: String, val finalUrl: String,
        val sent: DirectDiagnostics.Sent, val hosts: List<String>
    ) : java.io.Closeable {
        fun recordFailure() = DirectDiagnostics.recordFailure(
            method, response.code, finalUrl, sent, response.header("Content-Type"), response.header("Server"), hosts
        )
        override fun close() = response.close()
    }

    /**
     * Requests with redirects followed by hand, so every hop keeps the Referer and User-Agent, the job's
     * cookies go only to the link's own site, and another site gets only its own browser cookies.
     */
    internal class Net(
        client: OkHttpClient,
        private val origin: String,
        private val cookieFor: (String) -> String?,
        private val savedFor: (String) -> String? = { Cookies.saved(it) },
    ) {
        private val plain = client.newBuilder().followRedirects(false).followSslRedirects(false).build()

        fun open(method: String, url: String, headers: Map<String, String>, range: String?): Opened {
            var current = url
            val hosts = mutableListOf<String>()
            for (hop in 0..MAX_HOPS) {
                val http = current.toHttpUrlOrNull() ?: throw IOException("Bad redirect address")
                val b = Request.Builder().url(http).method(method, null)
                var cookie = false
                var referer = false
                var ua = false
                for ((k, v) in headers) {
                    when {
                        k.equals("Cookie", true) -> if (KvsPage.sharesSite(current, origin)) { b.header(k, v); cookie = true }
                        else -> {
                            b.header(k, v)
                            if (k.equals("Referer", true)) referer = true
                            if (k.equals("User-Agent", true)) ua = true
                        }
                    }
                }
                if (!cookie) {
                    // Saved sign-in cookies go to their own host on any hop; the browser's only after a redirect.
                    val extra = if (hop > 0 && referer) cookieFor(current) else savedFor(current)
                    extra?.takeIf { it.isNotBlank() }?.let { b.header("Cookie", it); cookie = true }
                }
                if (headers.keys.none { it.equals("Accept", true) }) b.header("Accept", "*/*")
                if (range != null) b.header("Range", range)
                val response = plain.newCall(b.build()).execute()
                hosts.add(http.host)
                val location = response.header("Location")
                if (response.code in REDIRECTS && location != null && hop < MAX_HOPS) {
                    response.close()
                    current = http.resolve(location)?.toString() ?: throw IOException("Bad redirect address")
                    continue
                }
                return Opened(response, method, current, DirectDiagnostics.Sent(referer, cookie, ua), hosts)
            }
            throw IOException("Too many redirects")
        }
    }

    /**
     * Player-signed links: no HEAD, one ranged GET (`bytes=N-`) whose answer is also the download, resumed
     * with the same URL. 410 means the link is gone; a refused ranged GET with every header is treated alike.
     */
    private suspend fun fetchSingle(
        net: Net,
        dao: JobDao,
        job: DownloadJob,
        headers: Map<String, String>,
        workDir: File,
        urlName: String,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): File {
        workDir.mkdirs()
        val tempFile = File(workDir, "download.part")
        val saved = dao.getSegments(job.id).singleOrNull()
        var offset = if (saved != null && saved.doneBytes > 0 && tempFile.length() >= saved.doneBytes) saved.doneBytes else 0L
        if (offset == 0L) tempFile.delete()
        var probe = ProbeResult(-1L, false, null)
        var attempt = 0
        val startMs = System.currentTimeMillis()
        val initial = offset
        var total = -1L
        while (true) {
            currentCoroutineContext().ensureActive()
            try {
                net.open("GET", job.url, headers, "bytes=$offset-").use { opened ->
                    val resp = opened.response
                    if (!resp.isSuccessful) {
                        reportPushback(job.url, resp.code, resp.header("Retry-After"))
                        if (resp.code == 429 || resp.code >= 500) throw IOException("HTTP ${resp.code}${InBrowser.retryAfterSuffix(resp.header("Retry-After"))}")
                        opened.recordFailure()
                        // 403 after a ranged GET with Referer, cookies and user agent: the signed link is spent.
                        error(if (resp.code == 403) KvsResolver.LINK_EXPIRED else refusal(resp.code))
                    }
                    val type = mediaType(resp)
                    if (type == "text/html") {
                        opened.recordFailure()
                        error(Cookies.withSignInHint("The server sent a web page instead of the file (expired link, or the site needs a sign-in).", job.url))
                    }
                    if (resp.code == 206) {
                        val cr = resp.header("Content-Range").orEmpty()
                        if (!cr.startsWith("bytes $offset-")) throw IOException("Unexpected byte range from the server")
                        total = cr.substringAfterLast('/').toLongOrNull() ?: -1L
                    } else {
                        // The whole file came back: start from the top.
                        offset = 0L
                        total = resp.body?.contentLength()?.takeIf { it > 0 } ?: -1L
                    }
                    probe = ProbeResult(total, true, parseContentDisposition(resp.header("Content-Disposition")), type)
                    dao.deleteSegments(job.id)
                    dao.insertSegments(listOf(SegmentEntity(jobId = job.id, idx = 0, startByte = 0L, stopByte = total.takeIf { it > 0 }, doneBytes = offset)))
                    val stream = (resp.body ?: throw IOException("Empty HTTP response body")).byteStream()
                    val buffer = ByteArray(128 * 1024)
                    var lastMs = 0L
                    RandomAccessFile(tempFile, "rw").use { raf ->
                        if (offset == 0L) raf.setLength(0)
                        raf.seek(offset)
                        try {
                            while (true) {
                                currentCoroutineContext().ensureActive()
                                val read = stream.read(buffer)
                                if (read == -1) break
                                raf.write(buffer, 0, read)
                                offset += read
                                val now = System.currentTimeMillis()
                                if (now - lastMs >= 250L) {
                                    lastMs = now
                                    dao.updateSegmentDone(job.id, 0, offset)
                                    val sec = ((now - startMs) / 1000.0).coerceAtLeast(0.25)
                                    val pct = if (total > 0) offset * 100f / total else 0f
                                    onProgress(offset, total, pct.coerceIn(0f, 100f), ((offset - initial) / sec).toLong().coerceAtLeast(0L))
                                }
                            }
                        } finally {
                            withContext(NonCancellable) { dao.updateSegmentDone(job.id, 0, offset) }
                        }
                    }
                }
                if (total > 0 && offset < total) throw IOException("Connection closed early ($offset of $total bytes)")
                break
            } catch (e: IOException) {
                if (++attempt >= MAX_ATTEMPTS) throw e
                delay(500L * attempt)
            }
        }
        check(tempFile.length() > 0) { "The server sent an empty file." }
        val finalFile = File(workDir, fileName(job, probe, urlName))
        finalFile.delete()
        check(tempFile.renameTo(finalFile)) { "Could not rename the downloaded file." }
        return finalFile
    }

    private class ConnectionRefused : Exception("The server refused parallel connections.")

    private class RangeIgnored : Exception("The server ignored the byte range request.")

    private const val MAX_ATTEMPTS = 4
    private const val MAX_HOPS = 8
    private val REDIRECTS = setOf(301, 302, 303, 307, 308)

    private val TYPE_EXTS = mapOf(
        "video/mp4" to "mp4", "video/webm" to "webm", "video/x-matroska" to "mkv", "video/quicktime" to "mov",
        "video/mp2t" to "ts", "audio/mpeg" to "mp3", "audio/mp4" to "m4a", "audio/aac" to "aac",
        "audio/ogg" to "ogg", "application/pdf" to "pdf", "application/zip" to "zip"
    )

    /** The smallest range a takeover may create, in bytes (same as the desktop engine). */
    internal const val MIN_SEGMENT = 64L * 1024

    /**
     * Where a takeover splits a range ending at [stop] whose bytes up to [claimedEnd] are already taken:
     * the second half of what is left, or null when that half is smaller than [MIN_SEGMENT].
     */
    internal fun stealSplit(stop: Long, claimedEnd: Long): Long? {
        val half = (stop - claimedEnd) / 2
        return if (half < MIN_SEGMENT) null else stop - half
    }

    /** True when the saved ranges are contiguous from byte 0 and end at [total], in any order of idx. */
    internal fun coversFile(segments: List<SegmentEntity>, total: Long): Boolean {
        if (segments.isEmpty()) return false
        var at = 0L
        for (s in segments.sortedBy { it.startByte }) {
            val stop = s.stopByte ?: return false
            if (s.startByte != at) return false
            at = stop
        }
        return at == total
    }

    private fun buildSegments(jobId: Long, totalBytes: Long, count: Int): List<SegmentEntity> {
        if (totalBytes <= 0 || count <= 1) {
            return listOf(
                SegmentEntity(
                    jobId = jobId,
                    idx = 0,
                    startByte = 0L,
                    stopByte = if (totalBytes > 0) totalBytes else null,
                    doneBytes = 0L
                )
            )
        }
        val chunk = totalBytes / count
        return (0 until count).map { i ->
            val start = i * chunk
            val stop = if (i == count - 1) totalBytes else (i + 1) * chunk
            SegmentEntity(jobId = jobId, idx = i, startByte = start, stopByte = stop, doneBytes = 0L)
        }
    }

    private data class ProbeResult(
        val totalBytes: Long,
        val supportsRanges: Boolean,
        val fileName: String?,
        val contentType: String? = null
    )

    private fun probeUrl(
        net: Net,
        url: String,
        headers: Map<String, String>
    ): ProbeResult {
        // A refused or failed HEAD is never fatal: the ranged GET below decides.
        runCatching {
            net.open("HEAD", url, headers, null).use { opened ->
                val resp = opened.response
                if (resp.isSuccessful) {
                    val len = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                    val ranges = resp.header("Accept-Ranges")?.equals("bytes", true) == true
                    val dispName = parseContentDisposition(resp.header("Content-Disposition"))
                    if (len > 0 && ranges) {
                        return ProbeResult(len, true, dispName, mediaType(resp))
                    }
                }
            }
        }

        // Fallback: some CDNs block HEAD or omit Accept-Ranges; probe with a 1-byte Range GET
        runCatching {
            net.open("GET", url, headers, "bytes=0-0").use { opened ->
                val resp = opened.response
                val dispName = parseContentDisposition(resp.header("Content-Disposition"))
                if (resp.code == 206) {
                    val contentRange = resp.header("Content-Range")
                    val total = contentRange?.substringAfterLast('/')?.toLongOrNull() ?: -1L
                    return ProbeResult(total, true, dispName, mediaType(resp))
                }
                if (resp.isSuccessful) {
                    val len = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                    return ProbeResult(len, false, dispName, mediaType(resp))
                }
            }
        }

        return ProbeResult(-1L, false, null)
    }

    private fun mediaType(resp: Response): String? =
        resp.header("Content-Type")?.substringBefore(';')?.trim()?.lowercase()

    private fun parseContentDisposition(header: String?): String? {
        if (header.isNullOrBlank()) return null
        val match = Regex("filename\\*?=(?:UTF-8''|\"?)([^\";]+)\"?", RegexOption.IGNORE_CASE)
            .find(header)
        val name = match?.groupValues?.getOrNull(1)?.trim() ?: return null
        return if ("filename*" in header.lowercase()) runCatching { URLDecoder.decode(name.replace("+", "%2B"), "UTF-8") }.getOrDefault(name) else name
    }

    private fun parseHeaders(jsonStr: String): Map<String, String> {
        return runCatching {
            val obj = JSONObject(jsonStr)
            buildMap {
                for (key in obj.keys()) {
                    val v = obj.optString(key, "")
                    if (v.isNotBlank()) put(key, v)
                }
            }
        }.getOrDefault(emptyMap())
    }
}
