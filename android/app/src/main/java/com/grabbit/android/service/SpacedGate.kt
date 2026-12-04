package com.grabbit.android.service

import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Lets callers through one at a time, at least [gapMs] apart. */
internal class SpacedGate(
    private val gapMs: Long,
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
    private val sleep: suspend (Long) -> Unit = { delay(it) }
) {
    private val mutex = Mutex()
    private var last: Long? = null

    suspend fun pass() = mutex.withLock {
        val wait = last?.let { it + gapMs - clock() } ?: 0L
        if (wait > 0) sleep(wait)
        last = clock()
    }
}
