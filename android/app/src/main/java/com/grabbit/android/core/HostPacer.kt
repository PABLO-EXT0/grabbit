package com.grabbit.android.core

import kotlinx.coroutines.delay
import kotlin.math.max
import kotlin.math.min

/**
 * Per-host request pacing (port of grabbit/core/pacing.py): a steady gap with +-30% jitter that widens when a
 * host answers 429/403/a bot check (or much slower than usual) and decays after a run of good replies.
 * Every host has its own state, so one rate-limited site never slows another. While a host is widened it is
 * limited to one transfer at a time. Pure and thread-safe; the clock and random source are injected.
 * [baseGapMs] values are passed per call because page jobs and in-browser jobs use different base gaps.
 */
class HostPacer(
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
    private val rng: () -> Double = { Math.random() },
    private val jitter: Double = JITTER
) {
    private class Host {
        var gap: Long? = null          // null: at the base
        var streak = 0
        var average: Double? = null
        var samples = 0
        var nextStart = Long.MIN_VALUE / 2
        var retryUntil = Long.MIN_VALUE / 2
    }

    private val hosts = HashMap<String, Host>()

    private fun stateOf(name: String) = hosts.getOrPut(key(name)) { Host() }

    @Synchronized
    fun gapMs(host: String, baseGapMs: Long = 0L): Long = hosts[key(host)]?.gap?.let { max(it, baseGapMs) } ?: baseGapMs

    /** True while the host is being backed off. */
    @Synchronized
    fun widened(host: String): Boolean = hosts[key(host)]?.gap != null

    /** How many transfers the host may have at once: 1 while widened, else [normal]. */
    @Synchronized
    fun cap(host: String, normal: Int): Int = if (widened(host)) 1 else normal

    /**
     * Books the next start on [host] and returns how long the caller must wait before it (0 = go now).
     * Concurrent callers get consecutive slots, each a jittered gap after the previous one.
     */
    @Synchronized
    fun reserve(host: String, baseGapMs: Long = 0L): Long {
        val state = stateOf(host)
        val now = clock()
        val wait = max(0L, max(state.nextStart - now, state.retryUntil - now))
        state.nextStart = now + wait + jittered(gapMs(host, baseGapMs))
        return wait
    }

    /** Ms until the host is ready, without booking anything. */
    @Synchronized
    fun waitMs(host: String): Long {
        val state = hosts[key(host)] ?: return 0L
        val now = clock()
        return max(0L, max(state.nextStart - now, state.retryUntil - now))
    }

    /** The host said 429/403: widen the gap and keep away for [retryAfterMs] (honoured, up to 10 min). */
    @Synchronized
    fun limited(host: String, retryAfterMs: Long? = null, baseGapMs: Long = 0L) {
        val state = stateOf(host)
        state.streak = 0
        var widened = max(max(gapMs(host, baseGapMs) * 2, MIN_PENALTY_MS), baseGapMs)
        if (retryAfterMs != null && retryAfterMs > 0) {
            val asked = min(retryAfterMs, RETRY_AFTER_MAX_MS)
            widened = max(widened, min(asked, GAP_MAX_MS))
            state.retryUntil = max(state.retryUntil, clock() + asked)
        }
        state.gap = min(widened, GAP_MAX_MS)
    }

    /** A reply took [ms]. Returns true if it was slow (gap widened); a normal reply counts as a success. */
    @Synchronized
    fun reply(host: String, ms: Long, baseGapMs: Long = 0L): Boolean {
        val state = stateOf(host)
        val avg = state.average
        val slow = avg != null && state.samples >= SLOW_SAMPLES && ms >= SLOW_MIN_MS && ms > SLOW_RATIO * avg
        val weight = if (slow) AVG_WEIGHT / 3 else AVG_WEIGHT
        state.average = if (avg == null) ms.toDouble() else (1 - weight) * avg + weight * ms
        state.samples++
        if (slow) {
            state.streak = 0
            state.gap = min(max(max((gapMs(host, baseGapMs) * 1.5).toLong(), MIN_PENALTY_MS), baseGapMs), GAP_MAX_MS)
        } else success(host, baseGapMs)
        return slow
    }

    /** A good reply: after [DECAY_AFTER] in a row the excess gap halves, ending at the base. */
    @Synchronized
    fun success(host: String, baseGapMs: Long = 0L) {
        val state = stateOf(host)
        state.streak++
        val gap = state.gap ?: return
        if (state.streak < DECAY_AFTER) return
        state.streak = 0
        val excess = ((gap - baseGapMs) * (1 - DECAY_STEP)).toLong()
        state.gap = if (excess < MIN_EXCESS_MS) null else baseGapMs + excess
    }

    /** [gapMs] stretched or shrunk by up to the jitter fraction; never below 0. */
    internal fun jittered(gapMs: Long): Long = max(0L, (gapMs * (1 + jitter * (2 * rng() - 1))).toLong())

    companion object {
        const val JITTER = 0.3
        const val MIN_PENALTY_MS = 2_000L
        const val GAP_MAX_MS = 60_000L
        const val RETRY_AFTER_MAX_MS = 600_000L
        const val DECAY_AFTER = 5
        const val DECAY_STEP = 0.5
        const val MIN_EXCESS_MS = 250L
        const val SLOW_RATIO = 4.0
        const val SLOW_MIN_MS = 1_000L
        const val SLOW_SAMPLES = 3
        const val AVG_WEIGHT = 0.3

        /** Hosts are compared lower-case without a leading "www.". */
        fun key(host: String): String = host.lowercase().removePrefix("www.")
    }
}

/** The app-wide pacer, plus helpers that turn engine errors into pacing outcomes. */
object Pacing {
    val shared = HostPacer()
    /** Base gap between page-resolving (yt-dlp / KVS page) job starts on one host. */
    const val PAGE_GAP_MS = 5_000L

    /** The pacing key for a job: the video page's host when it has one, else the link's host. */
    fun hostFor(url: String?, pageUrl: String? = null): String? = BrowserCompat.hostOf(pageUrl) ?: BrowserCompat.hostOf(url)

    /** Waits for the host's next slot. Null host (unparseable link) is not paced. */
    suspend fun pass(host: String?, baseGapMs: Long, pacer: HostPacer = shared, sleep: suspend (Long) -> Unit = { delay(it) }) {
        if (host == null) return
        val wait = pacer.reserve(host, baseGapMs)
        if (wait > 0) sleep(wait)
    }

    /** True when an error message means the host pushed back (429, 403, 503, bot check). */
    fun isPushback(message: String?): Boolean {
        val e = message.orEmpty()
        return InBrowser.isRateLimited(e) || Regex("""\b(429|403|503)\b""").containsMatchIn(e) ||
            e.contains("too many requests", ignoreCase = true)
    }

    /** Feeds a finished attempt into the pacer: pushback widens (Retry-After honoured), other errors change nothing. */
    fun report(host: String?, error: String?, baseGapMs: Long = 0L, pacer: HostPacer = shared) {
        if (host == null) return
        if (isPushback(error)) pacer.limited(host, InBrowser.retryAfterMs(error), baseGapMs)
    }

    fun succeeded(host: String?, baseGapMs: Long = 0L, pacer: HostPacer = shared) {
        if (host != null) pacer.success(host, baseGapMs)
    }
}
