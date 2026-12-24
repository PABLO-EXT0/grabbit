package com.grabbit.android.engine

import com.grabbit.android.core.DirectDiagnostics
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.util.concurrent.atomic.AtomicInteger

/** Links the page's own player signed (KVS /get_video/): refused HEAD, one connection, Referer and cookies. */
class DirectDownloadTest {
    @get:Rule val tmp = TemporaryFolder()
    private val server = MockWebServer()
    private val dao = FakeJobDao()
    private val body = ByteArray(700_000) { (it % 247).toByte() }
    private val seen = java.util.concurrent.CopyOnWriteArrayList<RecordedRequest>()

    @Before fun clear() = DirectDiagnostics.clear()
    @After fun stop() = server.shutdown()

    private fun ranged(r: RecordedRequest): MockResponse {
        val from = r.getHeader("Range")!!.removePrefix("bytes=").substringBefore('-').toInt()
        return MockResponse().setResponseCode(206).setHeader("Content-Type", "video/mp4")
            .setHeader("Content-Range", "bytes $from-${body.size - 1}/${body.size}")
            .setBody(Buffer().write(body, from, body.size - from))
    }

    private val headers = """{"Referer":"https://site.test/video/1/","User-Agent":"UA/1","Cookie":"sid=abc"}"""

    private fun job(url: String, hdr: String = headers) = DownloadJob(
        id = 7, url = url, title = "clip.mp4", destDir = "", kind = JobKind.FILE, segments = 8, headersJson = hdr
    )

    private fun fetch(j: DownloadJob, cookieFor: (String) -> String? = { null }) = runBlocking {
        SegmentedDownloader.fetch(OkHttpClient(), dao, j, tmp.root.resolve("job"), cookieFor) { _, _, _, _ -> }
    }

    @Test fun headRefusedAndRefererPlusCookieRequired() {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                seen += request
                if (request.method == "HEAD") return MockResponse().setResponseCode(403)
                if (request.getHeader("Referer") != "https://site.test/video/1/" || request.getHeader("Cookie") != "sid=abc" ||
                    request.getHeader("User-Agent") != "UA/1" || request.getHeader("Range") == null
                ) return MockResponse().setResponseCode(403)
                return ranged(request)
            }
        }
        val file = fetch(job(server.url("/get_video/28/abc/1/2/2_720p.mp4/?v-acctoken=x").toString()))
        assertArrayEquals(body, file.readBytes())
        assertTrue(seen.none { it.method == "HEAD" })
        assertEquals(1, seen.size)
        assertEquals("bytes=0-", seen[0].getHeader("Range"))
    }

    @Test fun secondConcurrentConnectionIsNeverOpened() {
        val active = AtomicInteger()
        val peak = AtomicInteger()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                peak.accumulateAndGet(active.incrementAndGet()) { a, b -> maxOf(a, b) }
                active.decrementAndGet()
                return if (seen.add(request) && seen.size > 1) MockResponse().setResponseCode(403) else ranged(request)
            }
        }
        assertArrayEquals(body, fetch(job(server.url("/get_file/1/abc/2/2.mp4/").toString())).readBytes())
        assertEquals(1, seen.size)
    }

    @Test fun parallelSegmentsRefusedFallsBackToOneConnection() {
        // A generic link: the 2nd+ connection gets 403, the single ranged connection succeeds.
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.method == "HEAD") return MockResponse().setHeader("Content-Length", body.size).setHeader("Accept-Ranges", "bytes")
                val r = request.getHeader("Range")!!.removePrefix("bytes=").split("-")
                if (r[0] == "0" && r[1].toInt() == 0) return ranged(request)
                if (r[0] != "0" || r[1].toInt() != body.size - 1) return MockResponse().setResponseCode(403)
                return ranged(request)
            }
        }
        assertArrayEquals(body, fetch(job(server.url("/v/clip.mp4").toString(), "{}")).readBytes())
    }

    @Test fun aDownloadStartedInTheBrowserSendsItsCookiesFromTheFirstRequest() {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                seen += request
                return if (request.getHeader("Cookie") == "signin=1") ranged(request) else MockResponse().setResponseCode(403)
            }
        }
        val url = server.url("/get_file/1/abc/2/2.mp4/").toString()
        val file = fetch(job(url, """{"Grabbit-Browser-Session":"1"}""")) { "signin=1" }
        assertArrayEquals(body, file.readBytes())
        assertNull(seen[0].getHeader("Grabbit-Browser-Session"))
    }

    @Test fun redirectKeepsRefererAndSendsOnlyThatHostsCookies() {
        val target = MockWebServer()
        try {
            target.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse { seen += request; return ranged(request) }
            }
            server.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse {
                    seen += request
                    val to = "http://127.0.0.1:${target.port}/store/clip.mp4"
                    return MockResponse().setResponseCode(302).setHeader("Location", to)
                }
            }
            val asked = mutableListOf<String>()
            val url = "http://localhost:${server.port}/get_video/1/a/2/2.mp4/"
            // The job's cookie belongs to the link's site (localhost); the CDN is another site.
            val file = fetch(job(url, """{"Referer":"http://localhost:${server.port}/v/","User-Agent":"UA/1","Cookie":"sid=abc"}""")) {
                asked += it; "cdn=1"
            }
            assertArrayEquals(body, file.readBytes())
            val first = seen.first { it.requestUrl!!.port == server.port }
            val second = seen.first { it.requestUrl!!.port == target.port }
            assertEquals("sid=abc", first.getHeader("Cookie"))
            assertEquals("cdn=1", second.getHeader("Cookie"))
            assertEquals(first.getHeader("Referer"), second.getHeader("Referer"))
            assertEquals("UA/1", second.getHeader("User-Agent"))
            assertEquals(1, asked.size)
            assertTrue(asked[0].contains("127.0.0.1"))
        } finally { target.shutdown() }
    }

    private fun failWith(code: Int, url: String = "/get_video/1/a/2/2.mp4/"): String {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) = MockResponse().setResponseCode(code)
        }
        return runCatching { fetch(job(server.url(url).toString())) }.exceptionOrNull()!!.message!!
    }

    @Test fun errorMessagesPerStatus() {
        assertEquals(KvsResolver.LINK_EXPIRED, failWith(410))
        assertEquals(KvsResolver.LINK_EXPIRED, failWith(403)) // a ranged GET with every header also failed
        assertEquals("Server refused the download (HTTP 404)", failWith(404))
        assertEquals("Server refused the download (HTTP 401)", failWith(401))
        assertEquals("Server refused the download (HTTP 403)", failWith(403, "/v/clip.mp4").let { SegmentedDownloader.refusal(403) })
    }

    @Test fun diagnosticsHoldBooleansAndNoSecrets() {
        failWith(403, "/get_video/1/a/2/2.mp4/?v-acctoken=SECRETTOKEN")
        val text = DirectDiagnostics.render()
        assertTrue(text, text.contains("GET 403"))
        assertTrue(text, text.contains("referer=true cookie=true ua=true"))
        assertFalse(text, text.contains("SECRETTOKEN"))
        assertFalse(text, text.contains("sid=abc"))
        assertFalse(text, text.contains("UA/1"))
        assertFalse(text, text.contains("site.test"))
    }

    @Test fun diagnosticsKeepTheLastTen() {
        repeat(12) { failWith(404) }
        assertEquals(10, DirectDiagnostics.render().lines().count { it.startsWith("GET 404") })
        assertNull(null)
    }
}
