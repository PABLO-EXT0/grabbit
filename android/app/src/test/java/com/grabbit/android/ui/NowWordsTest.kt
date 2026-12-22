package com.grabbit.android.ui

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.stage.Words
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class NowWordsTest {
    private fun job(id: Long, status: JobStatus) = DownloadJob(
        id = id, url = "https://a.example/clip.mp4", title = "t$id", destDir = "d",
        kind = JobKind.FILE, status = status, createdAt = id,
    )

    @Test
    fun stripHoldsUnfinishedJobsRunningFirst() {
        val jobs = listOf(job(1, JobStatus.DONE), job(2, JobStatus.FAILED), job(3, JobStatus.PAUSED),
            job(4, JobStatus.QUEUED), job(5, JobStatus.RUNNING))
        assertEquals(listOf(5L, 4L, 3L, 2L), Words.live(jobs, emptyList()).map { it.id })
    }

    @Test
    fun focusFallsBackToLiveThenNewestFinished() {
        val jobs = listOf(job(1, JobStatus.DONE), job(2, JobStatus.DONE), job(3, JobStatus.RUNNING))
        val live = Words.live(jobs, emptyList())
        assertEquals(1L, Words.focus(jobs, live, 1)?.id)
        assertEquals(3L, Words.focus(jobs, live, 99)?.id)
        assertEquals(2L, Words.focus(jobs.take(2), emptyList(), null)?.id)
        assertNull(Words.focus(emptyList(), emptyList(), null))
    }

    @Test
    fun linesArePlain() {
        val running = job(1, JobStatus.RUNNING).copy(totalBytes = 2048, downloadedBytes = 1024, progressPercent = 50f)
        assertEquals("MP4, 1.0 KB of 2.0 KB, 8 connections", Words.facts(running, 8))
        assertEquals("Waiting for Wi-Fi", Words.state(job(1, JobStatus.QUEUED), heldForWifi = true))
        assertEquals("Site busy", Words.state(job(1, JobStatus.FAILED).copy(error = "Site busy")))
        assertEquals("MP4", Words.label(running))
        assertEquals("AUDIO", Words.label(running.copy(kind = JobKind.YTDLP, maxHeight = 0)))
    }
}
