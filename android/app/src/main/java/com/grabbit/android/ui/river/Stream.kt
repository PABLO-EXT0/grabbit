package com.grabbit.android.ui.river

import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tanh
import kotlin.random.Random

/** Points along a strand. */
internal const val POINTS = 54

/** Strands in a stream. */
internal const val STRANDS = 8

private const val COURSE = 44
private const val FIRST = COURSE / 2 - 2
private const val REST = COURSE - FIRST - 3

/** Which of the ink's four tones each strand has: 0 pale, 1 light, 2 full, 3 deep. */
private val TONES = intArrayOf(2, 3, 1, 2, 0, 2, 3, 1)
private val HEFT = floatArrayOf(1.25f, 0.9f, 1f, 1.15f, 0.7f, 1.05f, 0.62f, 0.85f)

/** The strand's place, side by side in the narrows. */
private val SLOTS = floatArrayOf(-0.62f, 0.36f, 0.88f, -0.12f, -0.88f, 0.62f, -0.38f, 0.12f)

/** A ring that runs over the water from where it was touched. */
internal class Ring(val x: Float, val y: Float, var g: Float, val v: Float) {
    var r = 4f
}

/** What all streams share. Positions are pixels; x lies across the river, y runs down it. */
internal class Bed {
    /** The length everything is measured in: one pixel of the drawing the river was designed on. */
    var unit = 1f
    var narrowsY = 0f

    /** How long the narrows are. */
    var reach = 1f
    var fingerX = 0f
    var fingerY = -1e9f
    var fingerNear = 0f
    var fingerStir = 0f
    var fingerSpeed = 0f
    val rings = ArrayList<Ring>()
    var bankLeft = 0f
    var bankRight = 0f
    var stoneUp = 1f
    var stoneDown = 1f
    var stoneWide = 1f

    /** The banks at [y], into [out]: left, right. Beyond the stones the river is free. */
    fun banks(y: Float, out: FloatArray) {
        val q = (y - narrowsY) / (if (y < narrowsY) stoneUp else stoneDown)
        val far = abs(q)
        if (far >= 1f) {
            out[0] = bankLeft - stoneWide - (far - 1f) * 1400f * unit
            out[1] = bankRight + stoneWide + (far - 1f) * 1400f * unit
        } else {
            val b = belly(q) * stoneWide
            out[0] = bankLeft - stoneWide + b
            out[1] = bankRight + stoneWide - b
        }
    }

    companion object {
        /** A stone's thickness: blunt upstream, drawn out downstream. */
        fun belly(q: Float): Float =
            if (q < 0) (1f - (-q).pow(2.7f)).coerceAtLeast(0f).pow(0.5f)
            else (1f - q.pow(1.9f)).coerceAtLeast(0f).pow(0.72f)
    }
}

internal class Strand(val i: Int, random: Random) {
    val a = i / STRANDS.toFloat() * TAU + (random.nextFloat() - 0.5f) * 0.7f
    val b = random.nextFloat() * TAU
    val c = random.nextFloat() * TAU
    val k = 0.75f + random.nextFloat() * 0.5f
    val m = HEFT[i] * (0.85f + random.nextFloat() * 0.3f)
    val tone = TONES[i]
    val o = random.nextFloat() * TAU
    val slot = SLOTS[i]
    val long = random.nextFloat()
    val stray = random.nextFloat() * 2 - 1

    /** Plucked: how far each point is off, and how fast it swings. */
    val w = FloatArray(POINTS)
    val v = FloatArray(POINTS)
    var side = 0
    var awake = 0f

    /** Where it lies, the direction across it, and half its thickness. */
    val x = FloatArray(POINTS)
    val y = FloatArray(POINTS)
    val nx = FloatArray(POINTS)
    val ny = FloatArray(POINTS)
    val h = FloatArray(POINTS)

    /** How thick this connection makes it, 1 being its even share. */
    var thick = 1f
    var snap = 0f
    var snapped = false

    /** It breaks, and its lower half jumps aside. */
    fun snapBack(force: Float) {
        for (k in POINTS / 2 until POINTS - 1) v[k] += (if (stray > 0) 1 else -1) * force
        awake = 1.6f
    }
}

/**
 * One download's water: eight strands twisted loosely round a centre line that runs from its spring
 * through the narrows to its file. Nothing here allocates once a stream has been made.
 */
internal class Stream(private val seed: Int) {
    private val random = Random(seed)
    private val phase = random.nextFloat() * 10
    val strands = Array(STRANDS) { Strand(it, random) }
    private val ta = FloatArray(COURSE + 1)
    private val tc = FloatArray(COURSE + 1)
    private val ts = FloatArray(COURSE + 1)

    /** Its length along the centre line. */
    var length = 1f
        private set
    val pa = FloatArray(POINTS)
    val pc = FloatArray(POINTS)

    // The spring it comes from, its lane through the narrows, a place to pass on the way, the file it fills.
    var fromX = 0f
    var fromY = 0f
    var swing = 0f
    var laneX = 0f
    var laneHalf = 20f
    var pass = false
    var passX = 0f
    var passY = 0f
    var toX = 0f
    var toY = 1f
    var toWide = 60f

    /** How broad it is before and after the narrows. */
    var up = 0f
    var down = 0f
    var sag = 0f
    var curl = 0f

    /** The part of the way that has water in it, 0 to 1. */
    var tail = 0f
    var head = 1f
    var torn = 1f

    /** A swelling that runs down the stream: where, and how strong. */
    var surge = -1f
    var surgeBy = 0f

    /** Its end hangs loose: cut or frayed. */
    var free = false
    var run = random.nextFloat() * 900
    var turn = random.nextFloat() * 6
    var flow = 0f
    var alpha = 1f
    var restless = false
        private set
    var left = 0f
        private set
    var top = 0f
        private set
    var right = 0f
        private set
    var bottom = 0f
        private set

    private fun lay(bed: Bed) {
        val end = toY - 8f * bed.unit
        val d1 = bed.narrowsY - fromY
        val d2 = end - bed.narrowsY
        for (i in 0..COURSE) {
            val first = i <= FIRST
            val t = if (first) i / FIRST.toFloat() else min(1f, (i - FIRST) / REST.toFloat())
            val t2 = t * t
            val t3 = t2 * t
            val h1 = 2 * t3 - 3 * t2 + 1
            val h2 = t3 - 2 * t2 + t
            val h3 = 3 * t2 - 2 * t3
            val h4 = t3 - t2
            var a: Float
            var c: Float
            if (first) {
                a = h1 * fromY + h2 * d1 * 0.92f + h3 * bed.narrowsY + h4 * d1 * 0.9f
                c = h1 * fromX + h2 * swing + h3 * laneX
            } else if (pass) {
                val f = (i - FIRST) / REST.toFloat() * 2
                val before = f < 1f
                val q = min(1f, if (before) f else f - 1f)
                val q2 = q * q
                val q3 = q2 * q
                val k1 = 2 * q3 - 3 * q2 + 1
                val k24 = 2 * q3 - 3 * q2 + q
                val pA = if (before) bed.narrowsY else passY
                val eA = if (before) passY else end
                a = k1 * pA + k24 * (eA - pA) + (1 - k1) * eA
                c = k1 * (if (before) laneX else passX) + (1 - k1) * (if (before) passX else toX)
            } else {
                a = h1 * bed.narrowsY + h2 * d2 * 1.05f + h3 * end + h4 * d2 * 1.05f
                c = h1 * laneX + h3 * toX
            }
            if (i > FIRST + REST) a = lerp(end, toY, (i - FIRST - REST) / 3f)
            val u = i / COURSE.toFloat()
            val q = (a - bed.narrowsY) / bed.reach
            val e = smooth(0f, 0.14f, u) * smooth(1f, 0.84f, u) * (1f - 0.94f * exp(-q * q * 1.1f))
            c += e * bed.unit * (1 + sag * 0.8f) *
                (13 * Sine.of(u * 8 - turn * 1.4f + phase) + 7 * Sine.of(u * 15 - turn * 2.3f + phase * 2))
            c += sag * bed.unit * 11.5f * e * Sine.of(TAU / 2 * (if (first) u * 2 else u * 2 - 1).coerceIn(0f, 1f))
            ta[i] = a
            tc[i] = c
            ts[i] = if (i == 0) 0f else ts[i - 1] + hypot(a - ta[i - 1], c - tc[i - 1])
        }
        length = max(1f, ts[COURSE])
    }

    /** Moves the water on by [dt] seconds and works out where every strand lies. */
    fun step(dt: Float, bed: Bed, lively: Boolean) {
        val un = bed.unit
        run += flow * dt
        turn += dt * (if (free) 0.1f else 0.3f + flow / un * 0.0011f)
        if (surge >= 0) {
            surge += dt * 1.25f
            if (surge > 1.3f) surge = -1f
        }
        lay(bed)
        val len = length
        val s0 = tail * len
        val s1 = max(s0 + 2, head * len)
        val ds = (s1 - s0) / (POINTS - 1)
        var j = 0
        for (k in 0 until POINTS) {
            val s = s0 + ds * k
            while (j < COURSE - 1 && ts[j + 1] < s) j++
            val f = ((s - ts[j]) / max(1e-3f, ts[j + 1] - ts[j])).coerceIn(0f, 1f)
            pa[k] = lerp(ta[j], ta[j + 1], f)
            pc[k] = lerp(tc[j], tc[j + 1], f)
            along[k] = s
            da[k] = 0f
            dc[k] = 1f
        }
        if (curl > 0.004f) curlUp(ds, un)

        val open = min(230 * un, len * 0.22f)
        val pour = min(190 * un, len * 0.2f)
        for (k in 0 until POINTS) {
            val s = along[k]
            val far = pa[k] - bed.narrowsY
            val q = max(0f, abs(far) - bed.reach * 0.24f) / (bed.reach * 0.72f)
            narrow[k] = exp(-q * q * 2) * (1 - curl)
            opened[k] = 0.1f + 0.9f * smooth(0f, open, s)
            ending[k] = if (free) 0f else smooth(len - pour, len - 4 * un, s)
            val swell = 1 + 0.34f * Sine.of(s / un * 0.0062f - turn * 1.5f + phase * 3) *
                smooth(80 * un, 260 * un, s) * (1 - narrow[k]) * (1 - ending[k])
            var broad = lerp(up, down, smooth(-bed.reach * 0.5f, bed.reach * 0.7f, far))
            if (surge >= 0) {
                val z = (s / len - surge) * 6.5f
                broad *= 1 + surgeBy * exp(-z * z)
            }
            breadth[k] = broad
            wide[k] = broad * 0.5f * opened[k] * swell
            bed.banks(pa[k], lim)
            low[k] = lim[0]
            high[k] = lim[1]
        }

        val kap = 0.0041f / un
        val tip = 74 * un
        for (st in strands) {
            val fray = st.snap
            val lost = fray * (20 + 130 * st.long) * un // a snapped strand is shorter
            val uneven = if (!free && head < 0.999f) 90 * un * st.long else 0f
            val stop = s1 - lost - uneven
            val start = s0 + (if (tail > 0.001f) 90 * un * st.long * torn else 0f)
            for (k in 0 until POINTS) {
                val s = along[k]
                val th = st.a + s * kap - turn * 1.5f
                val wave = 0.80f * Sine.of(th) + 0.27f * Sine.of(st.b + s * 0.0085f / un * st.k - turn * 2.4f)
                var off = wave * wide[k]
                off += (st.slot * laneHalf - off) * narrow[k]
                off += (wave * toWide * 0.5f - off) * ending[k]
                if (curl > 0) off += (st.slot * up * 0.42f - off) * curl * smooth(s1 - 190 * un, s1 - 20 * un, s)
                if (fray > 0) {
                    val e = smooth(s1 - 200 * un, s1, s)
                    off += fray * e * e * un * (st.stray * 66 + 15 * Sine.of(s * 0.045f / un + st.o))
                }
                val facing = 0.5f + 0.5f * Sine.of(th * 0.5f + st.c)
                var t = breadth[k] * 0.115f * st.m * st.thick * (0.42f + 0.8f * facing) * (0.5f + 0.5f * opened[k])
                t += (laneHalf * 0.155f * st.m * st.thick - t) * narrow[k]
                t *= 1 - 0.16f * ending[k]
                if (!free && head < 0.999f) t *= smooth(stop, stop - tip, s)
                if (tail > 0.001f) t *= lerp(1f, smooth(start, start + tip, s), torn)
                if (fray > 0) t *= lerp(1f, smooth(stop, stop - 70 * un, s) * 0.8f, fray)
                var c = pc[k] + dc[k] * off + st.w[k] * dc[k]
                // The banks hold the water in.
                if (curl < 0.5f) {
                    val lo = low[k] + t * 0.7f
                    val hi = high[k] - t * 0.7f
                    val mid = (lo + hi) / 2
                    val r = max(1f, (hi - lo) / 2)
                    val z = (c - mid) / r
                    val az = abs(z)
                    if (az > 0.62f) {
                        c = mid + (if (z < 0) -r else r) * (0.62f + 0.38f * tanh((az - 0.62f) / 0.38f))
                    }
                }
                st.x[k] = c
                st.y[k] = pa[k] + da[k] * off
                st.h[k] = t
            }
        }
        ring(dt, bed, ds, lively)
        measure()
    }

    private fun measure() {
        var x0 = 1e9f
        var y0 = 1e9f
        var x1 = -1e9f
        var y1 = -1e9f
        for (st in strands) {
            val x = st.x
            val y = st.y
            for (k in 0 until POINTS) {
                val i = if (k > 0) k - 1 else 0
                val q = if (k < POINTS - 1) k + 1 else k
                val dx = x[q] - x[i]
                val dy = y[q] - y[i]
                val l = max(1e-3f, sqrt(dx * dx + dy * dy))
                st.nx[k] = dy / l
                st.ny[k] = -dx / l
                val e = st.h[k]
                if (x[k] - e < x0) x0 = x[k] - e
                if (x[k] + e > x1) x1 = x[k] + e
                if (y[k] - e < y0) y0 = y[k] - e
                if (y[k] + e > y1) y1 = y[k] + e
            }
        }
        left = x0 - 3
        top = y0 - 3
        right = x1 + 3
        bottom = y1 + 3
    }

    /** The loose end curls up like a fern. */
    private fun curlUp(ds: Float, un: Float) {
        val reach = min(150 * un, ds * (POINTS - 1) * 0.7f)
        val from = max(1, POINTS - 1 - (reach / ds).roundToInt())
        var th = atan2(pc[from] - pc[from - 1], pa[from] - pa[from - 1])
        for (k in from + 1 until POINTS) {
            val f = (k - from) / (POINTS - 1 - from).toFloat()
            th -= curl * 5.6f * f * ds / reach
            pa[k] = pa[k - 1] + cos(th) * ds
            pc[k] = pc[k - 1] + sin(th) * ds
            val m = f * curl
            da[k] = -sin(th) * m
            dc[k] = lerp(1f, cos(th), min(1f, m * 1.6f))
        }
    }

    /** Strands are strings: the finger pushes them aside, they slip off it and swing. */
    private fun ring(dt: Float, bed: Bed, ds: Float, lively: Boolean) {
        val un = bed.unit
        val h = min(dt, 0.034f) / 2
        if (h <= 0f) return
        val tension = min((520 * un / max(4f, ds)).pow(2), 0.3f / (h * h))
        val close = lively && bed.fingerY > -1e8f
        var any = false
        for (st in strands) {
            val w = st.w
            val v = st.v
            val x = st.y
            val y = st.x
            var pushed = false
            if (close) {
                var best = -1
                var bd = 1e9f
                for (k in 1 until POINTS - 1) {
                    val d = abs(x[k] - bed.fingerY)
                    if (d < bd) {
                        bd = d
                        best = k
                    }
                }
                val rad = 31 * un * bed.fingerNear
                if (best > 0 && bd < ds * 1.2f && bed.fingerNear > 0.02f) {
                    val here = y[best] - w[best] - bed.fingerX
                    val grip = 24 * un
                    if (abs(here) > 130 * un) st.side = 0
                    else {
                        if (st.side == 0) st.side = if (here < 0) -1 else 1
                        else if (st.side * here < -grip) {
                            st.side = -st.side
                            for (q in -4..4) {
                                val k = best + q
                                if (k > 0 && k < POINTS - 1) v[k] += st.side * 420 * un * (1 - abs(q) / 5f)
                            }
                        }
                        for (k in 1 until POINTS - 1) {
                            val dx = (x[k] - bed.fingerY) / (58 * un)
                            if (dx > 2.4f || dx < -2.4f) continue
                            val fall = exp(-dx * dx)
                            val c = rad * fall
                            val rel = y[k] - w[k] - bed.fingerX
                            val want = if (st.side * rel >= 0) st.side * sqrt(rel * rel + c * c) - rel
                            else st.side * c - rel * fall
                            v[k] += (want - w[k]) * 1400 * h * fall
                            pushed = true
                        }
                    }
                } else st.side = 0
                if (bed.fingerStir > 0.5f) {
                    val g = 1 / (2 * (190 * un) * (190 * un))
                    for (k in 1 until POINTS - 1) {
                        val dx = x[k] - bed.fingerY
                        val dy = y[k] - bed.fingerX
                        val q = (dx * dx + dy * dy) * g
                        if (q < 6) v[k] += bed.fingerSpeed * exp(-q) * dt * (3.4f + 3 * st.m)
                    }
                    pushed = true
                }
            }
            for (n in bed.rings.indices) {
                val r = bed.rings[n]
                for (k in 1 until POINTS - 1) {
                    val dx = x[k] - r.y
                    val dy = y[k] - r.x
                    val d = max(1f, sqrt(dx * dx + dy * dy))
                    val z = (d - r.r) / (26 * un)
                    if (z < 2 && z > -2) {
                        v[k] += dy / d * r.g * exp(-z * z) * dt
                        pushed = true
                    }
                }
            }
            if (pushed) st.awake = 1.6f else if (st.awake > 0) st.awake -= dt
            if (st.awake > 0) {
                any = true
                val last = if (free) POINTS else POINTS - 1
                repeat(2) {
                    for (k in 1 until last) {
                        val next = if (k < POINTS - 1) w[k + 1] else w[k]
                        v[k] += (tension * (w[k - 1] - 2 * w[k] + next) - 46 * w[k] - 3.4f * v[k]) * h
                    }
                    for (k in 1 until last) {
                        w[k] += v[k] * h
                        if (w[k] > 90 * un) {
                            w[k] = 90 * un
                            v[k] *= 0.5f
                        } else if (w[k] < -90 * un) {
                            w[k] = -90 * un
                            v[k] *= 0.5f
                        }
                    }
                }
            } else if (w[5] != 0f || w[POINTS / 2] != 0f) {
                w.fill(0f)
                v.fill(0f)
            }
        }
        restless = any
    }

    /** Cuts the water at [u] of its wet part: this one keeps the upper piece, the lower one is given back. */
    fun split(u: Float): Stream {
        val lower = Stream(seed)
        lower.copyFrom(this)
        lower.tail = u
        lower.torn = 0f
        head = u
        free = true
        lower.pluck(0f, -260f)
        pluck(1f, 260f)
        return lower
    }

    private fun copyFrom(o: Stream) {
        fromX = o.fromX; fromY = o.fromY; swing = o.swing
        laneX = o.laneX; laneHalf = o.laneHalf
        pass = o.pass; passX = o.passX; passY = o.passY
        toX = o.toX; toY = o.toY; toWide = o.toWide
        up = o.up; down = o.down; sag = o.sag; run = o.run; turn = o.turn; flow = o.flow; head = o.head
        for (i in strands.indices) strands[i].thick = o.strands[i].thick
    }

    fun pluck(from: Float, force: Float) {
        for (st in strands) {
            for (k in 1 until POINTS - 1) {
                val q = (k / (POINTS - 1f) - from) * 7
                st.v[k] += force * exp(-q * q) * (0.6f + st.m * 0.5f) * (if (st.slot < 0) -1 else 1)
            }
            st.awake = 1.6f
        }
    }

    private companion object {
        // Scratch space. Streams are only ever stepped on the main thread, one after the other.
        val along = FloatArray(POINTS)
        val da = FloatArray(POINTS)
        val dc = FloatArray(POINTS)
        val narrow = FloatArray(POINTS)
        val opened = FloatArray(POINTS)
        val ending = FloatArray(POINTS)
        val breadth = FloatArray(POINTS)
        val wide = FloatArray(POINTS)
        val low = FloatArray(POINTS)
        val high = FloatArray(POINTS)
        val lim = FloatArray(2)
    }
}
