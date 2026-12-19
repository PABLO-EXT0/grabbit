package com.grabbit.android.engine

import android.content.Context
import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.Categories
import com.grabbit.android.core.DirectDiagnostics
import com.grabbit.android.core.InBrowser
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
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
}

/**
 * Runs jobs inside the Browser tab's WebView: the page fetches the video itself (its own cookies, TLS and
 * headers) and hands the bytes over in acked chunks. One job at a time; a job waits while no tab on its site exists.
 */
object InBrowserDownloader {
    private val handles = java.util.concurrent.CopyOnWriteArrayList<BrowserHandle>()
    private val sessions = ConcurrentHashMap<Long, InBrowser.Session>()
    private val one = Mutex()
    private val random = SecureRandom()
    private val ackScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    internal const val IDLE_LIMIT_MS = 90_000L

    fun register(handle: BrowserHandle) { handles.addIfAbsent(handle) }
    fun unregister(handle: BrowserHandle) { handles.remove(handle) }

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

    fun onEnd(jobId: Long, nonce: String?, status: Int, stage: String?, error: String?, chunks: Int, bytes: Long) {
        sessions[jobId]?.end(jobId, nonce, status, stage.orEmpty().take(20), error.orEmpty().take(200), chunks, bytes)
    }

    // ---- the job ----

    suspend fun download(
        context: Context,
        dao: JobDao,
        job: DownloadJob,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): String {
        StorageHelper.requireDownloadsAccess(context)
        val pageUrl = job.pageUrl ?: error("This download has no video page to open.")
        val workDir = File(StorageHelper.stagingDir(context), "job_${job.id}")
        val finished = fetch(dao, job, pageUrl, workDir, onProgress)
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exported = StorageHelper.exportToDownloads(context, finished, subFolder, job.categorize)
        workDir.deleteRecursively()
        return exported
    }

    internal suspend fun fetch(
        dao: JobDao,
        job: DownloadJob,
        pageUrl: String,
        workDir: File,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): File = one.withLock {
        workDir.mkdirs()
        val part = File(workDir, "download.part")
        val host = BrowserCompat.hostOf(pageUrl)
        var waiting = false
        var attempts = 0
        var backoff = 2_000L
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
        named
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
        session.ack = { id, ok ->
            // Fire and forget; a dead WebView just never answers and the idle limit applies.
            ackScope.launch { runCatching { handle.eval("(window.__grabbitDl&&window.__grabbitDl.ack($id,$ok))") } }
        }
        sessions[job.id] = session
        val startMs = System.currentTimeMillis()
        try {
            val opts = JSONObject()
                .put("jobId", job.id).put("nonce", nonce).put("pageUrl", pageUrl)
                .put("maxHeight", job.maxHeight ?: 0).put("offset", offset).put("chunk", InBrowser.CHUNK_BYTES)
            val started = handle.eval("(window.__grabbitDl.start($opts))")?.trim() == "true"
            if (!started) return null
            var lastReport = 0L
            while (!session.result.isCompleted) {
                currentCoroutineContext().ensureActive()
                delay(250)
                if (!handle.alive || !KvsPage.sameHost(handle.topUrl(), pageUrl) || session.idleMs() > IDLE_LIMIT_MS) {
                    DirectDiagnostics.recordInBrowser(job.id, "interrupted", session.freshUrl, 0, session.expected, session.chunks)
                    return null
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
