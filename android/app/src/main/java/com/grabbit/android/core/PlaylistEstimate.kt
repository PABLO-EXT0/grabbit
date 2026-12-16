package com.grabbit.android.core

import java.math.BigDecimal
import java.math.RoundingMode
import com.grabbit.android.engine.PlaylistEntry

/** Lightweight playlist estimate. It uses only flat-list metadata and never resolves media URLs. */
data class PlaylistEstimate(val bytes: Long, val unknownCount: Int) {
    val approximate: Boolean get() = true
}

data class PlaylistBudgetSelection(
    val entries: List<PlaylistEntry>,
    val bytes: Long,
    val unknownCount: Int,
    val duplicateCount: Int,
    val downloadedCount: Int
)

object PlaylistEstimateCalculator {
    /** Parses a decimal-GB budget (1 GB = 1,000,000,000 bytes), rejecting zero and overflow. */
    fun parseBudgetBytes(text: String): Long? = runCatching {
        val gb = text.trim().toBigDecimal()
        if (gb <= BigDecimal.ZERO) return null
        gb.multiply(BigDecimal("1000000000"))
            .setScale(0, RoundingMode.DOWN)
            .longValueExact()
            .takeIf { it > 0L }
    }.getOrNull()

    /**
     * Selects in playlist order, skipping duplicate URLs, already-downloaded entries, and entries
     * whose duration cannot be estimated. Stops at the first known entry that would exceed budget.
     * Estimates are bitrate heuristics, not a cap on actual downloaded bytes.
     */
    fun selectWithinBudget(
        entries: List<PlaylistEntry>,
        maxHeight: Int?,
        budgetBytes: Long
    ): PlaylistBudgetSelection {
        val selected = mutableListOf<PlaylistEntry>()
        val seen = mutableSetOf<String>()
        var bytes = 0L
        var unknown = 0
        var duplicates = 0
        var downloaded = 0
        val bitrate = assumedBitrate(maxHeight)
        for (entry in entries) {
            if (!seen.add(entry.url)) {
                duplicates++
                continue
            }
            if (entry.alreadyDownloaded) {
                downloaded++
                continue
            }
            val seconds = entry.durationSec?.takeIf { it > 0 }
            if (seconds == null) {
                unknown++
                continue
            }
            val itemBytes = (seconds.toDouble() * bitrate / 8.0)
                .coerceAtMost(Long.MAX_VALUE.toDouble()).toLong()
            if (itemBytes > budgetBytes - bytes) break
            bytes += itemBytes
            selected += entry
        }
        return PlaylistBudgetSelection(selected, bytes, unknown, duplicates, downloaded)
    }

    /** Keeps input order and skips ineligible items without pulling later items into the requested count. */
    fun selectFirst(entries: List<PlaylistEntry>, count: Int): List<PlaylistEntry> =
        entries.take(count.coerceAtLeast(0)).filterNot { it.alreadyDownloaded }

    /** Assumed total media bitrate in bits/second; intentionally conservative, approximate defaults. */
    fun assumedBitrate(maxHeight: Int?): Long = when {
        maxHeight == Quality.AUDIO -> 160_000L
        maxHeight == 2160 -> 12_000_000L
        maxHeight == 1080 -> 5_000_000L
        maxHeight == 720 -> 3_000_000L
        maxHeight == 480 -> 1_500_000L
        maxHeight == 360 -> 800_000L
        else -> 5_000_000L // Best / unknown defaults
    }

    fun calculate(entries: List<PlaylistEntry>, maxHeight: Int?): PlaylistEstimate {
        val bitrate = assumedBitrate(maxHeight)
        var bytes = 0L
        var unknown = 0
        entries.forEach { entry ->
            val seconds = entry.durationSec?.takeIf { it > 0 }
            if (seconds == null) {
                unknown++
            } else {
                val estimated = seconds.toDouble() * bitrate / 8.0
                val itemBytes = estimated.coerceAtMost(Long.MAX_VALUE.toDouble()).toLong()
                bytes = if (itemBytes > Long.MAX_VALUE - bytes) Long.MAX_VALUE else bytes + itemBytes
            }
        }
        return PlaylistEstimate(bytes, unknown)
    }
}
