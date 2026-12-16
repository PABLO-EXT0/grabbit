package com.grabbit.android.core

import com.grabbit.android.data.model.JobKind
import com.grabbit.android.engine.PlaylistEntry
import org.junit.Assert.assertEquals
import org.junit.Test

class PlaylistEstimateCalculatorTest {
    private fun entry(duration: Long?) = PlaylistEntry(
        number = 1, url = "https://example.test/video", title = "test", durationSec = duration,
        ext = "mp4", kind = JobKind.FILE, alreadyDownloaded = false
    )

    @Test fun estimatesDurationAtSelectedQualityAndCountsUnknowns() {
        val estimate = PlaylistEstimateCalculator.calculate(listOf(entry(60), entry(null)), 720)
        assertEquals(22_500_000L, estimate.bytes) // 60 s × 3 Mbps ÷ 8
        assertEquals(1, estimate.unknownCount)
    }

    @Test fun audioUsesAudioBitrate() {
        assertEquals(1_200_000L, PlaylistEstimateCalculator.calculate(listOf(entry(60)), Quality.AUDIO).bytes)
    }

    @Test fun firstNUsesOriginalOrderAndDoesNotReplaceAlreadyDownloadedEntries() {
        val entries = listOf(
            entry(10).copy(number = 1, url = "one"),
            entry(10).copy(number = 2, url = "two", alreadyDownloaded = true),
            entry(10).copy(number = 3, url = "three"),
            entry(10).copy(number = 4, url = "four")
        )
        assertEquals(listOf("one", "three"), PlaylistEstimateCalculator.selectFirst(entries, 3).map { it.url })
    }

    @Test fun parsesDecimalGbBudgetAndRejectsZeroInvalidAndOverflow() {
        assertEquals(1_500_000_000L, PlaylistEstimateCalculator.parseBudgetBytes("1.5"))
        assertEquals(null, PlaylistEstimateCalculator.parseBudgetBytes("0"))
        assertEquals(null, PlaylistEstimateCalculator.parseBudgetBytes("-1"))
        assertEquals(null, PlaylistEstimateCalculator.parseBudgetBytes("abc"))
        assertEquals(null, PlaylistEstimateCalculator.parseBudgetBytes("999999999999999999999"))
    }

    @Test fun storageBudgetSkipsUnknownAndDuplicatesButStopsAtFirstKnownOverBudget() {
        val entries = listOf(
            entry(10).copy(url = "first"),
            entry(null).copy(url = "unknown"),
            entry(10).copy(url = "first"), // duplicate is not counted twice
            entry(10).copy(url = "downloaded", alreadyDownloaded = true),
            entry(30).copy(url = "too-large"),
            entry(1).copy(url = "later") // must not be pulled in after the first over-budget item
        )
        val result = PlaylistEstimateCalculator.selectWithinBudget(entries, 720, 5_000_000L)
        assertEquals(listOf("first"), result.entries.map { it.url })
        assertEquals(3_750_000L, result.bytes)
        assertEquals(1, result.unknownCount)
        assertEquals(1, result.duplicateCount)
        assertEquals(1, result.downloadedCount)
    }

    @Test fun storageBudgetDoesNotSelectAnItemThatWouldExceedBudget() {
        val result = PlaylistEstimateCalculator.selectWithinBudget(listOf(entry(60)), 720, 22_499_999L)
        assertEquals(emptyList<PlaylistEntry>(), result.entries)
        assertEquals(0L, result.bytes)
    }
}
