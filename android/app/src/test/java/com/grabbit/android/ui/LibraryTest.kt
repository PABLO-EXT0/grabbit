package com.grabbit.android.ui

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.screens.LibraryOrder
import com.grabbit.android.ui.screens.LibraryType
import com.grabbit.android.ui.screens.libraryCounts
import com.grabbit.android.ui.screens.libraryJobs
import org.junit.Assert.assertEquals
import org.junit.Test

class LibraryTest {
    private fun job(id: Long, file: String, status: JobStatus = JobStatus.DONE) = DownloadJob(
        id = id, url = "https://a.example/$file", title = file, destDir = "d",
        filePath = "Downloads/$file", status = status, createdAt = id, totalBytes = 10 - id,
    )

    @Test
    fun theWallHoldsFinishedFilesByTypeAndOrder() {
        val jobs = listOf(job(1, "b.mp4"), job(2, "a.mp3"), job(3, "c.zip"), job(4, "d.mp4", JobStatus.RUNNING))
        fun ids(type: LibraryType = LibraryType.ALL, query: String = "", order: LibraryOrder = LibraryOrder.NEWEST) =
            libraryJobs(jobs, type, null, query, order).map { it.id }
        assertEquals(listOf(3L, 2L, 1L), ids())
        assertEquals(listOf(1L), ids(LibraryType.VIDEO))
        assertEquals(listOf(2L), ids(LibraryType.AUDIO))
        assertEquals(listOf(3L), ids(LibraryType.ARCHIVE))
        assertEquals(emptyList<Long>(), ids(LibraryType.OTHER))
        assertEquals(listOf(2L), ids(query = "a.mp"))
        assertEquals(listOf(2L, 1L, 3L), ids(order = LibraryOrder.NAME))
        assertEquals(listOf(1L, 2L, 3L), ids(order = LibraryOrder.LARGEST))
    }

    @Test
    fun theChipsCountEveryFileOnce() {
        val done = listOf("b.mp4", "a.mp3", "c.zip", "d.pdf", "e.bin", "f.mp4").mapIndexed { i, f -> job(i + 1L, f) }
        val counts = libraryCounts(done)
        assertEquals(6, counts[LibraryType.ALL])
        assertEquals(2, counts[LibraryType.VIDEO])
        assertEquals(1, counts[LibraryType.OTHER])
        assertEquals(6, counts.filterKeys { it != LibraryType.ALL }.values.sum())
    }
}
