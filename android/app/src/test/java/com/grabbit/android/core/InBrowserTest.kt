package com.grabbit.android.core

import com.grabbit.android.data.model.JobKind
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import java.io.File
import java.util.Base64
import org.junit.Test
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue

class InBrowserTest {
    private val page = "https://playlist-site.example/playlists/1/x/?video=a"
    private val media = "https://playlist-site.example/get_video/28/abc/484000/484231/484231_720p.mp4/?v-acctoken=SECRET"
    private fun tmp(): File = File.createTempFile("inbr", ".part").also { it.delete() }

    private fun session(top: String? = page, stored: Long = -1, start: Long = 0, part: File = tmp(), now: () -> Long = System::currentTimeMillis) =
        InBrowser.Session(7, "nonce1", part, page, stored, start, { top }, now)

    private fun job(url: String, kind: JobKind) = DownloadJob(id = 1, url = url, title = "t", destDir = "d", kind = kind, status = JobStatus.QUEUED)

    @Test fun routingOnlyGetVideoWithPage() {
        assertTrue(InBrowser.routes(media, page))
        assertFalse(InBrowser.routes(media, null))
        assertFalse(InBrowser.routes("https://x.test/get_file/1/a.mp4/", page))
        assertFalse(InBrowser.routes("https://x.test/a.mp4", page))
        assertEquals(JobKind.WEBVIEW, DownloadManager.kindFor(media, JobKind.FILE, null, page))
        assertEquals(JobKind.FILE, DownloadManager.kindFor(media, JobKind.FILE, null, null))
        assertEquals(JobKind.FILE, DownloadManager.kindFor("https://x.test/get_file/1/a.mp4/", JobKind.FILE, null, page))
        assertEquals(JobKind.YTDLP, DownloadManager.kindFor("https://x.test/v", JobKind.YTDLP, null, page))
    }

    @Test fun webviewJobsRunInParallelUpToSlots() {
        val a = job(media, JobKind.WEBVIEW).copy(id = 1)
        val b = job(media, JobKind.WEBVIEW).copy(id = 2)
        val c = job("https://x.test/a.zip", JobKind.FILE).copy(id = 3)
        assertEquals(listOf(1L, 2L, 3L), DownloadManager.pickStarts(listOf(a, b, c), emptySet(), 5).map { it.id })
        assertEquals(listOf(2L, 3L), DownloadManager.pickStarts(listOf(a, b, c), setOf(1L), 5).map { it.id })
    }

    @Test fun chunksAssembleInOrderWithOffsets() {
        val part = tmp()
        val s = session(part = part)
        assertEquals("ok", s.begin(7, "nonce1", media, 10, 0))
        assertEquals(InBrowser.Accept.OK, s.accept(7, "nonce1", 0, byteArrayOf(1, 2, 3, 4), 10, false))
        assertEquals(InBrowser.Accept.OUT_OF_ORDER, s.accept(7, "nonce1", 0, byteArrayOf(9), 10, false)) // duplicate
        assertEquals(InBrowser.Accept.OUT_OF_ORDER, s.accept(7, "nonce1", 8, byteArrayOf(9), 10, false)) // gap
        assertEquals(InBrowser.Accept.OK, s.accept(7, "nonce1", 4, byteArrayOf(5, 6, 7, 8, 9, 10), 10, true))
        assertEquals(InBrowser.Accept.FINISHED, s.accept(7, "nonce1", 10, byteArrayOf(1), 10, false))
        assertTrue(s.complete)
        assertEquals(10L, s.expected)
        assertEquals((1..10).map { it.toByte() }, part.readBytes().toList())
        part.delete()
    }

    @Test fun nonceJobTabAndSizeValidation() {
        val s = session()
        assertEquals("reject", s.begin(8, "nonce1", media, 10, 0))
        assertEquals("reject", s.begin(7, "bad", media, 10, 0))
        assertEquals("reject", s.begin(7, "nonce1", "https://evil.test/get_video/x", 10, 0))
        assertEquals("reject", s.begin(7, "nonce1", "javascript:alert(1)", 10, 0))
        assertEquals(InBrowser.Accept.NOT_STARTED, s.accept(7, "nonce1", 0, byteArrayOf(1), 10, false))
        assertEquals("ok", s.begin(7, "nonce1", media, 10, 0))
        assertEquals(InBrowser.Accept.BAD_JOB, s.accept(8, "nonce1", 0, byteArrayOf(1), 10, false))
        assertEquals(InBrowser.Accept.BAD_NONCE, s.accept(7, null, 0, byteArrayOf(1), 10, false))
        assertEquals(InBrowser.Accept.BAD_NONCE, s.accept(7, "other", 0, byteArrayOf(1), 10, false))
        assertEquals(InBrowser.Accept.TOO_BIG, s.accept(7, "nonce1", 0, ByteArray(InBrowser.MAX_CHUNK_BYTES + 1), 10, false))
        assertEquals(InBrowser.Accept.TOO_BIG, s.acceptBase64(7, "nonce1", 0, "A".repeat(InBrowser.MAX_BASE64_CHARS + 1), 10, false))
        assertEquals(InBrowser.Accept.BAD_DATA, s.acceptBase64(7, "nonce1", 0, "!!notbase64", 10, false))
        assertEquals(InBrowser.Accept.OK, s.acceptBase64(7, "nonce1", 0, Base64.getEncoder().encodeToString(byteArrayOf(1, 2)), 10, false))
    }

    @Test fun refusedWhenTopFrameLeftTheSite() {
        var top: String? = page
        val s = InBrowser.Session(7, "nonce1", tmp(), page, -1, 0, { top })
        assertEquals("ok", s.begin(7, "nonce1", media, 4, 0))
        top = "https://evil.test/"
        assertEquals(InBrowser.Accept.WRONG_TAB, s.accept(7, "nonce1", 0, byteArrayOf(1), 4, false))
        top = null
        assertEquals(InBrowser.Accept.WRONG_TAB, s.accept(7, "nonce1", 0, byteArrayOf(1), 4, false))
    }

    @Test fun resumeOffsetAndRestartOnMismatch() {
        val part = tmp()
        part.writeBytes(ByteArray(5))
        assertEquals(5L, InBrowser.resumeOffset(part.length()))
        assertEquals(0L, InBrowser.resumeOffset(-3))
        // same total: continue
        assertEquals("ok", session(stored = 100, start = 5, part = part).begin(7, "nonce1", media, 100, 5))
        // different total (another quality): start over, part removed
        val s = session(stored = 100, start = 5, part = part)
        assertEquals("restart", s.begin(7, "nonce1", media, 200, 5))
        assertEquals(0L, s.expected)
        assertFalse(part.exists())
    }

    @Test fun idleTimeAndFailureTexts() {
        var t = 1000L
        val s = session(now = { t })
        t = 5000L
        assertEquals(4000L, s.idleMs())
        assertEquals(InBrowser.REFUSED_403, InBrowser.failureText(403, "media", "HTTP 403"))
        assertTrue(InBrowser.failureText(500, "media", "").contains("HTTP 500"))
        assertEquals("Waiting for GrabBit's Browser tab on playlist-site.example", InBrowser.waitingText("playlist-site.example"))
    }

    @Test fun diagnosticsRedactTokens() {
        DirectDiagnostics.clear()
        DirectDiagnostics.recordInBrowser(3, "failed", media, 403, 12, 2, "HTTP 403 at $media?x=1 v-acctoken=SECRET")
        DirectDiagnostics.recordFailure("webview-fetch", 403, media, DirectDiagnostics.Sent(true, true, true), null, null, emptyList())
        val out = DirectDiagnostics.render()
        assertTrue(out.contains("webview-fetch job=3 failed fresh=playlist-site.example/get_video/28/abc/484000/484231/484231_720p.mp4/"))
        assertTrue(out.contains("status=403 bytes=12 chunks=2"))
        assertFalse(out.contains("SECRET"))
        assertFalse(out.contains("acctoken"))
        DirectDiagnostics.clear()
    }

    @Test fun ioErrorFailsTheJobInsteadOfThrowing() {
        val dir = File.createTempFile("inbrdir", "").also { it.delete(); it.mkdirs() }
        val part = File(dir, "p.part")
        val s = session(part = part)
        assertEquals("ok", s.begin(7, "nonce1", media, 100, 0))
        part.mkdirs() // a directory where the file should be: RandomAccessFile throws
        assertEquals(InBrowser.Accept.IO_ERROR, s.accept(7, "nonce1", 0, ByteArray(4), 100, false))
        val o = s.result.getCompleted()
        assertFalse(o.ok)
        assertEquals(InBrowser.WRITE_FAILED, InBrowser.failureText(o.status, o.stage, o.error))
    }

    @Test fun growthPastDeclaredTotalIsRefused() {
        val s = session()
        assertEquals("ok", s.begin(7, "nonce1", media, 10, 0))
        assertEquals(InBrowser.Accept.TOO_BIG, s.accept(7, "nonce1", 0, ByteArray(11), 10, false))
        assertEquals(InBrowser.Accept.OK, s.accept(7, "nonce1", 0, ByteArray(10), 10, true))
        assertEquals("reject", session().begin(7, "nonce1", media, InBrowser.MAX_TOTAL_BYTES + 1, 0))
    }

    @Test fun exactHostRequiredForTabAndNonce() {
        assertFalse(KvsPage.sameHost("https://evil.playlist-site.example/x", page))
        assertTrue(KvsPage.sameHost("https://www.playlist-site.example/x", page))
        val s = session(top = "https://evil.playlist-site.example/x")
        assertFalse(s.authorized(7, "nonce1"))
        assertEquals("reject", s.begin(7, "nonce1", media, 10, 0))
        assertEquals("reject", session().begin(7, "nonce1", "https://cdn.playlist-site.example/get_video/1/", 10, 0))
    }

    @Test fun sharesSiteKnowsMultiPartSuffixes() {
        assertFalse(KvsPage.sharesSite("https://a.co.uk/", "https://b.co.uk/"))
        assertTrue(KvsPage.sharesSite("https://x.a.co.uk/", "https://a.co.uk/"))
        assertFalse(KvsPage.sharesSite("https://a.github.io/", "https://b.github.io/"))
    }

    @Test fun rateLimitBackoffScheduleAndDetection() {
        assertEquals(listOf(30_000L, 60_000L, 120_000L), InBrowser.RATE_BACKOFF_MS.take(3))
        assertEquals(300_000L, InBrowser.RATE_BACKOFF_MS[3])
        assertEquals(6, InBrowser.RATE_BACKOFF_MS.size)
        assertTrue(InBrowser.START_GAP_MS >= 3_000L)
        assertTrue(InBrowser.isRateLimited("HTTP 403: page HTTP 403"))
        assertTrue(InBrowser.isRateLimited("HTTP 429: page HTTP 429"))
        assertTrue(InBrowser.isRateLimited("bot check"))
        assertTrue(InBrowser.isRateLimited("HTTP 503: page HTTP 503"))
        assertFalse(InBrowser.isRateLimited("HTTP 404: page HTTP 404"))
        assertEquals(7_000L, InBrowser.rateWaitMs(0, "HTTP 429 (retry-after 7)"))
        assertEquals(30_000L, InBrowser.rateWaitMs(0, "HTTP 429"))
        assertEquals(300_000L, InBrowser.rateWaitMs(99))
        assertEquals(" (retry-after 5)", InBrowser.retryAfterSuffix("5"))
        assertEquals("", InBrowser.retryAfterSuffix("Wed, 21 Oct 2026"))
        assertTrue(InBrowser.isStorageLimited("HTTP 429 Too Many Requests"))
        assertFalse(InBrowser.isStorageLimited("HTTP 404"))
        assertFalse(InBrowser.isRateLimited("no video found on the page"))
    }
}
