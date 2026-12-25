package com.grabbit.android.engine

import kotlinx.coroutines.delay

/**
 * The speed cap shared by every transfer, like the desktop's token bucket (grabbit/core/ratelimit.py):
 * [rate] bytes per second, 0 = unlimited. A chunk may go into debt, which is then paid by waiting.
 */
class TokenBucket(private val clock: () -> Long = System::nanoTime) {
    @Volatile var rate: Long = 0L
        private set
    private var tokens = 0.0
    private var stamp = clock()

    val current: Long @Synchronized get() = rate

    /** Changes the cap at once. */
    @Synchronized fun setRate(value: Long) {
        refill()
        rate = value.coerceAtLeast(0L)
        tokens = minOf(tokens, rate * BURST)
    }

    private fun refill() {
        val now = clock()
        if (rate > 0) tokens = minOf(rate * BURST, tokens + (now - stamp) / 1e9 * rate)
        stamp = now
    }

    /** Takes [bytes] and returns how many milliseconds the caller has to wait for them. */
    @Synchronized fun take(bytes: Long): Long {
        if (rate <= 0 || bytes <= 0) return 0L
        refill()
        tokens -= bytes
        return if (tokens < 0) (-tokens / rate * 1000).toLong() else 0L
    }

    suspend fun acquire(bytes: Long) {
        val wait = take(bytes)
        if (wait > 0) delay(wait)
    }

    /** For the plain (non-coroutine) copy loop in the yt-dlp engine. */
    fun acquireBlocking(bytes: Long) {
        val wait = take(bytes)
        if (wait > 0) Thread.sleep(wait)
    }

    private companion object {
        const val BURST = 0.25 // seconds of traffic that may pass at full speed after a pause
    }
}

object SpeedLimit {
    private const val MIB = 1024L * 1024

    /** Bytes per second for a Speed Limit setting; the same values as the desktop's SPEED_PRESET_LIMITS. */
    fun rateFor(preset: String): Long = when (preset) {
        "half" -> 5 * MIB
        "quiet" -> 1536L * 1024
        else -> preset.removePrefix(OWN).toLongOrNull()?.takeIf { preset.startsWith(OWN) && it >= LEAST } ?: 0L
    }

    private const val OWN = "own-"
    private const val LEAST = 64L * 1024

    /** The setting for a limit of its own, set with the banks on Now. */
    fun preset(limit: Long): String = OWN + limit.coerceAtLeast(LEAST)

    /** What is stored: one of the named settings, a limit of its own, or full speed for anything else. */
    fun known(preset: String?): String {
        val name = preset.orEmpty().trim().lowercase()
        return if (rateFor(name) > 0) name else "full"
    }

    val shared = TokenBucket()
}
