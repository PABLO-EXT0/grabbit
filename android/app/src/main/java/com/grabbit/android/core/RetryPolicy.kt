package com.grabbit.android.core

import java.io.FileNotFoundException
import java.io.IOException

/**
 * Decides whether a failed download was merely interrupted (network drop, doze, the WebView paused while the
 * screen was off) and should be tried again, and how long to wait first. Genuine failures stay failures.
 */
object RetryPolicy {
    const val MAX_RETRIES = 3
    private const val BASE_MS = 5_000L
    private const val MAX_MS = 60_000L

    private val INTERRUPT_MARKERS = listOf(
        "timed out", "timeout", "connection reset", "connection abort", "connection closed",
        "unexpected end of stream", "stream was reset", "broken pipe", "canceled", "software caused",
        "network is unreachable", "unable to resolve host", "interrupt", "stalled", "unexpected end of file"
    )
    private val GENUINE_MARKERS = listOf(
        "drm", "protected content", "no space left", "http error 401", "http error 403", "http error 404",
        "rate-limit", "sign in", "log in", "not a bot", "empty file", "web page instead"
    )

    /** Seconds-scale backoff for the [attempt]th retry (1-based): 5 s, 10 s, 20 s, capped. */
    fun backoffMs(attempt: Int): Long =
        (BASE_MS shl (attempt - 1).coerceIn(0, 10)).coerceAtMost(MAX_MS)

    fun shouldRetry(error: Throwable, attemptsSoFar: Int): Boolean =
        attemptsSoFar < MAX_RETRIES && isInterruption(error)

    /** What to do with a failed download. */
    enum class Next { RETRY, WAIT_FOR_NETWORK, FAIL }

    /**
     * With no connection there is nothing to count tries against: anything but a genuine failure waits for it.
     * Online, an interruption gets [MAX_RETRIES] tries.
     */
    fun next(error: Throwable, attemptsSoFar: Int, online: Boolean): Next = when {
        !online && !isGenuine(error) -> Next.WAIT_FOR_NETWORK
        shouldRetry(error, attemptsSoFar) -> Next.RETRY
        else -> Next.FAIL
    }

    private fun chain(error: Throwable) = generateSequence(error) { it.cause?.takeIf { c -> c !== it } }.take(6).toList()

    private fun isGenuine(error: Throwable): Boolean {
        val chain = chain(error)
        val text = chain.joinToString(" | ") { it.message.orEmpty() }.lowercase()
        return GENUINE_MARKERS.any { it in text } || chain.any { it is FileNotFoundException }
    }

    fun isInterruption(error: Throwable): Boolean {
        if (isGenuine(error)) return false
        val chain = chain(error)
        val text = chain.joinToString(" | ") { it.message.orEmpty() }.lowercase()
        if (chain.any { it is IOException }) return true
        return INTERRUPT_MARKERS.any { it in text }
    }
}
