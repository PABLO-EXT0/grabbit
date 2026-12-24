package com.grabbit.android.ui.river

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity

/** One connection's part of the file and its speed, worked out from the rows the engine keeps. */
internal class PartMeter {
    private val done = HashMap<Int, Long>()
    private val rate = HashMap<Int, Float>()
    private var at = 0L

    var parts: List<Part> = emptyList()
        private set
    var speeds: LongArray = LongArray(0)
        private set

    fun read(rows: List<SegmentEntity>, total: Long, now: Long) {
        if (rows.isEmpty() || total <= 0) {
            parts = emptyList()
            speeds = LongArray(0)
            return
        }
        val sorted = rows.sortedBy { it.startByte }
        val seconds = (now - at) / 1000f
        if (seconds >= 0.2f) {
            for (row in sorted) {
                val before = done.put(row.idx, row.doneBytes) ?: continue
                if (at == 0L) continue
                val speed = ((row.doneBytes - before) / seconds).coerceAtLeast(0f)
                rate[row.idx] = rate[row.idx]?.let { it + (speed - it) * 0.5f } ?: speed
            }
            at = now
        }
        parts = sorted.map { row ->
            val stop = row.stopByte ?: total
            val long = (stop - row.startByte).coerceAtLeast(1)
            Part(row.startByte / total.toFloat(), (stop / total.toFloat()).coerceAtMost(1f), (row.doneBytes / long.toFloat()).coerceIn(0f, 1f))
        }
        speeds = LongArray(sorted.size) { i ->
            val row = sorted[i]
            if (parts[i].done >= 1f) 0L else (rate[row.idx] ?: 0f).let { if (it < 200f) 0L else it.toLong() }
        }
    }
}

/** What Now shows: the running ones, those held up, and how many more of these there are. */
internal class Cast(val run: List<DownloadJob>, val held: List<DownloadJob>, val more: Int, val waiting: Int) {
    val all = run + held

    companion object {
        /**
         * [settling] are downloads that were told to run or have just finished: they keep their place although the
         * engine has them waiting, or done.
         */
        fun of(jobs: List<DownloadJob>, settling: Set<Long>, close: Long?): Cast {
            // This runs at every step of every download, and thousands may be waiting: the queue is only counted.
            val run = jobs.filter {
                it.status == JobStatus.RUNNING || (it.id in settling && (it.status == JobStatus.QUEUED || it.status == JobStatus.DONE))
            }
            val held = jobs.filter { it.status == JobStatus.PAUSED || it.status == JobStatus.FAILED }.sortedBy { it.id }
            val room = if (run.isEmpty()) 6 else 4
            val shown = held.take(room).toMutableList()
            held.firstOrNull { it.id == close && it !in shown }?.let(shown::add)
            return Cast(
                run.sortedBy { it.id }, shown, held.size - shown.size,
                jobs.count { it.status == JobStatus.QUEUED && it.id !in settling },
            )
        }
    }
}

/** The big number and its unit: "4.2" and "MB/s". */
internal fun speedWords(bytes: Long): Pair<String, String> {
    val (value, unit) = when {
        bytes >= 1024L * 1024 * 1024 -> bytes / (1024f * 1024 * 1024) to "GB/s"
        bytes >= 1000L * 1024 -> bytes / (1024f * 1024) to "MB/s"
        else -> bytes / 1024f to "KB/s"
    }
    val text = if (value >= 9.95f || unit == "KB/s") Math.round(value).toString()
    else String.format(java.util.Locale.US, "%.1f", value)
    return text to unit
}

/** "40 s left", "12 min left", "2 h 5 min left". */
internal fun leftWords(downloaded: Long, total: Long, speed: Long): String? {
    if (speed <= 0 || total <= 0 || downloaded >= total) return null
    val seconds = (total - downloaded) / speed
    return when {
        seconds < 60 -> "$seconds s left"
        seconds < 3600 -> "${(seconds + 30) / 60} min left"
        seconds < 36_000 -> "${seconds / 3600} h ${seconds / 60 % 60} min left"
        seconds < 360_000 -> "${seconds / 3600} h left"
        else -> "Days left"
    }
}

/** True for a download whose size nobody has said. */
internal fun unknownSize(job: DownloadJob) = job.totalBytes <= 0 && job.progressPercent <= 0f

/** Its bytes are all here; it is being put together. */
internal fun finishing(job: DownloadJob) =
    job.status == JobStatus.RUNNING && job.kind != JobKind.WEBVIEW && job.progressPercent >= 99.95f
