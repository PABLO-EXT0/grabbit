package com.grabbit.android.ui.river

import androidx.compose.ui.graphics.toArgb
import com.grabbit.android.ui.theme.Ink
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/** Pale over deep: the strands' painting order. */
private val DEPTH = intArrayOf(0, 1, 3, 2)

/** An ink as numbers: pale, light, full, deep, each without its alpha. */
internal class Tones(val ink: Ink) {
    val rgb = intArrayOf(ink.pale.toArgb(), ink.light.toArgb(), ink.full.toArgb(), ink.deep.toArgb())
        .map { it and 0xFFFFFF }.toIntArray()

    /** The lit side and the shaded side of a strand, laid thinly over its own tone. */
    val lit = IntArray(4) { mix(rgb[it], rgb[max(0, it - 1)], 0.8f) }
    val shade = IntArray(4) { mix(rgb[it], rgb[min(3, it + 1)], 0.8f) }

    private fun mix(a: Int, b: Int, t: Float): Int {
        fun part(shift: Int) = lerp((a shr shift and 255).toFloat(), (b shr shift and 255).toFloat(), t).toInt() shl shift
        return part(16) or part(8) or part(0)
    }
}

/**
 * One stream as triangles with coloured corners: each strand a soft-edged band with a lit and a shaded
 * side, fine light lines running along it, and glints that travel at the stream's own pace. One mesh is
 * filled anew for every stream in every frame, so nothing is allocated while the river runs.
 */
internal class StreamMesh {
    val at = FloatArray(VERTICES * 2)
    val colors = IntArray(VERTICES)
    val indices = ShortArray(INDICES)

    private var n = 0

    init {
        // The triangles join the same corners in every stream; only the corners move.
        var out = 0
        var from = 0
        fun grid(rows: Int, across: Int) {
            for (r in 0 until rows - 1) for (c in 0 until across - 1) {
                val a = from + r * across + c
                val b = a + across
                indices[out++] = a.toShort(); indices[out++] = (a + 1).toShort(); indices[out++] = b.toShort()
                indices[out++] = (a + 1).toShort(); indices[out++] = (b + 1).toShort(); indices[out++] = b.toShort()
            }
            from += rows * across
        }
        repeat(STRANDS) {
            grid(ROWS, BAND)
            repeat(LINES) { grid(ROWS, 3) }
            repeat(GLINTS) { grid(GLINT_ROWS, 4) }
            grid(2, 2)
        }
        check(out == INDICES && from == VERTICES)
    }

    private fun put(x: Float, y: Float, color: Int) {
        at[n * 2] = x
        at[n * 2 + 1] = y
        colors[n++] = color
    }

    /** Corners that are not needed all fall on one spot, where they cover nothing. */
    private fun skip(count: Int, x: Float, y: Float) = repeat(count) { put(x, y, 0) }

    /**
     * [unit] as in [Bed]; [pixel] is how many units of the drawing surface one screen pixel is, and sets
     * how soft the edges are. [each] gives every strand an ink of its own.
     */
    fun fill(stream: Stream, tones: Tones, unit: Float, density: Float, pixel: Float = 1f, each: Array<Tones>? = null) {
        n = 0
        val e = 0.6f * pixel
        val s0 = stream.tail * stream.length / unit
        val step = stream.length * (stream.head - stream.tail) / (POINTS - 1) / unit / 2
        val move = stream.run / unit
        for (i in ORDER) {
            val st = stream.strands[i]
            val x = st.x
            val y = st.y
            val h = st.h
            var big = 0f
            var k = 4
            while (k < POINTS) {
                if (h[k] > big) big = h[k]
                k += 5
            }
            big /= density
            if (big < 0.12f) {
                skip(PER_STRAND, x[0], y[0])
                continue
            }
            val own = if (each != null) each[i % each.size] else tones
            val rgb = own.rgb[st.tone]
            val lit = if (big > 1.1f) own.lit[st.tone] else rgb
            val shade = if (big > 1.1f) own.shade[st.tone] else rgb
            for (r in 0 until ROWS) {
                row(st, r)
                val s = s0 + step * r
                val f1 = 0.25f + 0.55f * Sine.of(st.c + (s - move * 0.34f) * 0.0085f)
                val f2 = -0.7f + 0.3f * Sine.of(st.b + (s - move * 0.42f) * 0.0105f)
                rowH[r] = rh
                rowX[r] = rx
                rowY[r] = ry
                rowNx[r] = rnx
                rowNy[r] = rny
                val inner = max(0f, rh - e)
                val edge = if (rh < 0.02f) 0f else rh + e
                val solid = (min(1f, 2 * rh / (rh + e)) * 235f).toInt() shl 24
                val l = (f2 * rh).coerceIn(-inner, inner)
                val d = (f1 * rh).coerceIn(-inner, inner)
                put(rx - rnx * edge, ry - rny * edge, lit)
                put(rx - rnx * inner, ry - rny * inner, solid or lit)
                put(rx + rnx * l, ry + rny * l, solid or lit)
                val l2 = min(inner, l + e)
                put(rx + rnx * l2, ry + rny * l2, solid or rgb)
                val d2 = max(l2, d - e)
                put(rx + rnx * d2, ry + rny * d2, solid or rgb)
                put(rx + rnx * d, ry + rny * d, solid or shade)
                put(rx + rnx * inner, ry + rny * inner, solid or shade)
                put(rx + rnx * edge, ry + rny * edge, shade)
            }
            lines(st, stream, big, s0, step, density, e)
            glints(st, big, s0, step, move, unit, density, e)
            cap(st, stream, tones, density)
        }
    }

    private var rx = 0f
    private var ry = 0f
    private var rnx = 0f
    private var rny = 0f
    private var rh = 0f

    /** The strand at row [r]: rows fall on its points and halfway between them, rounded off like a drawn curve. */
    private fun row(st: Strand, r: Int) {
        val k = r shr 1
        if (r and 1 == 1) {
            rx = (st.x[k] + st.x[k + 1]) / 2
            ry = (st.y[k] + st.y[k + 1]) / 2
            rnx = (st.nx[k] + st.nx[k + 1]) / 2
            rny = (st.ny[k] + st.ny[k + 1]) / 2
            rh = (st.h[k] + st.h[k + 1]) / 2
        } else {
            rnx = st.nx[k]
            rny = st.ny[k]
            if (k == 0 || k == POINTS - 1) {
                rx = st.x[k]
                ry = st.y[k]
                rh = st.h[k]
            } else {
                rx = (st.x[k - 1] + 6 * st.x[k] + st.x[k + 1]) / 8
                ry = (st.y[k - 1] + 6 * st.y[k] + st.y[k + 1]) / 8
                rh = (st.h[k - 1] + 6 * st.h[k] + st.h[k + 1]) / 8
            }
        }
    }

    /** The current: fine light lines along the strand. */
    private fun lines(st: Strand, stream: Stream, big: Float, s0: Float, step: Float, density: Float, e: Float) {
        for (line in 0 until LINES) {
            if (big < 1.3f || (line == 1 && big < 3f)) {
                skip(ROWS * 3, st.x[0], st.y[0])
                continue
            }
            val f = if (line == 0) -0.5f else if (line == 1) 0.1f else 0.5f
            val half = 0.42f * density + e
            for (r in 0 until ROWS) {
                val d = rowH[r] * (f + 0.17f * Sine.of(st.o * 3 + (s0 + step * r) * 0.0052f - stream.turn * 0.9f + f * 5))
                val white = ((min(1f, rowH[r] / (1.4f * density))) * 165f).toInt() shl 24 or 0xFFFFFF
                put(rowX[r] + rowNx[r] * (d - half), rowY[r] + rowNy[r] * (d - half), 0xFFFFFF)
                put(rowX[r] + rowNx[r] * d, rowY[r] + rowNy[r] * d, white)
                put(rowX[r] + rowNx[r] * (d + half), rowY[r] + rowNy[r] * (d + half), 0xFFFFFF)
            }
        }
    }

    /** Glints: short bright dashes that run with the stream. */
    private fun glints(
        st: Strand, big: Float, s0: Float, step: Float, move: Float, unit: Float, density: Float, e: Float,
    ) {
        var made = 0
        if (big > 1.9f) {
            val f = -0.2f + 0.36f * Sine.of(st.o * 5)
            val half = min(2.7f, 0.9f + big * 0.12f) * unit * 0.6f
            val end = s0 + step * (ROWS - 1)
            // Where the pattern of dashes starts, just before the water does.
            val shift = move * (0.94f + 0.12f * st.long) + st.o * 110
            var dash = 0
            var at = shift - floor((shift - s0) / PERIOD + 1) * PERIOD
            while (at < end && made < GLINTS) {
                val long = DASHES[dash * 2]
                val from = max(at, s0)
                val to = min(at + long, end)
                if (to - from > 2f) {
                    for (g in 0 until GLINT_ROWS) {
                        val s = from + (to - from) * g / (GLINT_ROWS - 1)
                        val p = ((s - s0) / step).coerceIn(0f, ROWS - 1.001f)
                        val r = p.toInt()
                        val q = p - r
                        val hh = lerp(rowH[r], rowH[r + 1], q)
                        val nx = lerp(rowNx[r], rowNx[r + 1], q)
                        val ny = lerp(rowNy[r], rowNy[r + 1], q)
                        val d = hh * f
                        val x = lerp(rowX[r], rowX[r + 1], q) + nx * d
                        val y = lerp(rowY[r], rowY[r + 1], q) + ny * d
                        val round = if (g == 0 || g == GLINT_ROWS - 1) 0.45f else 1f
                        val inner = min(half, hh * 0.6f) * round
                        val white = if (hh > 0.8f * density) 0xF2FFFFFF.toInt() else 0xFFFFFF
                        put(x - nx * (inner + e), y - ny * (inner + e), 0xFFFFFF)
                        put(x - nx * inner, y - ny * inner, white)
                        put(x + nx * inner, y + ny * inner, white)
                        put(x + nx * (inner + e), y + ny * (inner + e), 0xFFFFFF)
                    }
                    made++
                }
                at += long + DASHES[dash * 2 + 1]
                dash = (dash + 1) % 3
            }
        }
        skip((GLINTS - made) * GLINT_ROWS * 4, st.x[0], st.y[0])
    }

    /** A clean cut shows the deep ink of its inside. */
    private fun cap(st: Strand, stream: Stream, tones: Tones, density: Float) {
        val k = ROWS - 1
        val show = if (stream.free) min(1f, stream.curl * 1.5f) * (1 - st.snap) else 0f
        if (show < 0.03f || rowH[k] < 0.3f) return skip(4, st.x[0], st.y[0])
        val color = ((show * 255).toInt() shl 24) or tones.rgb[3]
        val h = rowH[k] + 0.6f * density
        val along = 1.1f * density
        for (end in 0..1) {
            val s = if (end == 0) -along else along
            for (side in 0..1) {
                val a = if (side == 0) -h else h
                put(rowX[k] + rowNx[k] * a - rowNy[k] * s, rowY[k] + rowNy[k] * a + rowNx[k] * s, color)
            }
        }
    }

    private val rowX = FloatArray(ROWS)
    private val rowY = FloatArray(ROWS)
    private val rowNx = FloatArray(ROWS)
    private val rowNy = FloatArray(ROWS)
    private val rowH = FloatArray(ROWS)

    companion object {
        const val ROWS = POINTS * 2 - 1
        private const val BAND = 8
        private const val LINES = 3
        private const val GLINTS = 6
        private const val GLINT_ROWS = 5
        private const val PER_STRAND = ROWS * BAND + LINES * ROWS * 3 + GLINTS * GLINT_ROWS * 4 + 4
        const val VERTICES = PER_STRAND * STRANDS
        const val INDICES = STRANDS * 6 * (
            (ROWS - 1) * (BAND - 1) + LINES * (ROWS - 1) * 2 + GLINTS * (GLINT_ROWS - 1) * 3 + 1
            )
        private val DASHES = floatArrayOf(24f, 150f, 7f, 208f, 40f, 260f)
        private val PERIOD = DASHES.sum()
        private val ORDER = intArrayOf(2, 3, 1, 2, 0, 2, 3, 1)
            .withIndex().sortedWith(compareBy({ DEPTH[it.value] }, { it.index })).map { it.index }.toIntArray()
    }
}
