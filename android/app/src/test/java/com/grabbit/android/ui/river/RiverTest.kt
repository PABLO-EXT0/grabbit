package com.grabbit.android.ui.river

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import com.grabbit.android.engine.SpeedLimit
import com.grabbit.android.ui.screens.dropSizes
import com.grabbit.android.ui.screens.lengthWords
import com.grabbit.android.ui.screens.sizeWords
import com.grabbit.android.ui.screens.waitingLine
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class RiverTest {
    private fun job(id: Long, status: JobStatus, site: String = "a.example", percent: Float = 0f, total: Long = -1) =
        DownloadJob(id = id, url = "https://$site/$id.mp4", title = "Clip $id", destDir = "", status = status, kind = JobKind.FILE, progressPercent = percent, totalBytes = total)

    private fun layout(w: Float = 412f, h: Float = 700f, roles: List<Role>, density: Float = 2f, font: Float = 1f, more: Boolean = false, close: Boolean = false) =
        NowLayout(w * density, h * density, density, font, roles, more, close)

    // ---------- where things stand ----------

    @Test fun `files stand below the narrows, one under the other, inside the page`() {
        for ((w, h) in listOf(412f to 700f, 320f to 430f, 860f to 280f, 600f to 900f)) for (n in 0..8) {
            val roles = List(n) { if (it < 5) Role.RUN else Role.HELD }
            val at = layout(w, h, roles)
            assertEquals(n, at.places.size)
            var y = at.narrowsY + at.stoneDown
            for (p in at.places) {
                assertTrue("$w x $h, $n", p.y >= y && p.x > at.margin && p.x + p.w <= at.width)
                y = p.y + p.h
            }
            assertTrue(at.height >= y && at.height >= h * 2)
        }
    }

    @Test fun `the words keep clear of the files, and there is room for the number`() {
        for (w in listOf(320f, 360f, 412f, 600f, 860f)) {
            val at = layout(w, 640f, listOf(Role.RUN))
            assertTrue(at.margin + at.wordsWide < at.places[0].x)
            assertTrue(at.wordsWide >= 120 * 2)
            assertTrue(at.speedRight >= 120 * 2 && at.speedRight < at.bankLeft(at.gapFull) - at.stoneWide)
        }
    }

    @Test fun `larger letters get taller rows`() {
        val roles = listOf(Role.RUN, Role.RUN, Role.RUN, Role.HELD)
        val plain = layout(roles = roles)
        val large = layout(roles = roles, font = 2f)
        assertTrue(large.places[1].y - large.places[0].y > plain.places[1].y - plain.places[0].y)
        assertTrue(large.height > plain.height)
    }

    @Test fun `springs share the width in order, the busiest on the right`() {
        val sources = NowLayout.sources(listOf("b", "a", "a"), listOf("c"), List(9) { "w$it" } + "a")
        assertEquals(listOf("a", "b", "c"), sources.take(3).map { it.site })
        assertEquals(NowLayout.SPRINGS, sources.size)
        assertEquals(Source("a", 2, 0, 1), sources[0])
        val at = layout(roles = listOf(Role.RUN))
        val places = at.springs(sources)
        for (i in 1 until places.size) assertTrue(places[i].x + places[i].w / 2 <= places[i - 1].x - places[i - 1].w / 2 + 0.1f)
        assertTrue(places.last().x - places.last().w / 2 >= at.margin - 0.1f)
    }

    @Test fun `neighbours change places in the narrows, and nobody is lost`() {
        for (n in 0..7) {
            val order = IntArray(8) { it }
            crossOver(order, n)
            assertEquals((0 until n).toList(), order.take(n).sorted())
            if (n == 5) assertEquals(listOf(0, 2, 1, 4, 3), order.take(5))
        }
    }

    // ---------- the banks ----------

    @Test fun `the banks are the speed limit, and the other way round`() {
        assertEquals(1f, Banks.opening(0), 0f)
        assertEquals("full", Banks.preset(1f))
        for (name in listOf("full", "half", "quiet")) assertEquals(name, Banks.preset(Banks.opening(SpeedLimit.rateFor(name))))
        val limit = 9_000_000L
        val own = Banks.preset(Banks.opening(limit))
        assertTrue(abs(SpeedLimit.rateFor(own) - limit) < 10_000)
        assertTrue(Banks.opening(1_000_000) < Banks.opening(8_000_000))
        assertTrue(Banks.limit(0f) > 0) // never quite shut: a limit of 0 would mean none
    }

    @Test fun `a limit of its own is kept, nonsense is full speed`() {
        val own = SpeedLimit.preset(3_000_000)
        assertEquals(own, SpeedLimit.known(own))
        assertEquals(3_000_000L, SpeedLimit.rateFor(own))
        for (bad in listOf(null, "", "own-", "own-x", "own--5", "own-1", "fast")) assertEquals("full", SpeedLimit.known(bad))
        assertEquals("half", SpeedLimit.known(" Half "))
    }

    // ---------- the water ----------

    @Test fun `each working connection is a strand`() {
        val out = FloatArray(8)
        strandWidths(longArrayOf(100, 0, 100, 100), out)
        assertEquals(3, out.count { it > 0 })
        assertEquals(out[0], out[1], 0.001f)
        strandWidths(longArrayOf(900, 100), out)
        assertTrue(out[0] > out[1] && out[1] > 0f)
        strandWidths(LongArray(16) { 50 }, out)
        assertTrue(out.all { abs(it - 1f) < 0.001f })
        strandWidths(LongArray(0), out)
        assertTrue(out.all { it == 0.92f })
    }

    @Test fun `a swipe finds where it crosses the stream`() {
        val x = FloatArray(11) { 100f }
        val y = FloatArray(11) { it * 10f }
        assertEquals(0.25f, crossing(x, y, 50f, 25f, 150f, 25f), 0.001f)
        assertEquals(-1f, crossing(x, y, 50f, 25f, 90f, 25f), 0f)   // stops short
        assertEquals(-1f, crossing(x, y, 50f, 200f, 150f, 200f), 0f) // passes below its end
        assertEquals(-1f, crossing(x, y, 90f, 10f, 90f, 80f), 0f)   // runs beside it
    }

    @Test fun `a cut leaves both ends, and the water stays between the banks`() {
        val bed = Bed().apply {
            narrowsY = 200f; reach = 74f; bankLeft = 200f; bankRight = 260f; stoneUp = 60f; stoneDown = 68f; stoneWide = 25f; unit = 0.64f
        }
        val s = Stream(3).apply { fromX = 120f; fromY = 60f; laneX = 230f; toX = 300f; toY = 500f; up = 60f; down = 50f; flow = 100f }
        repeat(60) { s.step(0.016f, bed, true) }
        for (st in s.strands) for (k in 0 until POINTS) if (abs(st.y[k] - 200f) < 20) assertTrue(st.x[k] in 199f..261f)
        val low = s.split(0.6f)
        assertEquals(0.6f, s.head, 0f)
        assertEquals(0.6f, low.tail, 0f)
        assertTrue(s.free)
        low.step(0.016f, bed, true)
        assertTrue(low.top > 250f)
    }

    @Test fun `parts show how full and how fast each connection is`() {
        val meter = PartMeter()
        fun rows(a: Long, b: Long) = listOf(SegmentEntity(1, 1, 500, 1000, b), SegmentEntity(1, 0, 0, 500, a))
        meter.read(rows(100, 500), 1000, 1000)
        assertEquals(listOf(Part(0f, 0.5f, 0.2f), Part(0.5f, 1f, 1f)), meter.parts)
        assertArrayEquals(longArrayOf(0, 0), meter.speeds)
        meter.read(rows(400, 500), 1000, 2000)
        assertArrayEquals(longArrayOf(300, 0), meter.speeds) // a part that is done gives no water
        meter.read(emptyList(), 1000, 3000)
        assertTrue(meter.parts.isEmpty())
    }

    // ---------- what is shown ----------

    @Test fun `now shows running ones, then those held up, and counts the rest`() {
        val jobs = listOf(job(9, JobStatus.RUNNING), job(3, JobStatus.DONE), job(4, JobStatus.CANCELLED), job(5, JobStatus.QUEUED), job(6, JobStatus.DONE)) +
            (20L..29L).map { job(it, if (it % 2 == 0L) JobStatus.PAUSED else JobStatus.FAILED) } + job(1, JobStatus.RUNNING)
        val cast = Cast.of(jobs, emptySet(), null)
        assertEquals(listOf(1L, 9L), cast.run.map { it.id })
        assertEquals(4, cast.held.size)
        assertEquals(6, cast.more)
        assertEquals(1, cast.waiting)
        val settling = Cast.of(jobs, setOf(5L, 6L), 29L)
        assertEquals(listOf(1L, 5L, 6L, 9L), settling.run.map { it.id })
        assertTrue(settling.held.any { it.id == 29L })
        assertEquals(0, settling.waiting)
    }

    @Test fun `the queue is listed in the order it starts in`() {
        val jobs = listOf(job(1, JobStatus.QUEUED, "b.example"), job(2, JobStatus.QUEUED, "a.example"), job(3, JobStatus.QUEUED, "c.example"), job(4, JobStatus.PAUSED))
        assertEquals(listOf(4L, 1L, 2L, 3L), waitingLine(jobs, emptyList(), emptyList()).map { it.id })
        assertEquals(listOf(4L, 3L, 2L, 1L), waitingLine(jobs, listOf("a.example"), listOf(3L)).map { it.id })
    }

    @Test fun `short words`() {
        assertEquals("4.2" to "MB/s", speedWords((4.2 * 1024 * 1024).toLong()))
        assertEquals("58" to "MB/s", speedWords(58L * 1024 * 1024))
        assertEquals("740" to "KB/s", speedWords(740L * 1024))
        assertEquals("40 s left", leftWords(0, 40, 1))
        assertEquals("2 h 5 min left", leftWords(0, 7500, 1))
        assertEquals(null, leftWords(0, -1, 5))
        assertEquals("30 min", lengthWords(1800))
        assertEquals("1.6 GB", sizeWords((1.6 * 1024 * 1024 * 1024).toLong()))
        assertEquals("304 MB", sizeWords(304L * 1024 * 1024))
        assertEquals("YouTube", siteName("youtube.com"))
        assertEquals("Ubuntu", siteName("releases.ubuntu.com"))
        assertEquals("Example", siteName("www.example.co.uk"))
        assertEquals("10.0.2.2", siteName("10.0.2.2"))
    }

    @Test fun `drops are as large as the files, by area`() {
        val r = dropSizes(listOf(400, 100, 1))
        assertEquals(r[0], r[1] * 2, 0.01f)
        assertEquals(4f, r[2], 0f)
        assertEquals(emptyList<Float>(), dropSizes(emptyList()))
    }
}
