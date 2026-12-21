package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.engine.SegmentedDownloader
import com.grabbit.android.service.DownloadManager
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HostPacerTest {
    private var now = 1_000_000L
    private var draw = 0.5  // 0.5 = no jitter
    private val pacer = HostPacer(clock = { now }, rng = { draw })

    @Test fun firstStartIsImmediateThenGapsAreSpaced() {
        assertEquals(0L, pacer.reserve("a.test", 5_000))
        assertEquals(5_000L, pacer.reserve("a.test", 5_000))
        assertEquals(10_000L, pacer.reserve("a.test", 5_000))
    }

    @Test fun jitterStaysWithinThirtyPercent() {
        draw = 0.0; assertEquals(3_500L, pacer.jittered(5_000))
        draw = 0.999999; assertTrue(pacer.jittered(5_000) in 6_499L..6_500L)
        draw = 0.5; assertEquals(5_000L, pacer.jittered(5_000))
        repeat(200) {
            val p = HostPacer(rng = { Math.random() })
            assertTrue(p.jittered(10_000) in 7_000L..13_000L)
        }
    }

    @Test fun limitedWidensTwiceWithMinimumAndCap() {
        pacer.limited("a.test")
        assertEquals(2_000L, pacer.gapMs("a.test"))
        pacer.limited("a.test")
        assertEquals(4_000L, pacer.gapMs("a.test"))
        repeat(10) { pacer.limited("a.test") }
        assertEquals(HostPacer.GAP_MAX_MS, pacer.gapMs("a.test"))
        pacer.limited("b.test", baseGapMs = 5_000)
        assertEquals(10_000L, pacer.gapMs("b.test", 5_000))
    }

    @Test fun retryAfterIsHonoured() {
        pacer.limited("a.test", retryAfterMs = 30_000)
        assertEquals(30_000L, pacer.waitMs("a.test"))
        assertEquals(30_000L, pacer.reserve("a.test"))
        now += 30_000
        // huge Retry-After is clamped to 10 min and the gap to GAP_MAX
        pacer.limited("c.test", retryAfterMs = 3_600_000)
        assertEquals(600_000L, pacer.waitMs("c.test"))
        assertEquals(HostPacer.GAP_MAX_MS, pacer.gapMs("c.test"))
    }

    @Test fun gapShrinksSlowlyAfterFiveSuccesses() {
        repeat(4) { pacer.limited("a.test") }  // 2, 4, 8, 16 s
        assertEquals(16_000L, pacer.gapMs("a.test"))
        repeat(4) { pacer.success("a.test") }
        assertEquals(16_000L, pacer.gapMs("a.test"))
        pacer.success("a.test")
        assertEquals(8_000L, pacer.gapMs("a.test"))
        repeat(5) { pacer.success("a.test") }
        assertEquals(4_000L, pacer.gapMs("a.test"))
        repeat(5 * 6) { pacer.success("a.test") }
        assertFalse(pacer.widened("a.test"))
        assertEquals(0L, pacer.gapMs("a.test"))
    }

    @Test fun limitedResetsTheSuccessStreak() {
        pacer.limited("a.test")
        repeat(4) { pacer.success("a.test") }
        pacer.limited("a.test")
        repeat(4) { pacer.success("a.test") }
        assertEquals(4_000L, pacer.gapMs("a.test"))
    }

    @Test fun hostsAreIsolatedAndWwwIsIgnored() {
        pacer.limited("slow.test", retryAfterMs = 20_000)
        assertTrue(pacer.widened("www.slow.test"))
        assertEquals(1, pacer.cap("slow.test", 2))
        assertFalse(pacer.widened("fast.test"))
        assertEquals(2, pacer.cap("fast.test", 2))
        assertEquals(0L, pacer.reserve("fast.test"))
        assertEquals(0L, pacer.waitMs("fast.test"))
    }

    @Test fun slowRepliesWidenButNormalOnesDoNot() {
        repeat(4) { assertFalse(pacer.reply("a.test", 300)) }
        assertTrue(pacer.reply("a.test", 5_000))
        assertTrue(pacer.widened("a.test"))
        assertEquals(2_000L, pacer.gapMs("a.test"))
        assertFalse(pacer.reply("b.test", 5_000))  // too few samples to call it slow
    }

    @Test fun passSleepsTheReservedWait() = runBlocking {
        val starts = mutableListOf<Long>()
        List(3) {
            async { Pacing.pass("h.test", 5_000, pacer, sleep = { now += it }); starts += now }
        }.awaitAll()
        assertEquals(listOf(1_000_000L, 1_005_000L, 1_010_000L), starts)
        Pacing.pass(null, 5_000, pacer, sleep = { error("not paced") })
    }

    @Test fun pushbackErrorsAreRecognisedAndRetryAfterRead() {
        assertTrue(Pacing.isPushback("HTTP 429 Too Many Requests (retry-after 7)"))
        assertTrue(Pacing.isPushback("ERROR: HTTP Error 403: Forbidden"))
        assertFalse(Pacing.isPushback("HTTP 404"))
        assertFalse(Pacing.isPushback("connection reset"))
        Pacing.report("a.test", "HTTP 429 (retry-after 7)", 0L, pacer)
        assertEquals(7_000L, pacer.waitMs("a.test"))
        Pacing.report("b.test", "timeout", 0L, pacer)
        assertFalse(pacer.widened("b.test"))
    }

    private fun job(id: Long, url: String, kind: JobKind = JobKind.YTDLP) =
        DownloadJob(id = id, url = url, title = "t", destDir = "", kind = kind, status = JobStatus.QUEUED)

    @Test fun startsAreCappedPerHostWhileWidenedOnly() {
        val queue = listOf(
            job(1, "https://slow.test/a", JobKind.FILE), job(2, "https://slow.test/b", JobKind.FILE),
            job(3, "https://fast.test/a", JobKind.FILE), job(4, "https://fast.test/b", JobKind.FILE)
        )
        assertEquals(listOf(1L, 2L, 3L, 4L), DownloadManager.pickStarts(queue, emptySet(), 9, pacer).map { it.id })
        pacer.limited("slow.test")
        assertEquals(listOf(1L, 3L, 4L), DownloadManager.pickStarts(queue, emptySet(), 9, pacer).map { it.id })
        // slow.test already has one running: the second waits, the other site is untouched
        assertEquals(listOf(3L, 4L), DownloadManager.pickStarts(queue, setOf(1L), 9, pacer).map { it.id })
    }

    @Test fun pageJobsAreHeldToTwoPerHostNotTwoOverall() {
        val queue = listOf(
            job(1, "https://a.test/1"), job(2, "https://a.test/2"), job(3, "https://a.test/3"),
            job(4, "https://b.test/1"), job(5, "https://b.test/2")
        )
        assertEquals(
            listOf(1L, 2L, 4L, 5L),
            DownloadManager.pickStarts(queue, emptySet(), 9, pacer, defaultSiteConcurrent = 2).map { it.id }
        )
    }

    @Test fun queuedLinkIsReadAgainWhenItHasWaitedLongEnough() {
        val page = "https://k.test/videos/123/some-title/"
        val fresh = job(1, "https://k.test/get_file/1/x.mp4/", JobKind.FILE).copy(pageUrl = page, createdAt = now)
        assertFalse(SegmentedDownloader.needsFreshLinkAtStart(fresh, now + 5_000))
        assertTrue(SegmentedDownloader.needsFreshLinkAtStart(fresh, now + SegmentedDownloader.STALE_LINK_MS))
        // a plain direct link, or a job already part-way, is left alone
        assertFalse(SegmentedDownloader.needsFreshLinkAtStart(fresh.copy(pageUrl = null), now + 600_000))
        assertFalse(SegmentedDownloader.needsFreshLinkAtStart(fresh.copy(downloadedBytes = 10), now + 600_000))
    }
}
