package com.grabbit.android.core

import kotlinx.coroutines.CompletableDeferred
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.util.Base64

/**
 * Downloads that must come from the Browser tab's own network stack (player-signed /get_video/ links the
 * site's origin refuses to anyone but the page). Pure rules and the chunk receiver; the WebView side is
 * engine/InBrowserDownloader.
 */
object InBrowser {
    const val CHUNK_BYTES = 2 * 1024 * 1024
    /** Largest decoded chunk accepted from the page (the page is told to send [CHUNK_BYTES]). */
    const val MAX_CHUNK_BYTES = 4 * 1024 * 1024
    const val MAX_BASE64_CHARS = MAX_CHUNK_BYTES / 3 * 4 + 8

    /** True when the job must run in the Browser tab: a /get_video/ link plus the video page it came from. */
    fun routes(url: String, pageUrl: String?): Boolean {
        if (pageUrl.isNullOrBlank() || !NavigationPolicy.isWebUrl(url) || !NavigationPolicy.isWebUrl(pageUrl)) return false
        val path = url.substringAfter("://", url).substringBefore('?').substringBefore('#').substringAfter('/', "")
        return "/get_video/" in "/$path"
    }

    fun waitingText(host: String?) = "Waiting for GrabBit's Browser tab on ${host ?: "the site"}"

    /** Hard cap for one in-browser job. */
    const val MAX_TOTAL_BYTES = 8L * 1024 * 1024 * 1024
    const val WRITE_FAILED = "Couldn't write the file (storage full?)"

    const val REFUSED_403 = "The site refused the download even from the browser (HTTP 403)."

    /** The message for a failed in-page download. */
    fun failureText(status: Int, stage: String, error: String): String = when {
        stage == "write" -> WRITE_FAILED
        status == 403 -> REFUSED_403
        status == 410 -> KvsResolver.LINK_EXPIRED
        status in 400..599 -> "Server refused the download (HTTP $status)"
        error.contains("bot check") -> "The site showed a bot check. Open it in the Browser tab, pass it, then resume."
        else -> "Download from the browser failed${if (stage.isNotBlank()) " ($stage)" else ""}: ${DirectDiagnostics.redact(error)}"
    }

    /** Where a resumed download continues: the bytes already in the .part file (0 when none). */
    fun resumeOffset(partLength: Long): Long = partLength.coerceAtLeast(0L)

    enum class Accept { OK, BAD_JOB, BAD_NONCE, WRONG_TAB, NOT_STARTED, OUT_OF_ORDER, TOO_BIG, BAD_DATA, FINISHED, IO_ERROR }

    class Outcome(val ok: Boolean, val status: Int, val stage: String, val error: String, val chunks: Int, val bytes: Long)

    /**
     * One download's receiver. Every call from the page carries the job id and the nonce Kotlin handed to this
     * page for this run; anything else, chunks out of order or twice, oversize chunks, and calls while the
     * top-frame is not on the job's site are refused. [topUrl] is read at call time.
     */
    class Session(
        val jobId: Long,
        private val nonce: String,
        private val part: File,
        private val jobPageUrl: String,
        private val storedTotal: Long,
        startOffset: Long,
        private val topUrl: () -> String?,
        private val now: () -> Long = System::currentTimeMillis
    ) {
        val result = CompletableDeferred<Outcome>()
        @Volatile var expected: Long = startOffset; private set
        @Volatile var total: Long = -1L; private set
        @Volatile var chunks = 0; private set
        @Volatile var freshUrl: String? = null; private set
        @Volatile var lastActivity: Long = now(); private set
        @Volatile private var started = false
        @Volatile private var finished = false
        /** Set by the downloader: tells the page its chunk was stored (or not). */
        @Volatile var ack: (Int, Boolean) -> Unit = { _, _ -> }

        private fun check(jobId: Long, nonce: String?): Accept? = when {
            jobId != this.jobId -> Accept.BAD_JOB
            nonce == null || nonce != this.nonce -> Accept.BAD_NONCE
            !KvsPage.sameHost(topUrl(), jobPageUrl) -> Accept.WRONG_TAB
            else -> null
        }

        /** True when the call carries this job's id and nonce and comes from the job's own tab. */
        fun authorized(jobId: Long, nonce: String?): Boolean = check(jobId, nonce) == null

        private fun ioFailed() {
            finished = true
            result.complete(Outcome(false, 0, "write", WRITE_FAILED, chunks, expected))
        }

        /** "ok", "restart" (the page must start again at 0) or "reject". */
        @Synchronized
        fun begin(jobId: Long, nonce: String?, url: String?, total: Long, offset: Long): String {
            if (check(jobId, nonce) != null || finished || started) return "reject"
            if (url == null || !NavigationPolicy.isWebUrl(url) || !KvsPage.sameHost(url, jobPageUrl)) return "reject"
            if (total > MAX_TOTAL_BYTES) return "reject"
            started = true
            freshUrl = url
            this.total = total
            lastActivity = now()
            val sameFile = storedTotal <= 0 || total <= 0 || storedTotal == total
            try {
                if (offset == expected && sameFile && part.length() == offset) return "ok"
                // Different file size or a part file that does not match: start over.
                part.delete()
                part.parentFile?.mkdirs()
            } catch (e: IOException) { ioFailed(); return "reject" } catch (e: SecurityException) { ioFailed(); return "reject" }
            expected = 0L
            return "restart"
        }

        @Synchronized
        fun accept(jobId: Long, nonce: String?, offset: Long, bytes: ByteArray, total: Long, done: Boolean): Accept {
            check(jobId, nonce)?.let { return it }
            if (finished) return Accept.FINISHED
            if (!started) return Accept.NOT_STARTED
            if (bytes.size > MAX_CHUNK_BYTES) return Accept.TOO_BIG
            if (bytes.isEmpty() && !done) return Accept.BAD_DATA
            if (offset != expected) return Accept.OUT_OF_ORDER // earlier = duplicate, later = a gap
            if (expected + bytes.size > MAX_TOTAL_BYTES) return Accept.TOO_BIG
            if (this.total > 0 && expected + bytes.size > this.total) return Accept.TOO_BIG // no growth past the declared size
            if (bytes.isNotEmpty()) try {
                RandomAccessFile(part, "rw").use { f ->
                    f.seek(offset)
                    f.write(bytes)
                }
            } catch (e: IOException) { ioFailed(); return Accept.IO_ERROR } catch (e: SecurityException) { ioFailed(); return Accept.IO_ERROR }
            expected += bytes.size
            if (total in 1..MAX_TOTAL_BYTES && this.total <= 0) this.total = total
            chunks++
            lastActivity = now()
            if (done) finished = true
            return Accept.OK
        }

        /** Decodes the page's base64 (size-checked first) and stores it. */
        fun acceptBase64(jobId: Long, nonce: String?, offset: Long, b64: String?, total: Long, done: Boolean): Accept {
            if (b64 == null || b64.length > MAX_BASE64_CHARS) return Accept.TOO_BIG
            val bytes = try { Base64.getDecoder().decode(b64) } catch (e: IllegalArgumentException) { return Accept.BAD_DATA }
            return accept(jobId, nonce, offset, bytes, total, done)
        }

        val complete: Boolean get() = finished

        fun end(jobId: Long, nonce: String?, status: Int, stage: String, error: String, pageChunks: Int, pageBytes: Long) {
            if (check(jobId, nonce) != null) return
            result.complete(Outcome(error.isBlank() && finished, status, stage, error, pageChunks, pageBytes))
        }

        fun idleMs(): Long = now() - lastActivity
    }
}
