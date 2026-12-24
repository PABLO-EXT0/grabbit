package com.grabbit.android.ui.common

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.Ink
import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/**
 * A calm piece of the river: eight strands of water loosely twisted, running from edge to edge. Everything
 * about it follows from the time and the place, so it can be drawn at any moment without having run before.
 * All lengths are in dp until they are drawn.
 */
class Rope(seed: Int) {
    private class Strand(random: Random, index: Int) {
        val a = index / STRANDS.toFloat() * TAU + (random.nextFloat() - 0.5f) * 0.7f
        val b = random.nextFloat() * TAU
        val c = random.nextFloat() * TAU
        val k = 0.75f + random.nextFloat() * 0.5f
        val body = BODY[index] * (0.85f + random.nextFloat() * 0.3f)
        val tone = TONES[index]
        val y = FloatArray(POINTS)
        val half = FloatArray(POINTS)
    }

    private val phase = Random(seed).nextFloat() * 9f
    private val strands = Random(seed * 31 + 7).let { r -> List(STRANDS) { Strand(r, it) } }
    private val path = Path()
    private val lines = Path()

    private var pushX = 0f
    private var pushAt = -100f

    /** A touch at [x] dp: a wave runs both ways from it and dies down. */
    fun push(x: Float, seconds: Float) {
        pushX = x
        pushAt = seconds
    }

    /** How far the middle of the water lies from its rest at [x] dp. */
    fun sway(x: Float, seconds: Float): Float {
        val turn = seconds * 0.3f + phase
        var y = 4.2f * sin(x * 0.012f - turn * 2.1f) + 2.2f * sin(x * 0.023f - turn * 3.1f + phase)
        val since = seconds - pushAt
        if (since in 0f..2.5f) {
            val reach = (if (x > pushX) x - pushX else pushX - x) - since * 190f
            y += 9f * exp(-since * 1.9f) * exp(-reach * reach / 2600f) * sin(since * 11f + 0.6f)
        }
        return y
    }

    /** Draws the water across the whole width, its middle at [middle] px. [inks] take turns among the strands. */
    fun DrawScope.draw(seconds: Float, middle: Float, inks: List<Ink>, glint: Color) {
        if (inks.isEmpty()) return
        val dp = 1.dp.toPx()
        val width = size.width / dp
        val step = (width + 2 * OVER) / (POINTS - 1)
        val turn = seconds * 0.3f + phase
        val run = seconds * 26f
        for (s in strands) for (i in 0 until POINTS) {
            val x = -OVER + step * i
            val angle = s.a + x * 0.0092f - turn * 1.5f
            val swell = 1f + 0.3f * sin(x * 0.012f - turn * 1.5f + phase * 3)
            s.y[i] = sway(x, seconds) +
                (0.8f * sin(angle) + 0.27f * sin(s.b + x * 0.017f * s.k - turn * 2.4f)) * SPREAD * swell
            val facing = 0.5f + 0.5f * sin(angle * 0.5f + s.c)
            s.half[i] = THICK * s.body * (0.42f + 0.8f * facing)
        }
        lines.rewind()
        for (order in ORDER) {
            val s = strands[order]
            val ink = inks[order % inks.size]
            ribbon(s, step, dp, middle) { -1f }
            drawPath(path, tone(ink, s.tone), alpha = 0.92f)
            // A darker side that slides along with the current.
            ribbon(s, step, dp, middle) { x -> 0.25f + 0.55f * sin(s.c + (x - run) * 0.017f) }
            drawPath(path, tone(ink, s.tone + 1), alpha = 0.8f)
            var x = -OVER
            for (i in 0 until POINTS) {
                val y = middle + (s.y[i] - s.half[i] * (0.45f - 0.2f * sin(s.b + x * 0.011f - turn))) * dp
                if (i == 0) lines.moveTo(x * dp, y) else lines.lineTo(x * dp, y)
                x += step
            }
        }
        drawPath(lines, glint, alpha = 0.55f, style = Stroke(0.9f * dp, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }

    /** The band of a strand from [top], a share of its half thickness (-1 is the upper edge), to its lower edge. */
    private inline fun ribbon(s: Strand, step: Float, dp: Float, middle: Float, top: (x: Float) -> Float) {
        path.rewind()
        for (i in 0 until POINTS) {
            val x = -OVER + step * i
            val y = middle + (s.y[i] + s.half[i] * top(x)) * dp
            if (i == 0) path.moveTo(x * dp, y) else path.lineTo(x * dp, y)
        }
        for (i in POINTS - 1 downTo 0) {
            val x = -OVER + step * i
            path.lineTo(x * dp, middle + (s.y[i] + s.half[i]) * dp)
        }
        path.close()
    }

    private companion object {
        const val STRANDS = 8
        const val POINTS = 44
        const val TAU = (2 * PI).toFloat()

        /** The ends lie outside the screen. */
        const val OVER = 12f
        const val SPREAD = 15f
        const val THICK = 4.6f
        val BODY = floatArrayOf(1.25f, 0.9f, 1f, 1.15f, 0.7f, 1.05f, 0.62f, 0.85f)
        val TONES = intArrayOf(2, 3, 1, 2, 0, 2, 3, 1)

        /** Pale strands at the back, the full ink in front. */
        val ORDER = intArrayOf(4, 2, 7, 1, 6, 0, 3, 5)

        fun tone(ink: Ink, index: Int): Color = when (index) {
            0 -> ink.pale
            1 -> ink.light
            2 -> ink.full
            else -> ink.deep
        }
    }
}
