package com.grabbit.android.engine

import com.grabbit.android.core.KvsResolver
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.SegmentEntity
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
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** Resuming never costs saved bytes unless the server shows they no longer fit. */
class ResumeSafetyTest {
    @get:Rule val tmp = TemporaryFolder()
    private val server = MockWebServer()
    private val dao = FakeJobDao()
    private val size = 2_000_000
    private val old = ByteArray(size) { (it % 251).toByte() }
    private val new = ByteArray(size) { (it % 13 + 1).toByte() }
    private val requests = CopyOnWriteArrayList<RecordedRequest>()

    @After fun stop() {
        SpeedLimit.shared.setRate(0)
        runCatching { server.shutdown() }
    }

    /** A range server with validators that honours If-Range. [status] other than 200 refuses everything. */
    private class Site(
        var body: ByteArray,
        var etag: String? = "\"v1\"",
        var date: String? = null,
        var status: Int = 200
    ) : Dispatcher() {
        var onRequest: (RecordedRequest) -> MockResponse? = { null }
        override fun dispatch(request: RecordedRequest): MockResponse {
            onRequest(request)?.let { return it }
            if (status != 200) return MockResponse().setResponseCode(status)
            val data = body
            val base = MockResponse().setHeader("Content-Type", "video/mp4").setHeader("Accept-Ranges", "bytes")
            etag?.let { base.setHeader("ETag", it) }
            date?.let { base.setHeader("Last-Modified", it) }
            if (request.method == "HEAD") return base.setHeader("Content-Length", data.size)
            val range = request.getHeader("Range")?.removePrefix("bytes=")?.split("-")
            val ifRange = request.getHeader("If-Range")
            if (range == null || (ifRange != null && ifRange != etag && ifRange != date)) return base.setBody(Buffer().write(data))
            val from = range[0].toInt()
            val to = range[1].ifEmpty { "${data.size - 1}" }.toInt()
            if (from >= data.size) return MockResponse().setResponseCode(416).setHeader("Content-Range", "bytes */${data.size}")
            return base.setResponseCode(206).setHeader("Content-Range", "bytes $from-$to/${data.size}")
                .setBody(Buffer().write(data, from, to - from + 1))
        }
    }

    private fun serve(site: Site): Site {
        val counting = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests += request
                return site.dispatch(request)
            }
        }
        server.dispatcher = counting
        return site
    }

    private fun job(path: String = "/v/clip.mp4", page: String? = null) = DownloadJob(
        id = 1, url = server.url(path).toString(), title = "clip.mp4", destDir = "", kind = JobKind.FILE, segments = 4,
        pageUrl = page
    )

    private fun work() = tmp.root.resolve("job")
    private fun part() = File(work(), "download.part")
    private fun fetch(job: DownloadJob) = runCatching {
        runBlocking { SegmentedDownloader.fetch(OkHttpClient(), dao, job, work(), cookieFor = { null }) { _, _, _, _ -> } }
    }

    private fun done() = dao.segments.values.sumOf { it.doneBytes }

    /** A paused download of [old]: 4 ranges, each half done. */
    private fun halfDone(tag: String? = null) {
        work().mkdirs()
        val bytes = ByteArray(size)
        val q = size / 4
        val rows = (0 until 4).map { i ->
            old.copyInto(bytes, i * q, i * q, i * q + q / 2)
            SegmentEntity(1, i, (i * q).toLong(), ((i + 1) * q).toLong(), (q / 2).toLong())
        }
        part().writeBytes(bytes)
        runBlocking { dao.insertSegments(rows) }
        tag?.let { dao.resumeTags[1] = it }
    }

    private fun tag(validator: String, path: String = "/v/clip.mp4") = "$validator\n${server.url(path)}"

    private fun assertKept() {
        assertEquals((size / 2).toLong(), done())
        assertEquals(size.toLong(), part().length())
        assertArrayEquals(old.copyOfRange(0, size / 8), part().readBytes().copyOfRange(0, size / 8))
    }

    private fun refused(status: Int, page: String? = null): String {
        halfDone()
        serve(Site(old, status = status))
        val error = fetch(job(page = page)).exceptionOrNull()
        assertKept()
        return error!!.message!!
    }

    // H1
    @Test fun serverDownKeepsThePartialFile() = assertTrue("503" in refused(503))
    @Test fun refusalKeepsThePartialFile() = assertTrue("403" in refused(403))
    @Test fun missingFileKeepsThePartialFile() = assertTrue("404" in refused(404))

    @Test fun a403OnAVideoPageLinkCountsAsExpired() {
        val page = "https://site.test/videos/12/a-clip/"
        assertTrue(KvsResolver.isVideoUrl(page))
        assertEquals(KvsResolver.LINK_EXPIRED, refused(403, page))
    }

    @Test fun offlineKeepsThePartialFile() {
        halfDone()
        serve(Site(old))
        val job = job()
        server.shutdown()
        assertTrue(fetch(job).exceptionOrNull() is java.io.IOException)
        assertKept()
    }

    @Test fun aWebPageInsteadOfTheFileKeepsThePartialFile() {
        halfDone()
        val site = serve(Site(old))
        site.onRequest = { r ->
            val page = MockResponse().setHeader("Content-Type", "text/html")
            if (r.method == "HEAD") page else page.setBody("<html>sign in</html>")
        }
        assertTrue("web page" in fetch(job()).exceptionOrNull()!!.message!!)
        assertKept()
    }

    @Test fun refusedRangesAfterAGoodProbeKeepThePartialFile() {
        halfDone()
        val site = serve(Site(old))
        site.onRequest = { r ->
            if (r.method == "GET" && r.getHeader("Range") != "bytes=0-0") MockResponse().setResponseCode(403) else null
        }
        assertTrue(fetch(job()).isFailure)
        assertKept()
    }

    @Test fun aNewLinkToTheSameSizeFileKeepsTheBytes() {
        halfDone(tag("\"other\"", "/old/clip.mp4"))
        serve(Site(old))
        assertArrayEquals(old, fetch(job()).getOrThrow().readBytes())
        assertTrue(requests.none { it.getHeader("Range") == "bytes=0-${size / 4 - 1}" })
    }

    @Test fun aDifferentSizeStartsOver() {
        halfDone()
        val longer = old + old.copyOf(10)
        serve(Site(longer))
        assertArrayEquals(longer, fetch(job()).getOrThrow().readBytes())
    }

    // M4
    @Test fun resumeNeverOpensMoreConnectionsThanTheSetting() {
        work().mkdirs()
        part().writeBytes(ByteArray(size))
        val n = 40
        runBlocking { dao.insertSegments((0 until n).map { SegmentEntity(1, it, it * 50_000L, (it + 1) * 50_000L, 0) }) }
        val active = AtomicInteger()
        val peak = AtomicInteger()
        val site = serve(Site(old))
        site.onRequest = { r ->
            if (r.method == "GET" && r.getHeader("Range") != "bytes=0-0") {
                peak.accumulateAndGet(active.incrementAndGet(), ::maxOf)
                Thread.sleep(30)
                active.decrementAndGet()
            }
            null
        }
        assertArrayEquals(old, fetch(job()).getOrThrow().readBytes())
        assertTrue("peak ${peak.get()}", peak.get() in 1..4)
    }

    // M5
    @Test fun aReplacedFileOfTheSameSizeIsNotStitched() {
        halfDone(tag("\"v1\""))
        serve(Site(new, etag = "\"v2\""))
        assertArrayEquals(new, fetch(job()).getOrThrow().readBytes())
        assertEquals(tag("\"v2\""), dao.resumeTags[1])
    }

    @Test fun lastModifiedCountsWhenThereIsNoStrongEtag() {
        halfDone(tag("Mon, 01 Jan 2024 00:00:00 GMT"))
        serve(Site(new, etag = "W/\"x\"", date = "Tue, 02 Jan 2024 00:00:00 GMT"))
        assertArrayEquals(new, fetch(job()).getOrThrow().readBytes())
    }

    @Test fun anUnchangedFileResumesWithIfRange() {
        halfDone(tag("\"v1\""))
        serve(Site(old))
        assertArrayEquals(old, fetch(job()).getOrThrow().readBytes())
        val ranged = requests.filter { it.method == "GET" && it.getHeader("Range") != "bytes=0-0" }
        assertTrue(ranged.isNotEmpty())
        assertTrue(ranged.all { it.getHeader("If-Range") == "\"v1\"" })
    }

    @Test fun aFileReplacedBetweenProbeAndDownloadIsFetchedAfresh() {
        halfDone(tag("\"v1\""))
        val site = serve(Site(old))
        site.onRequest = { r ->
            if (r.getHeader("If-Range") == "\"v1\"") {
                site.body = new
                site.etag = "\"v2\""
            }
            null
        }
        assertArrayEquals(new, fetch(job()).getOrThrow().readBytes())
    }

    @Test fun validatorsThatNeverMatchEndInOneWholeDownload() {
        halfDone(tag("\"v1\""))
        val site = serve(Site(old))
        val n = AtomicInteger()
        // Every node of this server names the file differently.
        site.onRequest = { site.etag = "\"${if (it.method == "HEAD") n.incrementAndGet() + 1 else 0}\""; null }
        site.etag = "\"v1\""
        dao.resumeTags.clear()
        assertArrayEquals(old, fetch(job()).getOrThrow().readBytes())
    }

    // M6
    @Test fun aFinishedFileIsNotDownloadedAgain() {
        serve(Site(old))
        val first = fetch(job()).getOrThrow()
        requests.clear()
        // Saving it to Downloads failed; the retry finds it, even with the server gone.
        server.shutdown()
        assertEquals(first, fetch(job()).getOrThrow())
        assertArrayEquals(old, first.readBytes())
    }

    // M7
    private fun complete(stop: Long?) {
        work().mkdirs()
        part().writeBytes(old)
        runBlocking { dao.insertSegments(listOf(SegmentEntity(1, 0, 0, stop, size.toLong()))) }
    }

    @Test fun singleConnectionWithEveryByteOnlyNeedsItsName() {
        complete(size.toLong())
        serve(Site(old))
        val file = fetch(job("/get_file/1/ab/2.mp4/")).getOrThrow()
        assertArrayEquals(old, file.readBytes())
        assertEquals("clip.mp4", file.name)
        assertEquals(0, requests.size)
    }

    @Test fun singleConnectionOfUnknownSizeAccepts416AsDone() {
        complete(null)
        serve(Site(old))
        assertArrayEquals(old, fetch(job("/get_file/1/ab/2.mp4/")).getOrThrow().readBytes())
    }

    private fun halfSingle(validator: String, path: String) {
        work().mkdirs()
        part().writeBytes(old.copyOf(size / 2))
        runBlocking { dao.insertSegments(listOf(SegmentEntity(1, 0, 0, size.toLong(), size / 2L))) }
        dao.resumeTags[1] = tag(validator, path)
    }

    @Test fun singleConnectionDoesNotStitchAReplacedFile() {
        halfSingle("\"v1\"", "/get_file/1/ab/2.mp4/")
        serve(Site(new, etag = "\"v2\""))
        assertArrayEquals(new, fetch(job("/get_file/1/ab/2.mp4/")).getOrThrow().readBytes())
    }

    @Test fun singleConnectionStartsOverWhenTheNewLinkHasAnotherSize() {
        halfSingle("\"v1\"", "/get_file/1/old/2.mp4/")
        val longer = new + new.copyOf(10)
        serve(Site(longer, etag = null))
        assertArrayEquals(longer, fetch(job("/get_file/1/ab/2.mp4/")).getOrThrow().readBytes())
    }

    @Test fun singleConnectionKeepsItsBytesWhenRefused() {
        halfSingle("\"v1\"", "/get_file/1/ab/2.mp4/")
        serve(Site(old, status = 403))
        assertEquals(KvsResolver.LINK_EXPIRED, fetch(job("/get_file/1/ab/2.mp4/")).exceptionOrNull()!!.message)
        assertEquals(size / 2L, part().length())
        assertEquals(size / 2L, done())
    }

    // M1
    @Test fun presetsMatchTheDesktop() {
        assertEquals(0L, SpeedLimit.rateFor("full"))
        assertEquals(5L * 1024 * 1024, SpeedLimit.rateFor("half"))
        assertEquals(1536L * 1024, SpeedLimit.rateFor("quiet"))
    }

    @Test fun theBucketHandsOutBytesAtItsRate() {
        var now = 0L
        val bucket = TokenBucket { now }
        assertEquals(0L, bucket.take(1_000_000)) // unlimited
        bucket.setRate(1000)
        assertEquals(1000L, bucket.take(1000))
        now += 1_000_000_000
        assertEquals(500L, bucket.take(500))
        now += 10_000_000_000
        assertEquals(0L, bucket.take(250)) // a pause earns a quarter second of burst, no more
        assertEquals(100L, bucket.take(100))
        bucket.setRate(0)
        assertEquals(0L, bucket.take(1_000_000))
    }

    @Test fun downloadsObeyTheLimitTogether() {
        serve(Site(old))
        SpeedLimit.shared.setRate(4_000_000)
        val start = System.nanoTime()
        assertArrayEquals(old, fetch(job()).getOrThrow().readBytes())
        val ms = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start)
        assertTrue("took $ms ms", ms >= 400) // 2 MB at 4 MB/s is half a second
    }

    @Test fun ytDlpGetsTheLimitOnOneConnection() {
        val job = DownloadJob(url = "https://example.test/a", title = "a", destDir = "", segments = 8)
        val capped = YtDlpEngine.buildRequest(job, File("/w"), limitBytes = 1000).buildCommand()
        assertEquals("1000", capped[capped.indexOf("--limit-rate") + 1])
        assertEquals("1", capped[capped.indexOf("--concurrent-fragments") + 1])
        val free = YtDlpEngine.buildRequest(job, File("/w"), limitBytes = 0).buildCommand()
        assertTrue("--limit-rate" !in free)
        assertEquals("8", free[free.indexOf("--concurrent-fragments") + 1])
    }
}
