package com.grabbit.android.service

import android.net.wifi.WifiManager
import com.grabbit.android.core.InBrowser
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.engine.VideoCompressor
import com.grabbit.android.engine.YtDlpEngine
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

class TaskBookTest {
    @get:Rule val temp = TemporaryFolder()

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    @Test fun aResumedJobWaitsUntilItsStoppedTaskHasReallyEnded() = runBlocking {
        val book = TaskBook(scope)
        val release = CompletableDeferred<Unit>()
        val entered = CompletableDeferred<Unit>()
        val second = CompletableDeferred<Unit>()
        book.mutex.withLock {
            book.start(1) {
                entered.complete(Unit)
                // Like a blocking yt-dlp run: cancelling does not end it.
                withContext(NonCancellable) { release.await() }
            }
        }
        entered.await()
        book.stop(1)
        book.mutex.withLock { book.start(1) { second.complete(Unit) } }
        delay(100)
        assertFalse(second.isCompleted)
        release.complete(Unit)
        withTimeout(5_000) { second.await() }
    }

    @Test fun aPauseWaitsForTheQueuePickingAJobAndThenStopsIt() = runBlocking {
        val book = TaskBook(scope)
        var status = "QUEUED"
        val picking = CompletableDeferred<Unit>()
        val pump = scope.launch {
            book.mutex.withLock {
                picking.complete(Unit)
                delay(100) // between reading the queue and starting the job
                status = "RUNNING"
                book.start(1) { awaitCancellation() }
            }
        }
        picking.await()
        book.mutex.withLock {
            book.stop(1)
            status = "PAUSED"
        }
        pump.join()
        assertEquals("PAUSED", status)
        assertEquals(0, book.size)
    }

    @Test fun aKillIsRepeatedUntilTheProcessThatStartedLateIsGone() = runBlocking {
        val registered = AtomicBoolean()
        val killed = AtomicBoolean()
        val ignored = AtomicInteger()
        val started = CompletableDeferred<Unit>()
        val task = launch(Dispatchers.IO) {
            YtDlpEngine.stoppable(kill = { if (registered.get()) killed.set(true) else ignored.incrementAndGet() }) { stopped ->
                started.complete(Unit)
                // Still resolving: there is no process for a kill to reach yet.
                while (ignored.get() == 0) Thread.sleep(10)
                assertTrue(stopped())
                registered.set(true)
                while (!killed.get()) Thread.sleep(10)
            }
        }
        started.await()
        withTimeout(5_000) { task.cancelAndJoin() }
        assertTrue(killed.get())
    }

    @Test fun aFinishedRunKeepsItsResultAndIsNeverKilled() = runBlocking {
        val kills = AtomicInteger()
        assertEquals("saved", YtDlpEngine.stoppable(kill = { kills.incrementAndGet() }) { "saved" })
        assertEquals(0, kills.get())
    }

    @Test fun theSweepRemovesOnlyWhatNothingWillComeBackFor() = runBlocking {
        val root = temp.newFolder("staging")
        for (name in listOf("job_1", "job_2", "compress-99", "other")) {
            File(root, name).mkdirs()
            File(root, "$name/download.part").writeText("x")
        }
        sweepStagingDir(root) { it == 1L }
        assertEquals(listOf("job_1", "other"), root.list()!!.sorted())
    }

    private fun job(id: Long, kind: JobKind = JobKind.WEBVIEW, error: String? = null, status: JobStatus = JobStatus.RUNNING) =
        DownloadJob(id = id, url = "http://h.test/$id", title = "t", destDir = "", kind = kind, status = status, error = error)

    private fun needs(
        pending: List<DownloadJob> = emptyList(), active: Set<Long> = emptySet(), held: Boolean = false,
        offline: Boolean = false, compressing: Boolean = false, tabWaitExpired: Boolean = false
    ) = DownloadManager.needsService(pending, active, held, offline, compressing, tabWaitExpired)

    @Test fun theServiceStaysForACompressionWhenTheQueueIsEmpty() {
        assertFalse(needs())
        assertTrue(needs(compressing = true))
    }

    @Test fun theServiceStaysWhileQueuedJobsWaitForTheNetwork() {
        val queued = listOf(job(1, JobKind.FILE, status = JobStatus.QUEUED))
        assertTrue(needs(queued, offline = true))
        assertFalse(needs(queued))
    }

    @Test fun jobsThatOnlyWaitForATabLetTheServiceGoAfterAWhile() {
        val waiting = job(1, error = InBrowser.waitingText("h.test"))
        assertTrue(DownloadManager.onlyWaitingForTab(listOf(waiting)))
        assertFalse(DownloadManager.onlyWaitingForTab(listOf(waiting, job(2, JobKind.FILE))))
        assertFalse(DownloadManager.onlyWaitingForTab(listOf(job(2))))
        assertFalse(DownloadManager.onlyWaitingForTab(emptyList()))
        assertTrue(needs(listOf(waiting), setOf(1L)))
        assertFalse(needs(listOf(waiting), setOf(1L), tabWaitExpired = true))
    }

    @Test fun anInstallerThatCannotOpenDoesNotCrashTheApp() {
        var refused = false
        InstallReceiver.guarded({ throw SecurityException("background start") }) { refused = true }
        assertTrue(refused)
    }

    @Test fun theWifiLockIsNotTheOneThatOnlyWorksOnScreen() {
        assertFalse(DownloadService.WIFI_LOCK_MODE == WifiManager.WIFI_MODE_FULL_LOW_LATENCY)
    }

    @Test fun onlyVideosAreCompressedAfterDownloading() {
        assertTrue(VideoCompressor.isVideo("Downloads/Grabbit/Video/a.MKV"))
        assertFalse(VideoCompressor.isVideo("Downloads/Grabbit/Audio/a.m4a"))
        assertFalse(VideoCompressor.isVideo("Downloads/Grabbit/a"))
    }
}
