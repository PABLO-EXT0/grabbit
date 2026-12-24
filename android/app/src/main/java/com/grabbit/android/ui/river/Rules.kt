package com.grabbit.android.ui.river

import com.grabbit.android.engine.SpeedLimit
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/** The limit at which the banks stand almost as far apart as without one. */
private const val WIDE = 20f * 1024 * 1024
private const val LEAST = 256L * 1024

/** The banks: how far apart they stand is the speed limit. */
internal object Banks {
    /** 1 is no limit; anything else is under 0.94. */
    fun opening(limit: Long): Float =
        if (limit <= 0) 1f else 0.94f * sqrt((limit / WIDE).coerceIn(0f, 1f))

    /** The limit for banks held [open] far apart, in bytes per second; 0 is none. */
    fun limit(open: Float): Long =
        if (open > 0.97f) 0L else max(LEAST, (WIDE * (open.coerceIn(0f, 0.94f) / 0.94f).pow(2)).toLong())

    /** The setting for that opening: one of the three named ones when it is close, else a limit of its own. */
    fun preset(open: Float): String {
        for (name in listOf("half", "quiet")) if (abs(open - opening(SpeedLimit.rateFor(name))) < 0.035f) return name
        val limit = limit(open)
        return if (limit == 0L) "full" else SpeedLimit.preset(limit)
    }
}

/**
 * How thick each of the eight strands is, from how fast each connection is right now: one strand for each
 * working connection, the ones past eight joining the first. An even share is 1.
 */
internal fun strandWidths(speeds: LongArray, out: FloatArray) {
    out.fill(0f)
    var working = 0
    var sum = 0f
    for (speed in speeds) if (speed > 0) {
        out[working % out.size] += speed.toFloat()
        sum += speed
        working++
    }
    if (working == 0) return out.fill(0.92f) // nothing known about the parts
    val strands = min(working, out.size)
    // Fewer connections make a thinner rope of thicker strands.
    val body = sqrt(out.size / strands.toFloat())
    for (i in 0 until strands) out[i] = ((out[i] / sum * strands).pow(0.6f) * body).coerceIn(0.25f, 2.4f)
}

/** The order of the first [count] streams in the narrows: neighbours change places, so that they cross on their way. */
internal fun crossOver(order: IntArray, count: Int) {
    var i = 1
    while (i + 1 < count) {
        val a = order[i]
        order[i] = order[i + 1]
        order[i + 1] = a
        i += 2
    }
}

/** Where the way from ([px], [py]) to ([qx], [qy]) crosses the line through [xs] and [ys]: 0 to 1 along it, or -1. */
internal fun crossing(xs: FloatArray, ys: FloatArray, px: Float, py: Float, qx: Float, qy: Float): Float {
    val dx = qx - px
    val dy = qy - py
    for (k in 0 until xs.size - 1) {
        val bx = xs[k + 1] - xs[k]
        val by = ys[k + 1] - ys[k]
        val d = dx * by - dy * bx
        if (abs(d) < 1e-6f) continue
        val t = ((xs[k] - px) * by - (ys[k] - py) * bx) / d
        val u = ((xs[k] - px) * dy - (ys[k] - py) * dx) / d
        if (t in 0f..1f && u in 0f..1f) return (k + u) / (xs.size - 1)
    }
    return -1f
}

/** The part of a site's address that names it: "releases.ubuntu.com" is "Ubuntu". */
internal fun siteName(host: String): String {
    KNOWN[host]?.let { return it }
    val parts = host.removePrefix("www.").split('.').filter { it.isNotEmpty() }
    if (parts.size < 2 || parts.all { p -> p.all(Char::isDigit) }) return host
    val short = parts.size > 2 && parts.last().length == 2 && parts[parts.size - 2].length <= 3 // example.co.uk
    return parts[parts.size - if (short) 3 else 2].replaceFirstChar { it.uppercase() }
}

private val KNOWN = mapOf(
    "youtube.com" to "YouTube", "m.youtube.com" to "YouTube", "youtu.be" to "YouTube", "soundcloud.com" to "SoundCloud",
    "tiktok.com" to "TikTok", "github.com" to "GitHub", "x.com" to "X", "archive.org" to "Internet Archive",
)
