package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.ZoneOffset

class JobListTest {
    private val day = 24 * 60 * 60 * 1000L
    private val now = 10 * day + 1000

    private fun job(id: Long, title: String, status: JobStatus, size: Long, age: Long, url: String = "https://www.a.test/$id") =
        DownloadJob(id = id, url = url, title = title, destDir = "", status = status, totalBytes = size, createdAt = now - age)

    private val jobs = listOf(
        job(1, "beta", JobStatus.DONE, 10, 0).copy(filePath = "Downloads/Grabbit/Video/beta.mp4"),
        job(2, "Alpha", JobStatus.FAILED, 30, day),
        job(3, "gamma", JobStatus.PAUSED, 20, 5 * day, "https://b.test:8443/x?q=1").copy(kind = JobKind.FILE),
        job(4, "delta", JobStatus.RUNNING, -1, 6 * day)
    )

    private fun ids(prefs: ListPrefs, query: String = "") = JobList.visible(jobs, prefs, query).map { it.id }

    @Test fun filtersByStatusTypeSiteAndText() {
        assertEquals(listOf(4L, 3L), ids(ListPrefs(status = StatusFilter.ACTIVE)))
        assertEquals(listOf(2L), ids(ListPrefs(status = StatusFilter.FAILED)))
        assertEquals(listOf(3L), ids(ListPrefs(type = "Other")))
        assertEquals(listOf(3L), ids(ListPrefs(site = "b.test")))
        assertEquals("a.test", JobList.siteOf(jobs[0]))
        assertEquals(listOf(2L), ids(ListPrefs(), "alph"))
        assertEquals(listOf(3L), ids(ListPrefs(), "b.test"))
    }

    @Test fun sortsBothWaysWithOrWithoutActiveFirst() {
        assertEquals(listOf(4L, 3L, 1L, 2L), ids(ListPrefs()))
        assertEquals(listOf(1L, 2L, 3L, 4L), ids(ListPrefs(activeFirst = false)))
        assertEquals(listOf(2L, 1L, 4L, 3L), ids(ListPrefs(sort = SortKey.NAME, ascending = true, activeFirst = false)))
        assertEquals(listOf(2L, 3L, 1L, 4L), ids(ListPrefs(sort = SortKey.SIZE, activeFirst = false)))
    }

    @Test fun activeTabPutsActiveRowsFirstWithoutSiteOrder() {
        val queuedThenRunning = listOf(
            job(1, "one", JobStatus.QUEUED, 0, 0),
            job(2, "two", JobStatus.RUNNING, 0, 0)
        )
        assertEquals(listOf(2L, 1L), JobList.activeTabOrder(queuedThenRunning, emptyList(), activeFirst = true).map { it.id })
    }

    @Test fun activeTabKeepsSitePriorityAsSecondaryKey() {
        val mixed = listOf(
            job(1, "a-run", JobStatus.RUNNING, 0, 0, "https://a.test/1"),
            job(2, "b-queue", JobStatus.QUEUED, 0, 0, "https://b.test/2"),
            job(3, "b-run", JobStatus.RUNNING, 0, 0, "https://b.test/3"),
            job(4, "a-queue", JobStatus.QUEUED, 0, 0, "https://a.test/4")
        )
        val order = listOf("b.test", "a.test")
        assertEquals(listOf(3L, 1L, 2L, 4L), JobList.activeTabOrder(mixed, order, activeFirst = true).map { it.id })
        assertEquals(listOf(2L, 3L, 1L, 4L), JobList.activeTabOrder(mixed, order, activeFirst = false).map { it.id })
    }

    @Test fun headingsFollowTheSort() {
        fun headings(prefs: ListPrefs) = JobList.sections(JobList.visible(jobs, prefs, ""), prefs, now, ZoneOffset.UTC)
            .map { it.first to it.second.size }
        assertEquals(listOf("Active" to 2, "Today" to 1, "Yesterday" to 1), headings(ListPrefs()))
        assertEquals(listOf("Active" to 2, null to 2), headings(ListPrefs(sort = SortKey.NAME)))
        assertEquals(
            listOf("Today" to 1, "Yesterday" to 1, "Earlier" to 2),
            headings(ListPrefs(activeFirst = false))
        )
    }
}
