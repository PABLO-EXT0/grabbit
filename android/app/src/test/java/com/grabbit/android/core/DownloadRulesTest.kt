package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.prefs.CompressMode
import com.grabbit.android.service.DownloadManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DownloadRulesTest {
    private fun job(id: Long, kind: JobKind = JobKind.WEBVIEW, status: JobStatus = JobStatus.QUEUED, path: String? = null) =
        DownloadJob(id = id, url = "https://s/videos/$id/", title = "t$id", destDir = "", kind = kind, status = status, filePath = path)

    @Test fun webviewJobsFillAllSlots() {
        val q = (1L..5L).map { job(it) }
        assertEquals(listOf(1L, 2L, 3L), DownloadManager.pickStarts(q, emptySet(), 3).map { it.id })
        assertEquals(listOf(3L), DownloadManager.pickStarts(q, setOf(1L, 2L), 1).map { it.id })
    }

    @Test fun compressOnlyWhenPresetChosen() {
        assertFalse(DownloadRules.shouldCompressAfterDownload(CompressMode.OFF))
        assertTrue(DownloadRules.shouldCompressAfterDownload(CompressMode.SMALL))
    }

    @Test fun skipSetCoversQueuedFinishedAndRemoved() {
        val jobs = listOf(
            job(1, status = JobStatus.QUEUED),
            job(2, status = JobStatus.DONE, path = "/d/2.mp4"),
            job(3, status = JobStatus.DONE, path = "/d/3.mp4") // file deleted: may be downloaded again
        )
        val removed = listOf(DownloadRules.rememberEntry("https://s/videos/9/", "/d/9.mp4"), DownloadRules.rememberEntry("https://s/videos/8/", "/d/gone.mp4"))
        val skip = DownloadRules.skipUrls(jobs, removed) { it != "/d/3.mp4" && it != "/d/gone.mp4" }
        assertEquals(setOf("https://s/videos/1/", "https://s/videos/2/", "https://s/videos/9/"), skip)
    }

    @Test fun compressCandidatesAreFinishedExistingUncompressedVideos() {
        val jobs = listOf(
            job(1, status = JobStatus.DONE, path = "/d/a.mp4"),
            job(2, status = JobStatus.DONE, path = "/d/b.mp4"),
            job(3, status = JobStatus.DONE, path = "/d/c.zip"),
            job(4, status = JobStatus.RUNNING, path = "/d/d.mp4")
        )
        assertEquals(listOf(1L), DownloadRules.compressCandidates(jobs, setOf("/d/b.mp4")) { true }.map { it.id })
    }
}
