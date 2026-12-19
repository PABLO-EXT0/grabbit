package com.grabbit.android.engine

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.SegmentEntity
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.util.concurrent.atomic.AtomicInteger

class SegmentedDownloaderTest {
    @get:Rule val tmp = TemporaryFolder()
    private val server = MockWebServer()
    private val dao = FakeJobDao()
    private val body = ByteArray(1_000_000) { (it % 251).toByte() }

    @After fun stop() = server.shutdown()

    /** A file server; [spoil] may damage the answer to a ranged GET. */
    private fun serve(
        honourRanges: Boolean = true,
        type: String = "video/mp4",
        spoil: (MockResponse) -> MockResponse = { it }
    ) {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val base = MockResponse().setHeader("Content-Type", type).setHeader("Accept-Ranges", "bytes")
                if (request.method == "HEAD") return base.setHeader("Content-Length", body.size)
                val range = request.getHeader("Range")?.removePrefix("bytes=")?.split("-")
                if (range == null || !honourRanges) return base.setBody(Buffer().write(body))
                val from = range[0].toInt()
                val to = range[1].toInt()
                val part = base.setResponseCode(206)
                    .setHeader("Content-Range", "bytes $from-$to/${body.size}")
                    .setBody(Buffer().write(body, from, to - from + 1))
                return if (to == 0) part else spoil(part)
            }
        }
    }

    private fun job(path: String = "/v/clip.mp4", title: String = "clip.mp4") = DownloadJob(
        id = 1, url = server.url(path).toString(), title = title, destDir = "", kind = JobKind.FILE, segments = 4
    )

    private fun fetch(job: DownloadJob) = runBlocking {
        SegmentedDownloader.fetch(OkHttpClient(), dao, job, tmp.root.resolve("job")) { _, _, _, _ -> }
    }

    @Test fun downloadsInSegments() {
        serve()
        assertArrayEquals(body, fetch(job()).readBytes())
    }

    @Test fun pageTitleStillGetsAnExtension() {
        serve()
        assertEquals("A page title.mp4", fetch(job(title = "A page title")).name)
    }

    @Test fun extensionComesFromTheContentTypeWhenTheUrlHasNone() {
        serve(type = "video/webm")
        assertEquals("A page title.webm", fetch(job("/get?id=5", "A page title")).name)
    }

    @Test fun droppedConnectionIsResumed() {
        val drops = AtomicInteger(3)
        serve { if (drops.getAndDecrement() > 0) it.setSocketPolicy(SocketPolicy.DISCONNECT_DURING_RESPONSE_BODY) else it }
        assertArrayEquals(body, fetch(job()).readBytes())
    }

    @Test fun shortAnswersNeverCountAsSuccess() {
        serve { it.setBody(Buffer().write(body, 0, 10)) }
        assertTrue(runCatching { fetch(job()) }.isFailure)
        assertTrue(tmp.root.resolve("job").listFiles()!!.none { it.name.endsWith(".mp4") })
    }

    @Test fun serverThatIgnoresRangesStillGivesAGoodFile() {
        serve(honourRanges = false)
        assertArrayEquals(body, fetch(job()).readBytes())
    }

    @Test fun webPageInsteadOfVideoIsAnError() {
        serve(type = "text/html; charset=utf-8")
        val error = runCatching { fetch(job()) }.exceptionOrNull()
        assertTrue(error!!.message!!.contains("web page"))
    }

    @Test fun refusalIsReported() {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = MockResponse().setResponseCode(403)
        }
        assertTrue(runCatching { fetch(job()) }.exceptionOrNull()!!.message!!.contains("403"))
    }

    @Test fun staleSegmentsWithoutTheirFileAreDiscarded() {
        serve()
        runBlocking { dao.insertSegments(listOf(SegmentEntity(1, 0, 0, body.size.toLong(), body.size.toLong()))) }
        assertArrayEquals(body, fetch(job()).readBytes())
    }

    private fun relink(job: DownloadJob, resolved: DownloadJob?, failures: Int, error: String = com.grabbit.android.core.KvsResolver.LINK_EXPIRED): Pair<Int, String> {
        var calls = 0
        val result = runBlocking {
            runCatching {
                SegmentedDownloader.withFreshLink(job, resolve = { resolved }) { j ->
                    if (++calls <= failures) error(error)
                    j.url
                }
            }.getOrElse { "failed" }
        }
        return calls to result
    }

    @Test fun anExpiredFileLinkIsReadAgainFromItsPage() {
        val page = job().copy(pageUrl = "https://site.test/v/")
        assertEquals(2 to "https://new/", relink(page, page.copy(url = "https://new/"), 1))
    }

    @Test fun readingTheLinkAgainStopsAtTheCap() {
        val page = job().copy(pageUrl = "https://site.test/v/")
        assertEquals(3 to "failed", relink(page, page, 9))
    }

    @Test fun withoutAPageOrForOtherErrorsNothingIsRead() {
        assertEquals(1 to "failed", relink(job(), job(), 9))
        val page = job().copy(pageUrl = "https://site.test/v/")
        assertEquals(1 to "failed", relink(page, page, 9, "The server sent a web page instead of the file"))
    }
}
