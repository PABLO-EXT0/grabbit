package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.service.SiteQueueOps
import org.junit.Assert.assertEquals
import org.junit.Test

class SitePriorityTest {
    private fun job(id: Long, url: String, pageUrl: String? = null, status: JobStatus = JobStatus.QUEUED) =
        DownloadJob(
            id = id,
            url = url,
            title = "job-$id",
            destDir = "Downloads/Grabbit",
            status = status,
            pageUrl = pageUrl
        )

    @Test
    fun normalizeSiteHostStripsSchemeWwwPortAndPath() {
        assertEquals("example.com", SiteQueueOps.normalizeSiteHost("https://www.Example.COM:8443/video/123?ref=abc"))
        assertEquals("sub.example.com", SiteQueueOps.normalizeSiteHost("http://sub.example.com/path#frag"))
        assertEquals("example.com", SiteQueueOps.normalizeSiteHost("WWW.example.com/foo"))
        assertEquals("example.org", SiteQueueOps.normalizeSiteHost("  Example.ORG  "))
        assertEquals("", SiteQueueOps.normalizeSiteHost("   "))
    }

    @Test
    fun siteRankIsCaseInsensitiveAndOffsetsUnknownHosts() {
        val order = listOf("Alpha.com", "www.beta.org", "gamma.net")
        assertEquals(0, SiteQueueOps.siteRank("alpha.com", order))
        assertEquals(1, SiteQueueOps.siteRank("WWW.BETA.ORG", order))
        assertEquals(2, SiteQueueOps.siteRank("https://gamma.net/watch?v=1", order))
        assertEquals(order.size + 1000, SiteQueueOps.siteRank("unknown.test", order))
        assertEquals(order.size + 1000, SiteQueueOps.siteRank("", order))
    }

    @Test
    fun sortBySitePriorityOrdersByRankThenFifoId() {
        val jobs = listOf(
            job(10, "https://other.test/1"),
            job(2, "https://www.beta.org/a"),
            job(5, "https://alpha.com/b"),
            job(1, "https://other.test/2"),
            job(4, "https://BETA.org/c"),
            job(3, "https://cdn.example.net/file.mp4", pageUrl = "https://www.alpha.com/page")
        )
        val sorted = SiteQueueOps.sortBySitePriority(jobs, listOf("alpha.com", "beta.org"))
        assertEquals(listOf(3L, 5L, 2L, 4L, 1L, 10L), sorted.map { it.id })
    }

    @Test
    fun sortBySitePriorityFallsBackToFifoIdWhenOrderIsEmpty() {
        val jobs = listOf(
            job(9, "https://c.test/9"),
            job(3, "https://a.test/3"),
            job(6, "https://b.test/6")
        )
        val sorted = SiteQueueOps.sortBySitePriority(jobs, emptyList())
        assertEquals(listOf(3L, 6L, 9L), sorted.map { it.id })
    }

    @Test
    fun pickStartsRunsThreeSameSiteJobsWhenDefaultSiteConcurrentIsZero() {
        val jobs = listOf(
            job(1, "https://same.test/1").copy(kind = JobKind.YTDLP),
            job(2, "https://same.test/2").copy(kind = JobKind.YTDLP),
            job(3, "https://same.test/3").copy(kind = JobKind.YTDLP),
            job(4, "https://same.test/4").copy(kind = JobKind.YTDLP)
        )
        val picked = DownloadManager.pickStarts(
            pending = jobs,
            active = emptySet(),
            slots = 3,
            defaultSiteConcurrent = 0
        )
        assertEquals(listOf(1L, 2L, 3L), picked.map { it.id })
    }

    @Test
    fun pickStartsCapsSlowSiteAtOneWhileFastSiteRunsThree() {
        val jobs = listOf(
            job(1, "https://slow.test/1").copy(kind = JobKind.YTDLP),
            job(2, "https://slow.test/2").copy(kind = JobKind.FILE),
            job(3, "https://fast.test/1").copy(kind = JobKind.YTDLP),
            job(4, "https://fast.test/2").copy(kind = JobKind.YTDLP),
            job(5, "https://fast.test/3").copy(kind = JobKind.YTDLP)
        )
        val picked = DownloadManager.pickStarts(
            pending = jobs,
            active = emptySet(),
            slots = 5,
            siteConcurrency = mapOf("slow.test" to 1),
            defaultSiteConcurrent = 0
        )
        assertEquals(listOf(1L, 3L, 4L, 5L), picked.map { it.id })
    }

    @Test
    fun pickStartsHonorsDefaultSiteConcurrentOfTwo() {
        val jobs = listOf(
            job(1, "https://a.test/1").copy(kind = JobKind.FILE),
            job(2, "https://a.test/2").copy(kind = JobKind.YTDLP),
            job(3, "https://a.test/3").copy(kind = JobKind.FILE),
            job(4, "https://b.test/1").copy(kind = JobKind.YTDLP),
            job(5, "https://b.test/2").copy(kind = JobKind.YTDLP),
            job(6, "https://b.test/3").copy(kind = JobKind.FILE)
        )
        val picked = DownloadManager.pickStarts(
            pending = jobs,
            active = emptySet(),
            slots = 6,
            defaultSiteConcurrent = 2
        )
        assertEquals(listOf(1L, 2L, 4L, 5L), picked.map { it.id })
    }
}
