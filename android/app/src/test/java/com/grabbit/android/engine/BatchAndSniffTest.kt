package com.grabbit.android.engine

import com.grabbit.android.core.Quality
import com.grabbit.android.core.SniffFilter
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.DownloadManager
import com.grabbit.android.service.SpacedGate
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class BatchAndSniffTest {
    private fun job(id: Long, kind: JobKind) =
        DownloadJob(id = id, url = "http://127.0.0.1/$id", title = "t", destDir = "", kind = kind)

    @Test fun atMostTwoPageDownloadsButDirectFilesStillFillSlots() {
        val queued = listOf(job(1, JobKind.YTDLP), job(2, JobKind.YTDLP), job(3, JobKind.YTDLP), job(4, JobKind.FILE))
        assertEquals(listOf(1L, 2L, 4L), DownloadManager.pickStarts(queued, emptySet(), 5).map { it.id })
        assertEquals(listOf(4L), DownloadManager.pickStarts(queued, setOf(1L, 2L), 5).map { it.id })
        assertEquals(listOf(1L), DownloadManager.pickStarts(queued, emptySet(), 1).map { it.id })
    }

    @Test fun serviceStaysForQueuedOrRunningInBrowserJobs() {
        assertTrue(DownloadManager.keepServiceFor(listOf(job(1, JobKind.WEBVIEW)), held = false))
        assertFalse(DownloadManager.keepServiceFor(listOf(job(1, JobKind.WEBVIEW)), held = true))
        assertFalse(DownloadManager.keepServiceFor(listOf(job(1, JobKind.FILE)), held = false))
        assertFalse(DownloadManager.keepServiceFor(emptyList(), held = false))
    }

    @Test fun onlyUntouchedQueuedVideoSourcesCanChangeQuality() {
        val queued = job(1, JobKind.YTDLP)
        assertTrue(DownloadManager.canChangeQueuedQuality(queued))
        val stream = queued.copy(kind = JobKind.STREAM, url = "http://h.test/master.m3u8")
        assertTrue(DownloadManager.canChangeQueuedQuality(stream))
        assertFalse(DownloadManager.canChangeQueuedQuality(queued.copy(kind = JobKind.FILE)))
        assertFalse(DownloadManager.canChangeQueuedQuality(stream.copy(url = "http://h.test/movie.mp4")))
        assertFalse(DownloadManager.canChangeQueuedQuality(queued.copy(status = JobStatus.RUNNING)))
        assertFalse(DownloadManager.canChangeQueuedQuality(queued.copy(downloadedBytes = 1)))
        assertFalse(DownloadManager.canChangeQueuedQuality(queued.copy(progressPercent = 1f)))
        assertFalse(DownloadManager.canChangeQueuedQuality(queued.copy(filePath = "old.mp4")))
    }

    @Test fun pausedQualityKeepsUntouchedJobsAndCopiesPartialsWithoutChangingTheOriginal() {
        val paused = job(1, JobKind.YTDLP).copy(status = JobStatus.PAUSED, maxHeight = 1080)
        assertTrue(DownloadManager.canChangeQueuedQuality(paused))
        val partial = paused.copy(downloadedBytes = 250, progressPercent = 25f, totalBytes = 1000)
        assertTrue(DownloadManager.canRequestQualityChange(partial))
        assertFalse(DownloadManager.canChangeQueuedQuality(partial))
        assertFalse(DownloadManager.canRequestQualityChange(paused.copy(kind = JobKind.FILE)))
        assertFalse(DownloadManager.canRequestQualityChange(paused.copy(status = JobStatus.RUNNING)))
        assertFalse(DownloadManager.canRequestQualityChange(paused.copy(status = JobStatus.DONE)))
        val copy = DownloadManager.newQualityCopy(partial, 480)
        assertEquals(0L, copy.id)
        assertEquals(JobStatus.QUEUED, copy.status)
        assertEquals(480, copy.maxHeight)
        assertEquals(0L, copy.downloadedBytes)
        assertEquals(250L, partial.downloadedBytes)
        assertEquals(JobStatus.PAUSED, partial.status)
        assertEquals(1080, partial.maxHeight)
    }

    @Test fun qualityRedownloadIsANewJobAndKeepsSourceSettings() {
        val saved = job(5, JobKind.YTDLP).copy(
            status = JobStatus.DONE, title = "example.mp4",
            filePath = "Downloads/Grabbit/example.mp4",
            destDir = "Playlist", totalBytes = 100, downloadedBytes = 100, progressPercent = 100f,
            maxHeight = 1080, categorize = false, pageUrl = "http://h.test/page"
        )
        val copy = requireNotNull(DownloadManager.qualityRedownload(saved, 480))
        assertEquals(0L, copy.id)
        assertEquals(JobStatus.QUEUED, copy.status)
        assertEquals(480, copy.maxHeight)
        assertEquals("example", copy.title)
        assertEquals(saved.destDir, copy.destDir)
        assertEquals(saved.pageUrl, copy.pageUrl)
        assertFalse(copy.categorize)
        assertEquals(0L, copy.downloadedBytes)
        assertNull(copy.filePath)
        assertEquals("Downloads/Grabbit/example.mp4", saved.filePath)
        assertNull(requireNotNull(DownloadManager.qualityRedownload(saved, Quality.BEST)).maxHeight)
        assertNull(DownloadManager.qualityRedownload(saved.copy(kind = JobKind.FILE), 480))
    }

    @Test fun startsAreSpacedApart() = runBlocking {
        var now = 1_000_000L
        val starts = mutableListOf<Long>()
        val gate = SpacedGate(5_000, clock = { now }, sleep = { now += it })
        List(3) { async { gate.pass(); starts += now } }.awaitAll()
        assertEquals(listOf(1_000_000L, 1_005_000L, 1_010_000L), starts)
    }

    @Test fun sniffedFragmentsAndPreviewsAreJunk() {
        val junk = listOf(
            "http://h.test/v/seg-12-v1-a1.mp4", "http://h.test/v/segment_3.m4a", "http://h.test/v/chunk7.webm",
            "http://h.test/v/init.mp4", "http://h.test/v/init-stream0.mp4",
            "http://h.test/v/a.mp4?bytestart=0&byteend=999", "http://h.test/v/a.mp4?range=0-999",
            "http://h.test/v/preview.mp4", "http://h.test/v/123_preview.webm", "http://h.test/previews/123.mp4",
            "http://h.test/thumbs/123.mp4", "http://h.test/v/sprite.webm"
        )
        val real = listOf(
            "http://h.test/v/movie.mp4", "http://h.test/v/master.m3u8", "http://h.test/v/manifest.mpd",
            "http://h.test/v/segment-1.m3u8", "http://h.test/v/initial_d.mp4", "http://h.test/v/previewing-spring.mp4",
            "http://h.test/v/a.mp4?token=preview", "http://preview.test/v/a.mp4"
        )
        junk.forEach { assertTrue(it, SniffFilter.isJunk(it)) }
        real.forEach { assertFalse(it, SniffFilter.isJunk(it)) }
    }

    @Test fun playableCodecsArePreferred() {
        val command = YtDlpEngine.buildRequest(job(1, JobKind.YTDLP), File("/w")).buildCommand()
        assertEquals("vcodec:h264,lang,quality,res,fps,hdr:12,acodec:aac", command[command.indexOf("-S") + 1])
    }
}
