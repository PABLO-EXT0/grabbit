package com.grabbit.android.ui.river

import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.sin

internal const val TAU = 6.2831855f

/** A sine from a table: the water asks for some ten thousand of them in every frame. */
internal object Sine {
    private const val SIZE = 2048
    private const val PER = SIZE / TAU
    private val table = FloatArray(SIZE + 1) { sin(it * (TAU / SIZE).toDouble()).toFloat() }

    fun of(x: Float): Float {
        val p = x * PER
        val whole = floor(p)
        val i = whole.toInt() and (SIZE - 1)
        return table[i] + (table[i + 1] - table[i]) * (p - whole)
    }
}

internal fun lerp(a: Float, b: Float, t: Float) = a + (b - a) * t

internal fun smooth(from: Float, to: Float, at: Float): Float {
    val x = ((at - from) / (to - from)).coerceIn(0f, 1f)
    return x * x * (3 - 2 * x)
}

/** How much of the way to a goal is covered in [dt] seconds, when [time] seconds cover two thirds of it. */
internal fun ease(dt: Float, time: Float) = 1f - exp(-dt / time)

/** A value on a spring. [k] is its stiffness, [c] its damping. */
internal class Spring(var x: Float = 0f, var k: Float = 170f, var c: Float = 20f) {
    var v = 0f
    var to = x

    val still: Boolean get() = abs(v) < 0.05f && abs(to - x) < 0.05f

    fun step(dt: Float) {
        if (still) {
            x = to
            v = 0f
            return
        }
        val n = ceil(dt / 0.008f).toInt().coerceAtLeast(1)
        val h = dt / n
        repeat(n) {
            v += (k * (to - x) - c * v) * h
            x += v * h
        }
    }

    fun jump(at: Float) {
        x = at
        to = at
        v = 0f
    }

    fun kick(by: Float) {
        v += by
    }
}
