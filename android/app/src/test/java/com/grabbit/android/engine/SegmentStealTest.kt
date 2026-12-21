package com.grabbit.android.engine

import com.grabbit.android.data.model.SegmentEntity
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SegmentStealTest {

    private fun seg(idx: Int, start: Long, stop: Long?, done: Long = 0L) =
        SegmentEntity(jobId = 1, idx = idx, startByte = start, stopByte = stop, doneBytes = done)

    @Test fun takeoverSplitsTheSecondHalfOfWhatIsLeft() {
        // 1 MiB still owed after 0 bytes claimed: the thief gets the top half.
        assertEquals(512L * 1024, SegmentedDownloader.stealSplit(stop = 1024L * 1024, claimedEnd = 0L))
    }

    @Test fun takeoverNeedsAHalfOfAtLeastOneMinimumSegment() {
        val minSeg = SegmentedDownloader.MIN_SEGMENT
        // Remaining 2*MIN - 2: the half is just under the minimum, so nothing is taken.
        assertNull(SegmentedDownloader.stealSplit(stop = 2 * minSeg - 2, claimedEnd = 0L))
        // Remaining exactly 2*MIN: the half equals the minimum and is taken.
        assertEquals(minSeg, SegmentedDownloader.stealSplit(stop = 2 * minSeg, claimedEnd = 0L))
    }

    @Test fun splitNeverCutsIntoClaimedBytes() {
        val stop = 4L * 1024 * 1024
        val claimedEnd = 3L * 1024 * 1024
        val split = SegmentedDownloader.stealSplit(stop, claimedEnd)
        assertTrue(split != null && split >= claimedEnd && split < stop)
    }

    @Test fun coversFileAcceptsContiguousRangesInAnyIdxOrder() {
        val segments = listOf(seg(0, 0, 400), seg(2, 700, 1000), seg(1, 400, 700))
        assertTrue(SegmentedDownloader.coversFile(segments, 1000L))
    }

    @Test fun coversFileRejectsGapsAndShortTails() {
        assertFalse(SegmentedDownloader.coversFile(listOf(seg(0, 0, 400), seg(1, 500, 1000)), 1000L))
        assertFalse(SegmentedDownloader.coversFile(listOf(seg(0, 0, 400), seg(1, 400, 900)), 1000L))
        assertFalse(SegmentedDownloader.coversFile(listOf(seg(0, 0, null)), 1000L))
        assertFalse(SegmentedDownloader.coversFile(emptyList(), 1000L))
    }
}
