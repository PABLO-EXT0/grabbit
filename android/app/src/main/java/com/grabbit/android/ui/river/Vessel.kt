package com.grabbit.android.ui.river

import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.ImageShader
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.ShaderBrush
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import com.grabbit.android.ui.theme.Ink
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.random.Random

/** Columns in the waterline. */
private const val COLUMNS = 22

/** One connection's part of a file: where it starts and stops, and how full it is, all 0 to 1. */
data class Part(val from: Float, val to: Float, val done: Float)

/** The colours the river is drawn with. */
data class RiverColors(val paper: Color, val ink: Color, val soft: Color, val bad: Color, val night: Boolean)

/** A picture printed in one pale ink, as sums on its colours, so no second picture has to be made. */
internal fun palePrint(ink: Ink, colors: RiverColors): ColorMatrix {
    val tone = ink.light
    val paper = colors.paper
    fun line(t: Float, p: Float): FloatArray {
        // Day: lightened by the ink, then half white. Night: darkened by it, then mostly ground.
        val gain = if (colors.night) 0.42f * t else 0.5f * (1 - t)
        val base = if (colors.night) 0.58f * p else 0.5f * t + 0.5f
        return floatArrayOf(gain * 0.3f, gain * 0.59f, gain * 0.11f, 0f, base * 255f)
    }
    return ColorMatrix(line(tone.red, paper.red) + line(tone.green, paper.green) + line(tone.blue, paper.blue) +
        floatArrayOf(0f, 0f, 0f, 1f, 0f))
}

/** A file: its picture fills with colour from below, with a waterline that ripples and tips. */
internal class Vessel(random: Random = Random.Default) {
    val x = Spring(0f, 150f, 21f)
    val y = Spring(0f, 150f, 21f)
    val w = Spring(96f, 150f, 21f)
    val h = Spring(54f, 150f, 21f)
    val level = Spring(0f, 60f, 14f)

    /** 0 is one level, 1 is each connection's part in a column of its own. */
    val split = Spring(0f, 90f, 16f)
    val lift = Spring(0f, 220f, 18f)
    var show = 1f
    private val up = FloatArray(COLUMNS)
    private val v = FloatArray(COLUMNS)
    private var t = random.nextFloat() * 9
    private var flow = 0f
    private var dice = random

    private var image: ImageBitmap? = null
    private var brush: ShaderBrush? = null
    private var pale: ColorFilter? = null
    private var paleFor: Any? = null
    private val shape = Path()
    private val water = Path()
    private var line = Stroke(1f)

    private var parts: List<Part> = emptyList()
    private var filled = FloatArray(0)

    fun jump(x: Float, y: Float, w: Float, h: Float) {
        this.x.jump(x)
        this.y.jump(y)
        this.w.jump(w)
        this.h.jump(h)
    }

    fun go(x: Float, y: Float, w: Float, h: Float) {
        this.x.to = x
        this.y.to = y
        this.w.to = w
        this.h.to = h
    }

    fun picture(new: ImageBitmap?) {
        if (new === image) return
        image = new
        brush = new?.let { ShaderBrush(ImageShader(it)) }
    }

    /** The parts, in the order they lie in the file. */
    fun parts(new: List<Part>) {
        parts = new
        if (filled.size != new.size) filled = FloatArray(new.size) { new[it].done }
    }

    val still: Boolean
        get() = x.still && y.still && w.still && h.still && level.still && split.still && lift.still

    fun drop(at: Float, force: Float) {
        val i = (at * (COLUMNS - 1)).roundToInt()
        for (q in -2..2) if (i + q in v.indices) v[i + q] += force * (1 - abs(q) / 3f)
    }

    fun settle() {
        for (s in arrayOf(x, y, w, h, level, split, lift)) s.jump(s.to)
        up.fill(0f)
        v.fill(0f)
        for (i in parts.indices) filled[i] = parts[i].done
    }

    fun step(dt: Float, flowing: Float) {
        x.step(dt); y.step(dt); w.step(dt); h.step(dt); level.step(dt); split.step(dt); lift.step(dt)
        val k = ease(dt, 0.18f)
        for (i in parts.indices) filled[i] += (parts[i].done - filled[i]) * k
        t += dt * (0.5f + flowing * 1.1f)
        flow += (flowing - flow) * min(1f, dt * 3)
        val h = min(dt, 0.034f) / 2
        if (dice.nextFloat() < dt * 5 * flow) v[1] += (dice.nextFloat() - 0.35f) * 46 * flow
        val tipped = (y.v * 0.0012f).coerceIn(-3f, 3f)
        repeat(2) {
            for (i in 0 until COLUMNS) {
                val l = if (i > 0) up[i - 1] else up[i]
                val r = if (i < COLUMNS - 1) up[i + 1] else up[i]
                v[i] += (520 * (l - 2 * up[i] + r) - 22 * up[i] - 2.1f * v[i]) * h + abs(tipped) * (if (i % 2 == 1) 0.4f else -0.4f)
            }
            for (i in 0 until COLUMNS) up[i] = (up[i] + v[i] * h).coerceIn(-26f, 26f)
        }
    }

    /** The waterline as a path in the picture's own measure, [sx] and [sy] being its scale. */
    private fun wave(path: Path, top: Float, unit: Float, shift: Float, amp: Float, sx: Float, sy: Float, busy: Boolean) {
        val wide = w.x
        val high = h.x
        val m = split.x
        path.reset()
        if (m > 0.01f && parts.isNotEmpty()) {
            val a = amp * unit * (0.5f + flow * 1.4f)
            var first = true
            for (i in parts.indices) {
                val p = parts[i]
                val l = lerp(level.x, filled[i], m)
                val y0 = high * (1 - l) + top
                val n = max(2, ((p.to - p.from) * 26).roundToInt())
                for (j in 0..n) {
                    val f = p.from + (p.to - p.from) * j / n
                    val yy = y0 + (if (l > 0.995f) -6f else a * (Sine.of(f * 21 - t * 3.1f + shift + i * 2) +
                        0.5f * Sine.of(f * 40 + t * 2.3f + shift * 2))) + up[(f * (COLUMNS - 1)).roundToInt().coerceIn(0, COLUMNS - 1)] * unit * 0.5f
                    if (first) path.moveTo(0f, yy / sy)
                    first = false
                    path.lineTo(f * wide / sx, yy / sy)
                }
            }
            return
        }
        val y0 = high * (1 - level.x) + top
        val a = amp * unit * (0.7f + flow * 2.1f) * (if (busy) 1f else 0.35f)
        for (i in 0 until COLUMNS) {
            val f = i / (COLUMNS - 1f)
            val yy = y0 + up[i] * unit * 0.7f + a * (Sine.of(f * 9 - t * 3.1f + shift) + 0.5f * Sine.of(f * 17 + t * 2.3f + shift * 2))
            if (i == 0) path.moveTo(0f, yy / sy) else path.lineTo(f * wide / sx, yy / sy)
        }
    }

    /** Closes the waterline round the bottom of the vessel. */
    private fun closeBelow(path: Path, sx: Float, sy: Float, r: Float) {
        val wide = w.x / sx
        val high = h.x / sy
        val rx = r / sx
        val ry = r / sy
        path.lineTo(wide, high - ry)
        path.quadraticBezierTo(wide, high, wide - rx, high)
        path.lineTo(rx, high)
        path.quadraticBezierTo(0f, high, 0f, high - ry)
        path.close()
    }

    fun draw(scope: DrawScope, ink: Ink, colors: RiverColors, unit: Float, density: Float, busy: Boolean) = with(scope) {
        val grow = lift.x * 0.05f
        val wide = w.x
        val high = h.x
        if (wide < 2 || high < 2 || show < 0.01f) return@with
        val key = ink.name.hashCode() * 31 + colors.hashCode()
        if (pale == null || paleFor != key) {
            pale = ColorFilter.colorMatrix(palePrint(ink, colors))
            paleFor = key
        }
        val r = min(22 * unit * 1.4f, high * 0.19f)
        val r1 = 3 * density
        val full = level.x > 0.996f && split.x < 0.01f
        val picture = image
        val print = brush
        val sx = if (picture != null) wide / picture.width else 1f
        val sy = if (picture != null) high / picture.height else 1f
        withTransform({
            translate(x.x, y.x)
            scale(1 + grow, 1 + grow, androidx.compose.ui.geometry.Offset(wide / 2, high / 2))
        }) {
            shape.reset()
            shape.addRoundRect(
                RoundRect(
                    Rect(0f, 0f, wide / sx, high / sy), CornerRadius(r1 / sx, r1 / sy), CornerRadius(r1 / sx, r1 / sy),
                    CornerRadius(r / sx, r / sy), CornerRadius(r / sx, r / sy),
                )
            )
            withTransform({ scale(sx, sy, androidx.compose.ui.geometry.Offset.Zero) }) {
                drawPath(shape, colors.paper, show)
                if (print == null) drawPath(shape, ink.pale, show * 0.5f)
                else if (full) drawPath(shape, print, show)
                else drawPath(shape, print, show, colorFilter = pale)
                if (!full && (level.x > 0.002f || split.x > 0.1f)) {
                    wave(water, -3.4f * unit, unit, 2.1f, 1.3f, sx, sy, busy)
                    closeBelow(water, sx, sy, r)
                    drawPath(water, ink.light, show * 0.85f)
                    wave(water, 0f, unit, 0f, 1f, sx, sy, busy)
                    closeBelow(water, sx, sy, r)
                    if (print != null) drawPath(water, print, show) else drawPath(water, ink.full, show)
                }
            }
            if (!full && (level.x > 0.002f || split.x > 0.1f)) {
                wave(water, 0f, unit, 0f, 1f, 1f, 1f, busy)
                if (line.width != 2.6f * unit) line = Stroke(2.6f * unit, join = StrokeJoin.Round)
                drawPath(water, if (colors.night) ink.light else ink.full, show, line)
            }
            if (split.x > 0.4f) falls(ink, colors, unit, density, busy)
        }
    }

    /** The water falling into each part that is still filling, and the walls between the parts. */
    private fun DrawScope.falls(ink: Ink, colors: RiverColors, unit: Float, density: Float, busy: Boolean) {
        val m = (split.x * 1.6f - 0.6f).coerceIn(0f, 1f) * show
        for (i in parts.indices) {
            val p = parts[i]
            val x0 = p.from * w.x
            if (i > 0) drawRect(
                colors.paper, androidx.compose.ui.geometry.Offset(x0 - density * 0.7f, 0f),
                androidx.compose.ui.geometry.Size(density * 1.4f, h.x), m,
            )
            if (!busy || filled[i] > 0.99f) continue
            val mid = (p.from + p.to) / 2 * w.x
            val r = min((p.to - p.from) * w.x * 0.32f, 9 * unit) / 2
            val end = h.x * (1 - filled[i]) + 3 * unit
            for (s in 0 until 3) {
                val tone = if (s == 0) ink.full else if (s == 1) ink.light else ink.deep
                val half = r * (if (s == 0) 1f else if (s == 1) 0.46f else 0.3f)
                val shift = s * 1.6f
                water.reset()
                for (q in 0..18) {
                    val down = if (q < 10) q else 18 - q
                    val f = down / 9f
                    val o = Sine.of(f * 7 - t * 7 + i + shift) * r * 0.4f + (if (s > 0) (s * 1.6f - 2.4f) * r * 0.5f else 0f)
                    val x = mid + o + half * (1 - f * 0.25f) * (if (q < 10) -1 else 1)
                    if (q == 0) water.moveTo(x, end * f) else water.lineTo(x, end * f)
                }
                water.close()
                drawPath(water, tone, m)
            }
        }
    }
}
