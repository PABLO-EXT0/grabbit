package com.grabbit.android.ui.river

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.nativeCanvas
import com.grabbit.android.ui.theme.Ink
import com.grabbit.android.ui.theme.Inks
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt
import kotlin.random.Random

/** One download on the page, as the river needs it. */
class Flow(
    val id: Long,
    val site: String,
    val ink: Ink,
    val role: Role,
    val speed: Long,
    /** 0 to 1. */
    val level: Float,
    val failed: Boolean = false,
    /** It has just finished: the last of the water runs in. */
    val done: Boolean = false,
    val parts: List<Part> = emptyList(),
    /** Each connection's speed. */
    val speeds: LongArray = LongArray(0),
)

/** The speed that fills a stream's bed. */
private const val BROAD = 9f * 1024 * 1024

/**
 * Everything that moves on Now. The page hands it what is true with [show]; [advance] moves the water on, [draw]
 * puts it on the canvas. Neither allocates once the streams are there.
 */
internal class River {
    /** Counts the frames. Read it only while drawing or placing, so that a frame never recomposes. */
    var frame by mutableIntStateOf(0)
        private set

    private class Item(val id: Long, random: Random) {
        var ink = Inks[0]
        var tones = tonesOf(ink)
        val vessel = Vessel(random)
        var stream: Stream? = null
        var flow: Flow? = null
        val head = Spring(0f, 70f, 11f)
        val curl = Spring(0f, 60f, 9f)
        val widths = FloatArray(STRANDS) { 0.92f }
        var lane = Float.NaN
        var laneTo = 0f
        var half = 0f
        var halfTo = 0f
        var swing = Float.NaN
        var since = 0f
        var gone = false
        var shown = true

        /** Another file is looked at closely. */
        var hidden = false
        /** Dragged by its loose end: the part of the way the finger has pulled it, or -1. */
        var pulled = -1f
        /** Cut by hand; the engine has yet to say that it is paused. */
        var cut = 0f
    }

    private class Disc(val site: String) {
        var tones = tonesOf(Inks[0])
        val x = Spring(0f, 120f, 17f)
        val y = Spring(0f, 120f, 17f)
        val r = Spring(0f, 190f, 13f)
        var run = 0
        var seen = 0
    }

    private class Ghost(val stream: Stream, val tones: Tones, val into: Vessel)

    val bed = Bed()
    val gap = Spring(1f, 190f, 19f)
    private val items = ArrayList<Item>()
    private val discs = ArrayList<Disc>()
    private val ghosts = ArrayList<Ghost>()
    private val mesh = StreamMesh()
    private val brush = StreamBrush()
    private var layout: NowLayout? = null
    private var colors = RiverColors(Color.White, Color.Black, Color.Gray, Color.Red, false)
    private var speed = 0L
    private var press = 0f
    private var clock = 0f
    private var fresh = true
    private var awake = 3f

    /** Still water: no travel, no swinging, everything in its place at once. */
    var still = false

    private val idle = Stream(7).apply { alpha = 0f; free = true }
    private val idleTones = Array(5) { tonesOf(Inks[it]) }
    private var idleOn = false

    /** True while anything has yet to come to rest. */
    val moving: Boolean
        get() {
            if (still) return false
            if (awake > 0f || ghosts.isNotEmpty() || bed.rings.isNotEmpty() || touching || trail > 0f || !gap.still) return true
            if (if (idleOn) idle.alpha < 1f || idle.restless else idle.alpha > 0.012f) return true
            for (i in items.indices) {
                val it = items[i]
                if (it.gone || !it.vessel.still) return true
                val s = it.stream ?: continue
                if (s.flow > 1f || s.restless || !it.head.still || !it.curl.still) return true
            }
            return false
        }

    // ---------- what is true ----------

    fun show(layout: NowLayout, flows: List<Flow>, sources: List<Source>, inkOf: (String) -> Ink, colors: RiverColors, opening: Float) {
        val resized = this.layout?.let { it.width != layout.width || it.k != layout.k } ?: true
        this.layout = layout
        this.colors = colors
        awake = max(awake, if (still) 0.1f else 1.2f)
        bed.unit = layout.unit
        bed.narrowsY = layout.narrowsY
        bed.reach = layout.reach
        bed.stoneUp = layout.stoneUp
        bed.stoneDown = layout.stoneDown
        bed.stoneWide = layout.stoneWide
        press = 1 - opening
        if (!holding) gap.to = gapFor(opening)
        if (resized) {
            gap.jump(gapFor(opening))
            shapeStones(layout)
        }
        banks()
        speed = flows.sumOf { it.speed }

        for (i in items.indices) items[i].shown = false
        flows.forEachIndexed { i, flow ->
            val item = items.firstOrNull { it.id == flow.id && !it.gone } ?: Item(flow.id, Random(flow.id)).also {
                it.vessel.picture(pictures[flow.id])
                items.add(it)
            }
            item.shown = true
            item.flow = flow
            item.hidden = layout.close && i > 0
            if (item.ink != flow.ink) {
                item.ink = flow.ink
                item.tones = tonesOf(flow.ink)
            }
            if (item.cut > 0 && flow.role == Role.HELD) item.cut = 0f
            val v = item.vessel
            v.parts(flow.parts)
            v.level.to = flow.level
            v.split.to = if (layout.close && flow.parts.size > 1) 1f else 0f
            strandWidths(flow.speeds, item.widths)
            val p = layout.places[i]
            if (fresh || resized || still) v.jump(p.x, p.y, p.w, p.h)
            else {
                if (item.stream == null && item.since == 0f && v.x.x == 0f) v.jump(p.x + 30 * layout.k, p.y + 60 * layout.k, p.w * 0.6f, p.h * 0.6f)
                v.go(p.x, p.y, p.w, p.h)
            }
            if (fresh || still) v.settle()
        }
        for (i in items.indices) if (!items[i].shown) items[i].gone = true

        val places = layout.springs(sources)
        for (d in discs) d.r.to = 0f
        sources.forEachIndexed { i, s ->
            val p = places[i]
            val disc = discs.firstOrNull { it.site == s.site } ?: Disc(s.site).also {
                it.x.jump(p.x)
                it.y.jump(p.y)
                discs.add(it)
            }
            disc.tones = tonesOf(inkOf(s.site))
            disc.run = s.run
            disc.x.to = p.x
            disc.y.to = p.y
            disc.r.to = p.h
            if (fresh || resized || still) {
                disc.x.jump(p.x)
                disc.y.jump(p.y)
                disc.r.jump(p.h)
            }
        }
        idleOn = flows.isEmpty() && sources.isEmpty()
        val first = fresh
        fresh = false
        if (still || first) settle(first)
        if (first && !still) idle.alpha = 0f // the list may only not have been read yet
    }

    /** A picture can be ready before its file has a place. */
    private val pictures = HashMap<Long, ImageBitmap?>()

    fun picture(id: Long, picture: ImageBitmap?) {
        pictures[id] = picture
        items.firstOrNull { it.id == id && !it.gone }?.vessel?.picture(picture)
        awake = max(awake, 0.1f)
        if (still) frame++
    }

    /** Runs ahead, unseen, until everything lies where it belongs. */
    private fun settle(first: Boolean) {
        val s = still
        still = true
        repeat(if (first) 40 else 14) { move(0.1f) }
        still = s
        for (i in items.indices) items[i].stream?.let { if (!it.free) it.head = 1f }
        frame++
    }

    private fun gapFor(opening: Float): Float {
        val l = layout ?: return 1f
        return lerp(20 * l.unit, l.gapFull, opening)
    }

    private fun banks() {
        val l = layout ?: return
        bed.bankLeft = l.bankLeft(gap.x)
        bed.bankRight = l.bankRight(gap.x)
    }

    // ---------- the hands ----------

    private var touching = false
    private var holding = false
    private var held = 0f

    fun touch(x: Float, y: Float, down: Boolean) {
        if (still) return
        if (down) bed.rings.add(Ring(x, y, 60f * 26f * bed.unit, 620f * bed.unit))
        else if (touching) {
            bed.fingerSpeed = lerp(bed.fingerSpeed, ((x - bed.fingerX) * 60f).coerceIn(-2600f, 2600f), 0.35f)
            bed.fingerStir = 1f
        }
        bed.fingerX = x
        bed.fingerY = y
        touching = true
    }

    fun lift() {
        touching = false
        awake = max(awake, 1.5f)
    }

    /** Takes hold of a bank. */
    fun hold() {
        holding = true
        held = gap.x
        gap.k = 900f
        gap.c = 46f
    }

    /** Moves the banks as the finger moves the [left] or the right one by [dx], and returns the opening, 0 to 1. */
    fun squeeze(dx: Float, left: Boolean): Float {
        val l = layout ?: return 1f
        held -= dx / (if (left) 0.62f else -0.38f)
        gap.to = held.coerceIn(20 * l.unit, l.gapFull * 1.03f)
        awake = max(awake, 1f)
        if (still) settle(false)
        return ((gap.to - 20 * l.unit) / (l.gapFull - 20 * l.unit)).coerceIn(0f, 1f)
    }

    fun release(opening: Float) {
        holding = false
        gap.k = 190f
        gap.c = 19f
        gap.to = gapFor(opening)
        awake = max(awake, 1f)
        if (still) settle(false)
    }

    private val knife = FloatArray(48)
    private var points = 0
    private var trail = 0f

    fun onWater(x: Float, y: Float): Boolean {
        for (i in items.indices) {
            val s = items[i].stream ?: continue
            if (s.free || y < s.top || y > s.bottom) continue
            for (k in 0 until POINTS) if (abs(s.pa[k] - y) < 26 * bed.unit && abs(s.pc[k] - x) < max(s.up, s.down) * 0.6f + 6 * bed.unit) return true
        }
        return false
    }

    /** The knife goes on to ([x], [y]). Returns the download whose stream it has just cut, or 0. */
    fun cut(x: Float, y: Float, start: Boolean): Long {
        if (start) points = 0
        if (points == knife.size / 2) {
            System.arraycopy(knife, 2, knife, 0, knife.size - 2)
            points--
        }
        knife[points * 2] = x
        knife[points * 2 + 1] = y
        points++
        trail = 0.22f
        if (points < 2) return 0
        val px = knife[points * 2 - 4]
        val py = knife[points * 2 - 3]
        for (i in items.indices) {
            val item = items[i]
            val s = item.stream ?: continue
            if (item.gone || s.free || s.head < 1f || item.flow?.role != Role.RUN || item.flow?.done == true) continue
            val u = crossing(s.pc, s.pa, px, py, x, y)
            if (u > 0.04f && u < 0.985f) {
                sever(item, u)
                item.cut = 3f
                if (!still) bed.rings.add(Ring(x, y, 150f * 26f * bed.unit, 620f * bed.unit))
                return item.id
            }
        }
        return 0
    }

    private fun sever(item: Item, u: Float) {
        val s = item.stream ?: return
        if (still) {
            s.free = true
            return
        }
        val low = s.split(u.coerceIn(0.1f, 0.94f) * s.head)
        letGo(low, item)
        item.head.x = s.head
        item.head.v = -1.6f
        item.curl.x = 0f
        item.curl.v = 3f
        item.since = 0f
    }

    /** Water that has been let go runs on to its end and is gone. */
    private fun letGo(stream: Stream, item: Item) {
        if (still) return
        stream.flow = max(stream.flow, 500 * bed.unit)
        ghosts.add(Ghost(stream, item.tones, item.vessel))
    }

    /** Pulls the loose end of a held download to [y]; true once it is far enough to join. */
    fun pull(id: Long, y: Float): Boolean {
        val item = items.firstOrNull { it.id == id && !it.gone } ?: return false
        val s = item.stream ?: return false
        item.pulled = ((y - s.fromY) / (s.toY - s.fromY)).coerceIn(0.08f, 1f)
        awake = max(awake, 1f)
        if (still) settle(false)
        return item.pulled > 0.45f
    }

    fun drop(id: Long) {
        items.firstOrNull { it.id == id }?.pulled = -1f
        awake = max(awake, 1f)
        if (still) settle(false)
    }

    /** Where a held download's loose end is; x is NaN when it has none. */
    fun looseX(id: Long): Float {
        frame
        val s = loose(id) ?: return Float.NaN
        return s.pc[POINTS - 1]
    }

    fun looseY(id: Long): Float = loose(id)?.let { it.pa[POINTS - 1] } ?: 0f

    private fun loose(id: Long): Stream? {
        for (i in items.indices) if (items[i].id == id && !items[i].gone) return items[i].stream?.takeIf { it.free }
        return null
    }

    /** How far a file still is from its place, down the page. */
    fun offsetY(id: Long): Float {
        frame
        for (i in items.indices) if (items[i].id == id && !items[i].gone) return items[i].vessel.y.x - items[i].vessel.y.to
        return 0f
    }

    // ---------- time ----------

    /** Moves everything on by [seconds]. */
    fun advance(seconds: Float) {
        if (still) return
        move(seconds.coerceIn(0f, 0.05f))
        frame++
    }

    private fun move(dt: Float) {
        val l = layout ?: return
        clock += if (still) 0f else dt
        awake -= dt
        trail -= dt
        gap.step(dt)
        banks()
        bed.fingerNear += ((if (touching) 1f else 0f) - bed.fingerNear) * ease(dt, 0.07f)
        if (!touching && bed.fingerNear < 0.02f) bed.fingerY = -1e9f
        bed.fingerStir *= exp(-dt * 14)
        bed.fingerSpeed *= exp(-dt * 9)
        for (i in bed.rings.indices.reversed()) {
            val r = bed.rings[i]
            r.r += r.v * dt
            r.g *= exp(-dt * 2.4f)
            if (r.r > 330 * bed.unit) bed.rings.removeAt(i)
        }
        for (i in discs.indices.reversed()) {
            val d = discs[i]
            d.x.step(dt)
            d.y.step(dt)
            d.r.step(dt)
            d.seen = 0
            if (d.r.to == 0f && d.r.still) discs.removeAt(i)
        }
        lanes(l)
        var after = 0
        var heldAt = 0
        for (i in items.indices) {
            val item = items[i]
            val flow = item.flow ?: continue
            if (item.gone) continue
            val held = flow.role == Role.HELD || item.cut > 0
            steer(l, item, flow, held, if (held) heldAt++ else after++, dt)
        }
        for (i in items.indices.reversed()) {
            val item = items[i]
            val v = item.vessel
            val flowing = if (item.gone || still) 0f else sqrt((item.flow?.speed ?: 0) / BROAD).coerceIn(0f, 1f)
            v.step(dt, flowing)
            if (item.gone) {
                item.stream?.let { letGo(it, item) }
                item.stream = null
                v.show -= dt * 2.6f
                v.y.x += dt * 90 * l.k
                if (v.show <= 0f || still) {
                    items.removeAt(i)
                    if (items.none { it.id == item.id }) pictures.remove(item.id)
                }
            } else if (v.show < 1f) v.show = min(1f, v.show + dt * 4)
        }
        for (i in ghosts.indices.reversed()) {
            val g = ghosts[i]
            val s = g.stream
            s.toX = g.into.x.x + g.into.w.x / 2
            s.toY = max(s.narrowsEnd(l), g.into.y.x + 3)
            s.torn = min(1f, s.torn + dt * 5)
            s.tail += s.flow * dt / s.length
            if (s.tail >= 0.97f) ghosts.removeAt(i) else s.step(dt, bed, true)
        }
        idle(l, dt)
    }

    private fun Stream.narrowsEnd(l: NowLayout) = l.narrowsY + 110 * l.unit

    private var laneIds = IntArray(8)

    private fun lanes(l: NowLayout) {
        if (laneIds.size < items.size) laneIds = IntArray(items.size * 2)
        var n = 0
        var sum = 0f
        for (i in items.indices) {
            val item = items[i]
            val s = item.stream
            if (item.gone || item.cut > 0 || item.flow?.role != Role.RUN || s == null) continue
            laneIds[n++] = i
            sum += max(9 * l.unit, s.down)
        }
        if (n == 0) return
        // Neighbours change places, so that they cross on their way.
        var i = 1
        while (i + 1 < n) {
            val a = laneIds[i]
            laneIds[i] = laneIds[i + 1]
            laneIds[i + 1] = a
            i += 2
        }
        val room = (bed.bankRight - bed.bankLeft) * 0.86f
        var at = (bed.bankLeft + bed.bankRight) / 2 - room / 2
        for (q in 0 until n) {
            val item = items[laneIds[q]]
            val h = room * max(9 * l.unit, item.stream!!.down) / sum
            item.laneTo = at + h / 2
            item.halfTo = h / 2 * 1.16f
            at += h
        }
    }

    /** Everything that shapes a stream follows from its download. */
    private fun steer(l: NowLayout, item: Item, flow: Flow, held: Boolean, index: Int, dt: Float) {
        val u = bed.unit
        val v = item.vessel
        if (item.cut > 0) item.cut -= dt
        if (flow.done) {
            item.stream?.let { letGo(it, item) }
            item.stream = null
            return
        }
        var disc: Disc? = null
        for (i in discs.indices) if (discs[i].site == flow.site) disc = discs[i]
        if (disc == null || (held && index >= HELD_STREAMS)) {
            item.stream = null
            return
        }
        val now = item.stream
        val s = now ?: Stream(item.id.toInt()).also {
            item.stream = it
            it.head = 0.02f
            it.alpha = if (held) 0f else 1f
            it.free = held
        }
        if (held && !s.free) {
            if (flow.failed || item.cut <= 0) sever(item, 0.6f)
            s.free = true
        }
        item.since += dt
        val r = sqrt(flow.speed / BROAD).coerceIn(0f, 1.3f)
        s.alpha += ((if (item.hidden) 0f else 1f) - s.alpha) * ease(dt, 0.12f)

        val down = if (held) 54f else max(12f, 107 * r)
        val up = if (held) (if (flow.failed) 46f else 60f) else max(19f, (146 + 40 * press) * 0.8f * r.pow(0.72f - 0.4f * press))
        if (now == null) {
            s.down = down * u
            s.up = up * u
        }
        s.down += (down * u - s.down) * ease(dt, 0.32f)
        s.up += (up * u - s.up) * ease(dt, 0.42f)
        val pace = if (held || still || flow.speed < 1000) 0f else (70 + 370 * r) * u
        s.flow += (pace - s.flow) * ease(dt, if (held) 0.12f else 0.35f)
        if (s.flow < 1f && pace == 0f) s.flow = 0f
        s.sag += ((if (held) 0f else (1 - r * 1.3f).coerceIn(0f, 1f) * 0.8f * (1 - press)) - s.sag) * ease(dt, 0.5f)
        s.fromX = disc.x.x
        s.fromY = disc.y.x
        if (held) {
            item.laneTo = disc.x.x - 30 * u
            item.halfTo = 20 * u
            s.swing += (170 * u - s.swing) * ease(dt, 0.3f)
        } else {
            val k = disc.seen++
            val want = if (disc.run > 1) (k / (disc.run - 1f) - 0.5f) * 420 * u else 170 * u
            item.swing = if (item.swing.isNaN()) want else item.swing + (want - item.swing) * ease(dt, 0.25f)
            s.swing = item.swing
        }
        if (item.lane.isNaN()) {
            item.lane = item.laneTo
            item.half = item.halfTo
        }
        item.lane += (item.laneTo - item.lane) * ease(dt, 0.16f)
        item.half += (item.halfTo - item.half) * ease(dt, 0.16f)
        s.laneX = item.lane
        s.laneHalf = item.half
        s.toY = max(v.y.x + 3, s.narrowsEnd(l))
        s.toX = v.x.x + v.w.x / 2
        s.pass = !held && index > 0 && !l.close
        if (s.pass) {
            s.passY = s.toY - 58 * l.k
            s.passX = v.x.x + 4 * l.k + (if (index % 2 == 1) -5 else 5) * l.k
        }
        val wide = min(s.down * 1.02f, (v.w.x - s.down * 0.36f) * 0.92f).coerceAtLeast(5 * u)
        s.toWide += (wide - s.toWide) * ease(dt, 0.2f)

        val strands = s.strands
        if (held) {
            val rest = (if (flow.failed) 60f else 74f) * u / s.length
            item.head.to = if (item.pulled >= 0) item.pulled else rest
            if (now == null || still) item.head.jump(item.head.to)
            item.head.step(dt)
            s.head = item.head.x.coerceIn(0.03f, 1f)
            item.curl.to = if (flow.failed || item.pulled >= 0) 0f else 1f
            if (now == null || still) item.curl.jump(item.curl.to)
            item.curl.step(dt)
            s.curl = item.curl.x.coerceIn(0f, 1.25f)
            for (i in strands.indices) {
                val st = strands[i]
                st.thick += (0.92f - st.thick) * ease(dt, 0.3f)
                val at = 0.05f + st.long * 0.85f
                if (flow.failed && (item.since > at || still)) {
                    if (!st.snapped) {
                        st.snapped = true
                        if (!still) st.snapBack(700 * u)
                    }
                    st.snap += (1 - st.snap) * ease(dt, 0.12f)
                }
            }
        } else {
            for (i in strands.indices) {
                val st = strands[i]
                st.snapped = false
                st.snap *= 1 - ease(dt, 0.12f)
                st.thick += (item.widths[i] - st.thick) * ease(dt, 0.4f)
            }
            item.pulled = -1f
            item.curl.jump(item.curl.x * (1 - ease(dt, 0.09f)))
            s.curl = if (item.curl.x < 0.01f) 0f else item.curl.x
            if (s.curl < 0.3f) s.free = false
            if (s.head < 1f) {
                s.head = if (still) 1f else min(1f, s.head + dt * (0.55f + 1.5f * s.head))
                if (s.head >= 1f && !still) {
                    v.drop(0.5f, 420f)
                    bed.rings.add(Ring(s.toX, v.y.x, 160f * 26f * u, 620f * u))
                }
            }
        }
        s.step(dt, bed, !still)
    }

    /** Nothing to do: one calm bundle of threads, one of every ink, still there to be played with. */
    private fun idle(l: NowLayout, dt: Float) {
        val s = idle
        val on = idleOn && ghosts.isEmpty()
        s.alpha += ((if (on) 1f else 0f) - s.alpha) * ease(dt, if (on) 0.5f else 0.15f)
        if (on && s.alpha > 0.995f) s.alpha = 1f
        if (!on && s.alpha < 0.012f) return
        s.fromY = -30 * l.unit
        s.fromX = l.width * 0.5f
        s.swing = 160 * l.unit
        s.laneX = (bed.bankLeft + bed.bankRight) / 2
        s.laneHalf = 30 * l.unit
        s.toY = l.height + 60 * l.unit
        s.toX = l.width * 0.44f
        s.toWide = 90 * l.unit
        s.up = 92 * l.unit
        s.down = 92 * l.unit
        for (i in s.strands.indices) s.strands[i].thick = 0.62f
        s.step(dt, bed, !still)
    }

    // ---------- the picture ----------

    /** [from] and [to] are the part of the page on the screen. */
    fun draw(scope: DrawScope, from: Float, to: Float) = with(scope) {
        frame
        val l = layout ?: return@with
        val canvas = drawContext.canvas.nativeCanvas
        brush.begin(size.width, from, to, colors.night)
        for (i in ghosts.indices) stream(ghosts[i].stream, ghosts[i].tones, canvas, from, to, null)
        if (idle.alpha > 0.012f) stream(idle, idleTones[0], canvas, from, to, idleTones)
        for (i in items.indices) items[i].stream?.let { stream(it, items[i].tones, canvas, from, to, null) }
        brush.end(canvas)
        for (i in items.indices) {
            val item = items[i]
            val v = item.vessel
            if (item.hidden) continue
            if (v.y.x > to || v.y.x + v.h.x < from) continue
            v.draw(this, item.ink, colors, bed.unit, density, item.flow?.role == Role.RUN && !still)
        }
        if (from < l.narrowsY + l.stoneDown) {
            stone(left = true, l)
            stone(left = false, l)
            for (i in discs.indices) disc(discs[i])
        }
        for (i in bed.rings.indices) {
            val r = bed.rings[i]
            val f = 1 - r.r / (210 * bed.unit * 1.5f)
            if (f > 0) drawCircle(colors.ink, r.r, Offset(r.x, r.y), f * 0.28f, thin)
        }
        slash()
    }

    private fun stream(s: Stream, tones: Tones, canvas: android.graphics.Canvas, from: Float, to: Float, each: Array<Tones>?) {
        if (s.alpha < 0.012f || s.bottom < from || s.top > to) return
        mesh.fill(s, tones, bed.unit, bed.unit / 0.64f, brush.pixel, each)
        brush.print(canvas, mesh, s)
    }

    private val stonePath = Path()
    private val stoneRight = Path()

    /** The banks are stones the water has worn: blunt upstream, drawn out downstream. */
    private fun shapeStones(l: NowLayout) {
        val c = 13 * l.unit
        for (side in 0..1) {
            val path = if (side == 0) stonePath else stoneRight
            val dir = if (side == 0) 1 else -1
            path.reset()
            path.moveTo(0f, -l.stoneUp + c * 1.6f)
            path.quadraticTo(0f, -l.stoneUp - l.unit, dir * c, -l.stoneUp + 2 * l.unit)
            for (i in 3..47) {
                val q = -1 + i / 25f
                path.lineTo(dir * max(c * 0.8f, Bed.belly(q) * l.stoneWide), q * (if (q < 0) l.stoneUp else l.stoneDown))
            }
            path.quadraticTo(dir * l.unit, l.stoneDown + 4 * l.unit, 0f, l.stoneDown - c * 2.2f)
            path.close()
        }
        val w = 5.2f * l.k
        chevrons.reset()
        for (i in 0..1) {
            val x = (i * 6f - 6f) * l.k
            chevrons.moveTo(x, -w)
            chevrons.lineTo(x + w, 0f)
            chevrons.lineTo(x, w)
        }
        chevronLine = Stroke(2.2f * l.k, cap = StrokeCap.Round, join = StrokeJoin.Round)
        thin = Stroke(1.4f * l.k)
        wide = Stroke(5f * l.k, cap = StrokeCap.Round)
        fine = Stroke(1.9f * l.k, cap = StrokeCap.Round)
    }

    private val chevrons = Path()
    private var chevronLine = Stroke(1f)
    private var thin = Stroke(1f)
    private var wide = Stroke(1f)
    private var fine = Stroke(1f)

    private fun DrawScope.stone(left: Boolean, l: NowLayout) {
        val x = if (left) bed.bankLeft - l.stoneWide else bed.bankRight + l.stoneWide
        translate(x, l.narrowsY) { drawPath(if (left) stonePath else stoneRight, colors.ink) }
        translate(x + (if (left) 10.5f else -10.5f) * l.k, l.narrowsY + 4 * l.k) {
            if (left) drawPath(chevrons, colors.paper, style = chevronLine)
            else scale(-1f, 1f, Offset.Zero) { drawPath(chevrons, colors.paper, style = chevronLine) }
        }
    }

    private val discPath = Path()

    /** The disc swells with what it gives. */
    private fun DrawScope.disc(d: Disc) {
        val r = d.r.x
        if (r < 0.5f) return
        val beat = if (d.run > 0 && !still) sqrt(speed / BROAD).coerceIn(0f, 1f) else 0f
        discPath.rewind()
        for (i in 0..40) {
            val a = i / 40f * TAU
            val w = r * (1 + beat * (0.012f * Sine.of(a * 3 + clock * 2.6f) + 0.01f * Sine.of(a * 5 - clock * 3.7f)))
            val x = d.x.x + Sine.of(a + TAU / 4) * w
            val y = d.y.x + Sine.of(a) * w
            if (i == 0) discPath.moveTo(x, y) else discPath.lineTo(x, y)
        }
        discPath.close()
        drawPath(discPath, d.tones.ink.full)
    }

    /** The knife's trail: a bright slit that closes at once. */
    private fun DrawScope.slash() {
        if (trail <= 0f || points < 2) return
        val f = trail / 0.22f
        for (pass in 0..1) {
            for (i in max(1, points - 14) until points) {
                val a = i * 2
                drawLine(
                    if (pass == 0) colors.paper else colors.ink, Offset(knife[a - 2], knife[a - 1]), Offset(knife[a], knife[a + 1]),
                    (if (pass == 0) wide else fine).width * f, StrokeCap.Round,
                )
            }
        }
    }

    private companion object {
        /** So many held downloads keep an end of water; it must not crowd the springs. */
        const val HELD_STREAMS = 3
        private val toned = HashMap<String, Tones>()
        fun tonesOf(ink: Ink): Tones = toned.getOrPut(ink.name) { Tones(ink) }
    }
}
