package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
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
}
