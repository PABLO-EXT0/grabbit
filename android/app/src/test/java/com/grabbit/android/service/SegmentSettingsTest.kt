package com.grabbit.android.service

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SegmentSettingsTest {
    private fun job(
        status: JobStatus = JobStatus.QUEUED,
        downloaded: Long = 0L,
        progress: Float = 0f,
        filePath: String? = null
    ) = DownloadJob(
        id = 1, url = "https://example.com/a.bin", title = "a", destDir = "",
        kind = JobKind.FILE, status = status, downloadedBytes = downloaded,
        progressPercent = progress, filePath = filePath
    )

    @Test fun clampsToOneThroughThirtyTwo() {
        assertEquals(1, DownloadManager.clampSegments(0))
        assertEquals(1, DownloadManager.clampSegments(-5))
        assertEquals(16, DownloadManager.clampSegments(16))
        assertEquals(32, DownloadManager.clampSegments(40))
    }

    @Test fun queuedAndPausedUntouchedJobsCanChange() {
        assertTrue(DownloadManager.canChangeSegments(job(JobStatus.QUEUED)))
        assertTrue(DownloadManager.canChangeSegments(job(JobStatus.PAUSED)))
    }

    @Test fun startedOrFinishedJobsCannotChange() {
        for (status in listOf(JobStatus.RUNNING, JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED)) {
            assertFalse(status.name, DownloadManager.canChangeSegments(job(status)))
        }
    }

    @Test fun jobsWithProgressOrFileCannotChange() {
        assertFalse(DownloadManager.canChangeSegments(job(JobStatus.PAUSED, downloaded = 1L)))
        assertFalse(DownloadManager.canChangeSegments(job(JobStatus.PAUSED, progress = 3f)))
        assertFalse(DownloadManager.canChangeSegments(job(JobStatus.QUEUED, filePath = "/x.bin")))
    }

    @Test fun jobWithSegmentRowsCannotChange() {
        assertFalse(DownloadManager.canChangeSegments(job(JobStatus.PAUSED), hasSegmentRows = true))
        assertTrue(DownloadManager.canChangeSegments(job(JobStatus.QUEUED), hasSegmentRows = false))
    }
}
