package com.grabbit.android.ui.river

import kotlin.math.max
import kotlin.math.min

/** What a download is doing on the page, which says how much room it gets. */
enum class Role { RUN, HELD }

/** A place on the page, in pixels. */
data class Place(val x: Float, val y: Float, val w: Float, val h: Float)

/** A spring at the top: how many of its site's downloads run, are held up, or wait. */
data class Source(val site: String, val run: Int, val held: Int, val wait: Int) {
    /** Its share of the width. */
    val weight: Float get() = if (run > 0) 1.62f else if (held > 0) 0.86f else 0.5f
}

/**
 * Where everything on Now stands, in pixels from the top left of the river: springs, the narrows, and the files
 * as islands down the right bank. The page is as tall as its files need and scrolls.
 */
class NowLayout(
    val width: Float,
    viewport: Float,
    val density: Float,
    fontScale: Float,
    roles: List<Role>,
    more: Boolean,
    /** One file is looked at closely: it alone is shown, larger. */
    val close: Boolean,
) {
    /** Lying down, or with the keyboard up, there is little height: everything moves up. */
    val low = viewport < 420 * density
    val k = min(width / density / 412f, if (low) 0.8f else viewport / density / 700f).coerceIn(0.8f, 1.3f) * density

    /** The unit the water is drawn in. */
    val unit = 0.64f * k
    val springY = (if (low) 62 else 82) * k
    val narrowsY = (if (low) 150 else 200) * k
    val narrowsX = width * if (width > 640 * density) 0.6f else 0.68f
    val gapFull = 124 * k
    val reach = 74 * k
    val stoneUp = 60 * k
    val stoneDown = 68 * k
    val stoneWide = 25 * k
    val margin = 16 * density
    private val picture = min(width * 0.33f, 230 * k)
    private val top = (if (low) 262 else 326) * k
    private val roomy = max(1f, 0.4f + 0.6f * fontScale)

    /** The picture of each file, in the order of the roles given. */
    val places: List<Place>

    /** Where the first thing after the files goes. */
    val end: Float
    val height: Float

    init {
        val held = roles.count { it == Role.HELD }
        val run = roles.size - held
        val heldHigh = max(72 * k, 72 * density * roomy)
        val tail = (if (more) 56 else 12) * density
        val least = max(112 * k, 112 * density * roomy)
        val spare = viewport - top - held * heldHigh - tail
        val runHigh = if (run == 0) least else (spare / run).coerceIn(least, least * 1.25f)
        var y = top
        places = if (close) {
            val w = min(width - 2 * margin, 226 * k * if (low) 0.8f else 1f)
            roles.map { Place((width - w) / 2, top - 44 * k, w, w * 9 / 16) }.also { y = top - 44 * k + w * 9 / 16 }
        } else {
            roles.map { role ->
                val w = if (role == Role.RUN) min(picture, (runHigh - 34 * k) * 16 / 9) else 48 * k * 16 / 9
                Place(width - margin - w, y, w, w * 9 / 16).also { y += if (role == Role.RUN) runHigh else heldHigh }
            }
        }
        end = y
        height = max(viewport, y + tail)
    }

    /** The space for words, left of the files and clear of the water running down to them. */
    val wordsWide: Float get() = width - 2 * margin - picture - 58 * k

    /** The right edge of the big number, just left of the bank. */
    val speedRight: Float get() = narrowsX - 0.62f * gapFull - stoneWide - 8 * k

    fun bankLeft(gap: Float) = narrowsX - 0.62f * gap
    fun bankRight(gap: Float) = narrowsX + 0.38f * gap

    /** Where the springs stand across the page: the busy ones on the right, over the narrows. */
    fun springs(sources: List<Source>): List<Place> {
        val sum = sources.sumOf { (it.weight + 0.7f).toDouble() }.toFloat()
        var at = width - margin
        return sources.map {
            val w = (it.weight + 0.7f) / sum * (width - 2 * margin)
            at -= w
            val r = (if (it.run > 0) 17f + 3 * min(4, it.run) else if (it.held > 0) 12f else 7f) * k
            Place(at + w / 2, springY, w, r)
        }
    }

    companion object {
        /** The most springs that have room for their names. */
        const val SPRINGS = 5

        /** The sites on the page, busiest first; those that only wait fill what room is left. */
        fun sources(run: List<String>, held: List<String>, wait: List<String>): List<Source> {
            val r = run.groupingBy { it }.eachCount()
            val h = held.groupingBy { it }.eachCount()
            val w = wait.groupingBy { it }.eachCount()
            return (r.keys + h.keys + w.keys).map { Source(it, r[it] ?: 0, h[it] ?: 0, w[it] ?: 0) }
                .sortedWith(compareByDescending<Source> { it.run }.thenByDescending { it.held }).take(SPRINGS)
        }

        /** The order of the streams in the narrows: neighbours change places, so that they cross on the way. */
        fun lanes(count: Int): IntArray = IntArray(count) { i ->
            if (i == 0) 0 else if (i % 2 == 1) (if (i + 1 < count) i + 1 else i) else i - 1
        }
    }
}
