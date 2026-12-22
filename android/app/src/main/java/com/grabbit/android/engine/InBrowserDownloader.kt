package com.grabbit.android.engine

import java.io.IOException
import android.content.Context
import com.grabbit.android.core.Pacing
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.Categories
import com.grabbit.android.core.DirectDiagnostics
import com.grabbit.android.core.InBrowser
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.StorageCapture
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import org.json.JSONObject
import java.io.File
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap

/** The Browser tab's WebView as the downloader sees it. [topUrl] is the top frame's address. */
interface BrowserHandle {
    val alive: Boolean
    fun topUrl(): String?
    /** Runs [js] in the top frame and returns its (JSON-encoded) result. */
    suspend fun eval(js: String): String?
    /** Keeps the page's JS running while the activity is paused or the screen is off. */
    fun keepRunning() {}
}

/**
 * Runs jobs inside the Browser tab's WebView: the page fetches the video itself (its own cookies, TLS and
 * headers) and hands the bytes over in acked chunks. Jobs run in parallel (only the link capture is one at a time); a job waits while no tab on its site exists.
 */
object InBrowserDownloader {
    private val handles = java.util.concurrent.CopyOnWriteArrayList<BrowserHandle>()
    private val sessions = ConcurrentHashMap<Long, InBrowser.Session>()
    private val resolvers = ConcurrentHashMap<Long, InBrowser.Resolver>()
    /**
     * Held only while one job resolves its link and captures the storage URL (the capture is a single global slot,
     * and a rate-limit backoff holds it so no new job starts on a limited site). The download itself runs unlocked,
     * so several jobs transfer at once.
     */
    private val one = Mutex()
    private val random = SecureRandom()
    private val ackScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    /** How long the page may take to find the fresh /get_video/ link. */
    internal const val RESOLVE_TIMEOUT_MS = 30_000L

    fun register(handle: BrowserHandle) { handles.addIfAbsent(handle) }
    fun unregister(handle: BrowserHandle) { handles.remove(handle) }

    private val running = java.util.concurrent.atomic.AtomicInteger(0)
    /** True while any in-browser job is resolving or transferring. */
    fun isActive(): Boolean = running.get() > 0

    /** Called from the Activity lifecycle: stops Android from freezing the WebView's timers mid-download. */
    fun keepAwake() { if (isActive()) handles.forEach { it.keepRunning() } }

    internal fun handleFor(pageUrl: String?): BrowserHandle? =
        handles.lastOrNull { it.alive && KvsPage.sameHost(it.topUrl(), pageUrl) }

    // ---- called by the page through the bridge (JavaBridge thread) ----

    fun onBegin(jobId: Long, nonce: String?, url: String?, status: Int, total: Long, offset: Long): String =
        sessions[jobId]?.begin(jobId, nonce, url, total, offset) ?: "reject"

    fun onChunk(jobId: Long, nonce: String?, offset: Long, b64: String?, total: Long, done: Boolean, ackId: Int) {
        val s = sessions[jobId] ?: return
        if (!s.authorized(jobId, nonce)) return // not our page: no ack, nothing to learn
        val r = s.acceptBase64(jobId, nonce, offset, b64, total, done)
        if (r != InBrowser.Accept.OK) DirectDiagnostics.recordInBrowser(jobId, "chunk-rejected ${r.name}", null, 0, s.expected, s.chunks)
        s.ack(ackId, r == InBrowser.Accept.OK)
    }

    fun onStage(jobId: Long, nonce: String?, stage: String?) {
        val r = resolvers[jobId]
        val s = sessions[jobId]
        val ok = (r?.noteStage(jobId, nonce, stage) ?: false) || (s?.noteStage(jobId, nonce, stage) ?: false)
        if (ok) DirectDiagnostics.recordInBrowser(jobId, "page-stage ${stage.orEmpty().take(40)}")
    }

    fun onResolved(jobId: Long, nonce: String?, url: String?, error: String?) {
        resolvers[jobId]?.resolved(jobId, nonce, url, error)
    }

    /** Every request the WebView reports (intercepted, failed, HTTP error): feeds the storage-link capture. Never alters it. */
    fun onRequestSeen(url: String?) {
        if (StorageCapture.onRequest(url)) {
            DirectDiagnostics.recordInBrowser(0, "captured-request", url)
        }
    }

    fun onEnd(jobId: Long, nonce: String?, status: Int, stage: String?, error: String?, chunks: Int, bytes: Long) {
        sessions[jobId]?.end(jobId, nonce, status, stage.orEmpty().take(20), error.orEmpty().take(200), chunks, bytes)
    }

    // ---- the job ----

    suspend fun download(
        context: Context,
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): String {
        StorageHelper.requireDownloadsAccess(context)
        val pageUrl = job.pageUrl ?: error("This download has no video page to open.")
        val workDir = File(StorageHelper.stagingDir(context), "job_${job.id}")
        running.incrementAndGet()
        // Finished earlier but not saved to Downloads: only the saving is left.
        val finished = SegmentedDownloader.finishedFile(workDir) ?: try {
            coroutineScope {
                // Re-assert every few seconds: the OS can re-throttle the WebView after a lock or doze.
                val ticker = launch { while (true) { keepAwake(); delay(5_000) } }
                try { fetch(httpClient, dao, job, pageUrl, workDir, onProgress = onProgress) } finally { ticker.cancel() }
            }
        } finally { running.decrementAndGet() }
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exported = StorageHelper.exportToDownloads(context, finished, subFolder, job.categorize)
        workDir.deleteRecursively()
        return exported
    }

    internal suspend fun fetch(
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        pageUrl: String,
        workDir: File,
        cookieFor: (String) -> String? = { runCatching { android.webkit.CookieManager.getInstance().getCookie(it) }.getOrNull() },
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): File {
        workDir.mkdirs()
        val part = File(workDir, "download.part")
        val host = BrowserCompat.hostOf(pageUrl)
        var waiting = false
        var attempts = 0
        var backoff = 2_000L
        var storageTried = false
        var storageLimited = 0
        // Starts are spaced per host (jittered, wider after a 429/403): a playlist must not look like a burst.
        Pacing.pass(host, InBrowser.START_GAP_MS)
        DirectDiagnostics.recordInBrowser(job.id, "start")
        while (true) {
            currentCoroutineContext().ensureActive()
            val handle = handleFor(pageUrl)
            if (handle == null || !ready(handle)) {
                if (!waiting) {
                    waiting = true
                    dao.updateStatus(job.id, JobStatus.RUNNING, InBrowser.waitingText(host))
                }
                delay(1000)
                continue
            }
            if (waiting) {
                waiting = false
                dao.updateStatus(job.id, JobStatus.RUNNING, null)
            }
            if (!storageTried) {
                // Primary path: let the browser follow /get_video/, take the storage link it lands on, download that here.
                when (val r = viaStorage(handle, httpClient, dao, job, pageUrl, workDir, cookieFor, onProgress)) {
                    is Storage.Done -> { Pacing.succeeded(host, InBrowser.START_GAP_MS); return r.file }
                    is Storage.RateLimited -> {
                        val wait = InBrowser.rateWaitMs(storageLimited++, r.error)
                        Pacing.report(host, r.error ?: "HTTP 429", InBrowser.START_GAP_MS)
                        DirectDiagnostics.recordInBrowser(job.id, "rate-limited", null, 0, 0, 0, "storage, waiting ${wait / 1000} s")
                        dao.updateStatus(job.id, JobStatus.RUNNING, InBrowser.RATE_LIMIT_TEXT)
                        delay(wait)
                        dao.updateStatus(job.id, JobStatus.RUNNING, null)
                        if (storageLimited > InBrowser.RATE_MAX_TRIES) error("The site kept rate-limiting this download.")
                        continue
                    }
                    Storage.Interrupted -> {
                        if (++attempts > MAX_INTERRUPTS) error("The Browser tab kept interrupting the download.")
                        delay(backoff)
                        backoff = (backoff * 2).coerceAtMost(30_000L)
                        continue
                    }
                    is Storage.Fallback -> {
                        storageTried = true
                        DirectDiagnostics.recordInBrowser(job.id, "fallback-in-page", null, 0, 0, 0, r.reason)
                    }
                }
            }
            val outcome = runOnce(handle, dao, job, pageUrl, part, onProgress)
            if (outcome == null) { // the tab went away or went quiet: wait for it and resume from the .part size
                if (++attempts > MAX_INTERRUPTS) error("The Browser tab kept interrupting the download.")
                delay(backoff)
                backoff = (backoff * 2).coerceAtMost(30_000L)
                continue
            }
            if (outcome.ok) break
            val message = InBrowser.failureText(outcome.status, outcome.stage, outcome.error)
            if (outcome.status == 403) {
                DirectDiagnostics.recordFailure(
                    "webview-fetch", 403, sessions[job.id]?.freshUrl ?: pageUrl,
                    DirectDiagnostics.Sent(referer = true, cookie = true, userAgent = true), null, null, emptyList()
                )
            }
            DirectDiagnostics.recordInBrowser(job.id, "failed", sessions[job.id]?.freshUrl, outcome.status, part.length(), outcome.chunks, outcome.error)
            error(message)
        }
        check(part.length() > 0) { "The server sent an empty file." }
        val ext = if (job.title.substringAfterLast('.', "").equals("webm", true)) "webm" else "mp4"
        val named = File(workDir, Categories.withExtension(Categories.safeFileName(job.title.ifBlank { "video" }, "video"), ext))
        named.delete()
        check(part.renameTo(named)) { "Could not rename the downloaded file." }
        DirectDiagnostics.recordInBrowser(job.id, "done", null, 206, named.length(), 0)
        return named
    }

    private sealed class Storage {
        class Done(val file: File) : Storage()
        class Fallback(val reason: String) : Storage()
        object Interrupted : Storage()
        class RateLimited(val error: String?) : Storage()
    }

    private fun newNonce() = ByteArray(16).also { random.nextBytes(it) }.joinToString("") { "%02x".format(it) }

    /** The page's own UA as a plain string (JSON-decoded), or null. */
    private fun unquote(js: String?): String? =
        js?.trim()?.takeIf { it.length >= 2 && it.startsWith('"') && it.endsWith('"') }
            ?.let { runCatching { JSONObject("{\"v\":$it}").getString("v") }.getOrNull() }

    /**
     * The /get_video/ path. 1) the page finds the fresh signed link, 2) a hidden muted <video> makes the browser
     * request it, 3) the storage URL it is redirected to is captured from the WebView's request callbacks,
     * 4) OkHttp downloads that URL (one ranged GET, Referer = the video page, the WebView's UA and cookies).
     * Fallback = the in-page chunked fetch: only when the storage link could not be captured or answered 403.
     */
    private suspend fun viaStorage(
        handle: BrowserHandle,
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        pageUrl: String,
        workDir: File,
        cookieFor: (String) -> String?,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): Storage {
        val nonce = newNonce()
        var resolver = InBrowser.Resolver(job.id, nonce, pageUrl, handle::topUrl)
        resolvers[job.id] = resolver
        var capture: StorageCapture.Capture? = null
        one.lock()
        var locked = true
        fun release() { if (locked) { locked = false; one.unlock() } }
        try {
            val opts = JSONObject().put("jobId", job.id).put("nonce", nonce).put("pageUrl", pageUrl).put("maxHeight", job.maxHeight ?: 0)
            var rateTries = 0
            var answer: InBrowser.Resolver.Answer?
            while (true) {
                DirectDiagnostics.recordInBrowser(job.id, "resolve-start")
                if (handle.eval("(window.__grabbitDl.resolve($opts))")?.trim() != "true") {
                    return Storage.Fallback("the page could not start resolving")
                }
                answer = withTimeoutOrNull(RESOLVE_TIMEOUT_MS) {
                    while (!resolver.result.isCompleted) {
                        if (!handle.alive || !KvsPage.sameHost(handle.topUrl(), pageUrl)) return@withTimeoutOrNull null
                        delay(100)
                    }
                    resolver.result.await()
                }
                // The site is rate-limiting (403/429/bot check): wait and ask again, never solve or get around it.
                if (answer != null && answer.url == null && InBrowser.isRateLimited(answer.error) && rateTries < InBrowser.RATE_MAX_TRIES) {
                    val wait = InBrowser.rateWaitMs(rateTries++, answer.error)
                    Pacing.report(BrowserCompat.hostOf(pageUrl), answer.error, InBrowser.START_GAP_MS)
                    DirectDiagnostics.recordInBrowser(job.id, "rate-limited", null, 0, 0, 0, "try $rateTries, waiting ${wait / 1000} s")
                    dao.updateStatus(job.id, JobStatus.RUNNING, InBrowser.RATE_LIMIT_TEXT)
                    // The capture lock stays held: no new job starts resolving while the site is rate-limiting.
                    delay(wait)
                    dao.updateStatus(job.id, JobStatus.RUNNING, null)
                    resolvers.remove(job.id, resolver)
                    resolver = InBrowser.Resolver(job.id, nonce, pageUrl, handle::topUrl)
                    resolvers[job.id] = resolver
                    continue
                }
                break
            }
            if (answer == null) {
                if (!handle.alive || !KvsPage.sameHost(handle.topUrl(), pageUrl)) {
                    DirectDiagnostics.recordInBrowser(job.id, "interrupted", null, 0, 0, 0, "tab gone or left the site")
                    return Storage.Interrupted
                }
                val why = "The page did not find the video link within ${RESOLVE_TIMEOUT_MS / 1000} s (" +
                    (resolver.stage.ifBlank { "no report from the page" }) + ")."
                DirectDiagnostics.recordInBrowser(job.id, "resolve-timeout", null, 0, 0, 0, why)
                error(why)
            }
            if (answer.url == null) {
                DirectDiagnostics.recordInBrowser(job.id, "resolve-failed", null, 0, 0, 0, answer.error)
                error(InBrowser.failureText(0, "page", answer.error))
            }
            val fresh = answer.url
            DirectDiagnostics.recordInBrowser(job.id, "resolved", fresh)

            val cap = StorageCapture.Capture(job.id, pageUrl, System.currentTimeMillis())
            capture = cap
            StorageCapture.arm(cap)
            val triggerJs = "(window.__grabbitDl.trigger(${job.id}, ${JSONObject.quote(fresh)}))"
            DirectDiagnostics.recordInBrowser(job.id, "trigger", fresh)
            if (handle.eval(triggerJs)?.trim() != "true") return Storage.Fallback("the page could not start the video request")
            val storageUrl = withTimeoutOrNull(StorageCapture.WINDOW_MS) {
                val nudge = withTimeoutOrNull(StorageCapture.FETCH_NUDGE_MS) { cap.result.await() }
                if (nudge != null) nudge else {
                    handle.eval("(window.__grabbitDl.nudge(${job.id}, ${JSONObject.quote(fresh)}))")
                    cap.result.await()
                }
            }
            runCatching { handle.eval("(window.__grabbitDl.untrigger(${job.id}))") }
            StorageCapture.disarm(cap)
            capture = null
            release() // captured (or not): the next job may resolve while this one downloads
            if (storageUrl == null) return Storage.Fallback("no storage link seen within ${StorageCapture.WINDOW_MS / 1000} s")
            DirectDiagnostics.recordInBrowser(job.id, "captured", storageUrl)

            val ua = unquote(handle.eval("navigator.userAgent"))
            val headers = JSONObject().put("Referer", pageUrl)
            ua?.let { headers.put("User-Agent", it) }
            val storageJob = job.copy(url = storageUrl, headersJson = headers.toString())
            return try {
                val file = SegmentedDownloader.fetch(httpClient, dao, storageJob, workDir, cookieFor, forceSingle = true, onProgress = onProgress)
                DirectDiagnostics.recordInBrowser(job.id, "storage-done", storageUrl, 206, file.length(), 0)
                Storage.Done(file)
            } catch (e: IOException) {
                // The storage host said 429/503 (after the downloader's own retries): wait and requeue, never fail.
                if (InBrowser.isStorageLimited(e.message)) {
                    DirectDiagnostics.recordInBrowser(job.id, "storage-rate-limited", storageUrl, 429, 0, 0, e.message)
                    return Storage.RateLimited(e.message)
                }
                throw e
            } catch (e: IllegalStateException) {
                val msg = e.message.orEmpty()
                if (msg == KvsResolver.LINK_EXPIRED || msg.contains("403")) {
                    DirectDiagnostics.recordInBrowser(job.id, "storage-refused", storageUrl, 403, 0, 0, msg)
                    Pacing.shared.limited(BrowserCompat.hostOf(pageUrl) ?: "", null, InBrowser.START_GAP_MS)
                    Storage.Fallback("the storage link answered 403")
                } else {
                    DirectDiagnostics.recordInBrowser(job.id, "storage-failed", storageUrl, 0, 0, 0, msg)
                    throw e
                }
            }
        } finally {
            release()
            capture?.let { StorageCapture.disarm(it); runCatching { withContext(NonCancellable) { handle.eval("(window.__grabbitDl.untrigger(${job.id}))") } } }
            resolvers.remove(job.id, resolver)
        }
    }

    private suspend fun ready(handle: BrowserHandle): Boolean =
        handle.eval("(typeof window.__grabbitDl==='object')")?.trim() == "true"

    /** One run in the page. Null = interrupted (tab gone, other site, or silent too long): the caller waits and resumes. */
    private suspend fun runOnce(
        handle: BrowserHandle,
        dao: JobDao,
        job: DownloadJob,
        pageUrl: String,
        part: File,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): InBrowser.Outcome? {
        val nonce = ByteArray(16).also { random.nextBytes(it) }.joinToString("") { "%02x".format(it) }
        val offset = InBrowser.resumeOffset(if (part.exists()) part.length() else 0L)
        val session = InBrowser.Session(job.id, nonce, part, pageUrl, job.totalBytes, offset, handle::topUrl)
        val acked = java.util.concurrent.atomic.AtomicLong(offset)
        session.ack = { id, ok ->
            // Fire and forget; a dead WebView just never answers and the idle limit applies.
            ackScope.launch {
                // The page sends on only when acked, so holding the ack back is the speed limit here.
                val now = session.expected
                SpeedLimit.shared.acquire(now - acked.getAndSet(now))
                runCatching { handle.eval("(window.__grabbitDl&&window.__grabbitDl.ack($id,$ok))") }
            }
        }
        sessions[job.id] = session
        val startMs = System.currentTimeMillis()
        try {
            val opts = JSONObject()
                .put("jobId", job.id).put("nonce", nonce).put("pageUrl", pageUrl)
                .put("maxHeight", job.maxHeight ?: 0).put("offset", offset).put("chunk", InBrowser.CHUNK_BYTES)
            val started = handle.eval("(window.__grabbitDl.start($opts))")?.trim() == "true"
            if (!started) {
                DirectDiagnostics.recordInBrowser(job.id, "page-refused-start", null, 0, 0, 0, "the page did not accept the job")
                return null
            }
            var lastReport = 0L
            while (!session.result.isCompleted) {
                currentCoroutineContext().ensureActive()
                delay(250)
                if (!handle.alive || !KvsPage.sameHost(handle.topUrl(), pageUrl)) {
                    DirectDiagnostics.recordInBrowser(job.id, "interrupted", session.freshUrl, 0, session.expected, session.chunks, "tab gone or left the site")
                    return null
                }
                InBrowser.stallReason(session.hasStarted, session.idleMs(), session.stage)?.let { why ->
                    // A silent page is a failure with a reason, not an endless "Starting…".
                    DirectDiagnostics.recordInBrowser(job.id, "stalled", session.freshUrl, 0, session.expected, session.chunks, why)
                    return InBrowser.Outcome(false, 0, "stalled", why, session.chunks, session.expected)
                }
                val now = System.currentTimeMillis()
                if (now - lastReport >= 500) {
                    lastReport = now
                    val done = session.expected
                    val total = session.total
                    val sec = ((now - startMs) / 1000.0).coerceAtLeast(0.25)
                    val pct = if (total > 0) done * 100f / total else 0f
                    onProgress(done, total, pct.coerceIn(0f, 100f), ((done - offset) / sec).toLong().coerceAtLeast(0L))
                }
            }
            val outcome = session.result.await()
            onProgress(session.expected, session.total, if (session.total > 0) 100f * session.expected / session.total else 0f, 0L)
            if (outcome.ok) DirectDiagnostics.recordInBrowser(job.id, "finished", session.freshUrl, 206, session.expected, session.chunks)
            return outcome
        } finally {
            sessions.remove(job.id, session)
            // Pause, cancel or failure: stop the page's fetch loop.
            withContext(NonCancellable) { runCatching { handle.eval("(window.__grabbitDl&&window.__grabbitDl.abort(${job.id}))") } }
        }
    }

    private const val MAX_INTERRUPTS = 200
}
