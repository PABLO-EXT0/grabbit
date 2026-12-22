package com.grabbit.android.ui

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import com.grabbit.android.ui.stage.Cell
import com.grabbit.android.ui.stage.Run
import com.grabbit.android.ui.stage.Tiles
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class TilesTest {
    private fun job(status: JobStatus, percent: Float, total: Long = 1000) =
        DownloadJob(url = "https://a.example/v.mp4", title = "v", destDir = "d", status = status,
            progressPercent = percent, totalBytes = total)

    private fun segment(index: Int, start: Long, stop: Long, done: Long) = SegmentEntity(1, index, start, stop, done)

    @Test
    fun eachConnectionFillsItsOwnPart() {
        val runs = Tiles.runs(listOf(segment(0, 0, 500, 200), segment(1, 500, 1000, 100)), 1000)
        assertEquals(listOf(Run(0f, 0.2f), Run(0.5f, 0.6f)), runs)
        val on = Tiles.lit(runs, 10)
        assertArrayEquals(booleanArrayOf(true, true, false, false, false, true, false, false, false, false), on)
    }

    @Test
    fun finishedNeighboursLeaveNoHoleBetweenThem() {
        // The boundary at 450 falls inside a tile of 0.4 to 0.5.
        val runs = Tiles.runs(listOf(segment(1, 450, 1000, 550), segment(0, 0, 450, 450)), 1000)
        assertEquals(listOf(Run(0f, 1f)), runs)
        assertEquals(10, Tiles.lit(runs, 10).count { it })
    }

    @Test
    fun withoutSegmentsTilesFillInOrderByPercent() {
        val filled = Tiles.filled(job(JobStatus.RUNNING, 30f), emptyList())
        assertEquals(3, Tiles.lit(filled, 10).count { it })
        assertEquals(emptyList<Run>(), Tiles.filled(job(JobStatus.QUEUED, 0f), emptyList()))
        assertEquals(Tiles.WHOLE, Tiles.filled(job(JobStatus.DONE, 0f), emptyList()))
        // An unknown size cannot place byte ranges.
        assertEquals(listOf(Run(0f, 0.5f)), Tiles.filled(job(JobStatus.RUNNING, 50f, -1), listOf(segment(0, 0, 9, 5))))
    }

    @Test
    fun tilesCoverThePictureWithoutGaps() {
        val cells = (0 until 16 * 27).map { Tiles.cell(it, 16, 27, 411, 866) }
        assertEquals(411 * 866, cells.sumOf { it.width * it.height })
        assertEquals(411, cells.last().left + cells.last().width)
        assertEquals(866, cells.last().top + cells.last().height)
    }

    @Test
    fun gridFollowsTheShape() {
        assertEquals(16 to 27, Tiles.grid(411, 866))
        assertEquals(24 to 24, Tiles.grid(400, 400))
        assertEquals(32 to 18, Tiles.grid(1600, 900))
    }

    @Test
    fun coverCropsTheMiddle() {
        val cell = Tiles.cover(1600, 900, 450, 900)
        assertEquals(575, cell.left)
        assertEquals(450, cell.width)
        assertEquals(900, cell.height)
    }

    @Test
    fun containKeepsTheWholeImageInsideTheArea() {
        // A 16:9 picture on a tall phone screen: full width, centred with bars above and below.
        assertEquals(Cell(0, 323, 450, 253), Tiles.contain(1600, 900, 450, 900))
        // A tall picture on a wide area: full height, centred with bars at the sides.
        assertEquals(Cell(125, 0, 50, 100), Tiles.contain(100, 200, 300, 100))
        // centreY moves the picture within the spare height: top, 30 percent of the way, bottom.
        assertEquals(Cell(0, 0, 450, 253), Tiles.contain(1600, 900, 450, 900, 0f))
        assertEquals(Cell(0, 194, 450, 253), Tiles.contain(1600, 900, 450, 900, 0.3f))
        assertEquals(Cell(0, 647, 450, 253), Tiles.contain(1600, 900, 450, 900, 1f))
    }
}
