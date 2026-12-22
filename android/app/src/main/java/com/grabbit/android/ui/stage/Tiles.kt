package com.grabbit.android.ui.stage

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.roundToInt

/** A filled part of a file, from and to, each 0 to 1. */
data class Run(val start: Float, val stop: Float)

data class Cell(val left: Int, val top: Int, val width: Int, val height: Int)

/** The sums behind the mosaic: which tiles of a picture have arrived, and where they sit. */
object Tiles {
    val WHOLE = listOf(Run(0f, 1f))

    /** The filled parts of a file from its connections' offsets, in file order, neighbours joined. */
    fun runs(segments: List<SegmentEntity>, total: Long): List<Run> {
        if (total <= 0) return emptyList()
        val out = mutableListOf<LongArray>()
        for (s in segments.sortedBy { it.startByte }) {
            if (s.doneBytes <= 0) continue
            val stop = (s.startByte + s.doneBytes).coerceAtMost(total)
            val last = out.lastOrNull()
            if (last != null && s.startByte <= last[1]) last[1] = maxOf(last[1], stop)
            else out += longArrayOf(s.startByte, stop)
        }
        return out.map { Run((it[0].toDouble() / total).toFloat(), (it[1].toDouble() / total).toFloat()) }
    }

    /** By byte ranges where the job has segments, otherwise in order by percent. */
    fun filled(job: DownloadJob, segments: List<SegmentEntity>): List<Run> {
        if (job.status == JobStatus.DONE) return WHOLE
        if (segments.isNotEmpty() && job.totalBytes > 0) return runs(segments, job.totalBytes)
        val share = (job.progressPercent / 100f).coerceIn(0f, 1f)
        return if (share > 0f) listOf(Run(0f, share)) else emptyList()
    }

    /** Which of [count] tiles, each an equal share of the file, have fully arrived. */
    fun lit(filled: List<Run>, count: Int): BooleanArray {
        val on = BooleanArray(count)
        for (run in filled) {
            // A little tolerance, for the rounding of floats: 0.3 of 10 tiles is 3 whole tiles.
            val first = ceil(run.start * count - 1e-4).toInt().coerceAtLeast(0)
            val last = floor(run.stop * count + 1e-4).toInt().coerceAtMost(count)
            for (i in first until last) on[i] = true
        }
        return on
    }

    fun cell(index: Int, cols: Int, rows: Int, width: Int, height: Int): Cell {
        val col = index % cols
        val row = index / cols
        val left = (col.toFloat() * width / cols).roundToInt()
        val top = (row.toFloat() * height / rows).roundToInt()
        return Cell(
            left, top,
            ((col + 1f) * width / cols).roundToInt() - left,
            ((row + 1f) * height / rows).roundToInt() - top,
        )
    }

    /** Columns and rows that give square-ish tiles on a large picture of this shape. */
    fun grid(width: Int, height: Int): Pair<Int, Int> = when {
        height >= width * 1.5f -> 16 to 27
        height * 1.3f >= width -> 24 to 24
        else -> 32 to 18
    }

    /** The part of an image (left, top, width, height) that fills an area without distortion. */
    fun cover(imageWidth: Int, imageHeight: Int, width: Int, height: Int): Cell {
        val scale = maxOf(width.toFloat() / imageWidth, height.toFloat() / imageHeight)
        val w = (width / scale).roundToInt().coerceIn(1, imageWidth)
        val h = (height / scale).roundToInt().coerceIn(1, imageHeight)
        return Cell((imageWidth - w) / 2, (imageHeight - h) / 2, w, h)
    }

    /**
     * Where a whole image (left, top, width, height) sits when it must fit inside an area without cropping.
     * [centreY] is 0 at the top of the spare height, 0.5 in the middle, 1 at the bottom.
     */
    fun contain(imageWidth: Int, imageHeight: Int, width: Int, height: Int, centreY: Float = 0.5f): Cell {
        val scale = minOf(width.toFloat() / imageWidth, height.toFloat() / imageHeight)
        val w = (imageWidth * scale).roundToInt().coerceIn(1, width)
        val h = (imageHeight * scale).roundToInt().coerceIn(1, height)
        return Cell((width - w) / 2, ((height - h) * centreY).toInt(), w, h)
    }
}
