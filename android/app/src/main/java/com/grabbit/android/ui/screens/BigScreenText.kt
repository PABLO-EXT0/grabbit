package com.grabbit.android.ui.screens

import com.grabbit.android.core.Categories

/** Plain wording of the Big screen pages, kept apart from the composables so it can be tested. */

internal fun plural(n: Int, one: String, many: String = one + "s"): String = "$n ${if (n == 1) one else many}"

/** "3 running, 2 waiting": zero counts are left out. */
internal fun countsLine(running: Int, waiting: Int, paused: Int, failed: Int): String =
    listOf(running to "running", waiting to "waiting", paused to "paused", failed to "failed")
        .filter { it.first > 0 }
        .joinToString(", ") { "${it.first} ${it.second}" }

/** What a site that pushed back says; [waitMs] is null while the site is fine. */
internal fun busyLine(waitMs: Long?): String? = when {
    waitMs == null -> null
    waitMs <= 0L -> "Site busy, taking one at a time"
    else -> "Site busy, trying again in ${(waitMs + 999) / 1000} s"
}

internal fun playlistSummary(total: Int, have: Int): String =
    plural(total, "video") + if (have > 0) ", $have you already have" else ""

/** "About 4.2 GB"; says so when some or all videos have no length to estimate from. */
internal fun estimateLine(selected: Int, bytes: Long, unknown: Int): String = when {
    selected == 0 -> "Nothing picked"
    unknown >= selected -> "Size not known"
    unknown > 0 -> "About ${Categories.formatBytes(bytes)}, $unknown not counted"
    else -> "About ${Categories.formatBytes(bytes)}"
}

/** The qualities worth offering as a choice: only when the found videos differ. Highest first. */
internal fun qualityChoices(labels: List<String?>): List<String> {
    val known = labels.filterNotNull().distinct()
        .sortedByDescending { if (it == "4K") 2160 else it.removeSuffix("p").toIntOrNull() ?: 0 }
    return if (known.size >= 2) known else emptyList()
}

internal fun compressStateLine(state: String?, size: String): String = when {
    state == null -> size
    state == "Waiting…" -> "Waiting, $size"
    state == "Compressing…" -> "Compressing now, $size"
    state.startsWith("Compressed (-") ->
        "Made ${state.substringAfter("(-").substringBefore(')')} smaller, now $size"
    state.startsWith("Not smaller") -> "Not smaller, kept the original"
    else -> state
}

/** Settings search: every word typed must appear among the setting's [words]. */
internal fun settingMatches(query: String, words: String): Boolean =
    query.trim().split(' ').all { words.contains(it, ignoreCase = true) }
