package com.grabbit.android.ui

import com.grabbit.android.ui.screens.busyLine
import com.grabbit.android.ui.screens.compressStateLine
import com.grabbit.android.ui.screens.countsLine
import com.grabbit.android.ui.screens.estimateLine
import com.grabbit.android.ui.screens.playlistSummary
import com.grabbit.android.ui.screens.qualityChoices
import com.grabbit.android.ui.stage.Leader
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BigScreenTextTest {
    @Test
    fun countsLeaveOutZeros() {
        assertEquals("2 running, 1 failed", countsLine(2, 0, 0, 1))
        assertEquals("", countsLine(0, 0, 0, 0))
    }

    @Test
    fun busySiteCountsDownInWholeSeconds() {
        assertNull(busyLine(null))
        assertEquals("Site busy, trying again in 12 s", busyLine(11_200))
        assertEquals("Site busy, taking one at a time", busyLine(0))
    }

    @Test
    fun playlistSaysWhatYouAlreadyHave() {
        assertEquals("28 videos, 3 you already have", playlistSummary(28, 3))
        assertEquals("1 video", playlistSummary(1, 0))
    }

    @Test
    fun estimateOwnsUpToUnknownLengths() {
        assertEquals("Nothing picked", estimateLine(0, 0, 0))
        assertEquals("Size not known", estimateLine(2, 0, 2))
        assertEquals("About 2.0 KB, 1 not counted", estimateLine(3, 2048, 1))
        assertEquals("About 2.0 KB", estimateLine(3, 2048, 0))
    }

    @Test
    fun qualityIsOfferedOnlyWhenVideosDiffer() {
        assertEquals(emptyList<String>(), qualityChoices(listOf("720p", "720p", null)))
        assertEquals(listOf("4K", "1080p", "480p"), qualityChoices(listOf("480p", "4K", null, "1080p")))
    }

    @Test
    fun compressStatesAreWords() {
        assertEquals("12 MB", compressStateLine(null, "12 MB"))
        assertEquals("Waiting, 12 MB", compressStateLine("Waiting…", "12 MB"))
        assertEquals("Made 40% smaller, now 12 MB", compressStateLine("Compressed (-40%)", "12 MB"))
        assertEquals("Not smaller, kept the original", compressStateLine("Not smaller — kept original", "12 MB"))
        assertEquals("Failed: File missing", compressStateLine("Failed: File missing", "12 MB"))
    }

    @Test
    fun aSiteKeepsItsTones() {
        assertEquals(Leader.tone("example.com"), Leader.tone("example.com"))
        assertEquals(Leader.tone("direct"), Leader.tone(""))
    }
}
