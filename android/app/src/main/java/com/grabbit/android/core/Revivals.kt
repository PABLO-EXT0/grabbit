package com.grabbit.android.core

/**
 * How often a tab whose page process crashed or was stopped is loaded again: [max] times in [windowMs].
 * A page that brings the engine down every time must not loop; one Android stops now and then must not
 * use up its chances for good.
 */
class Revivals(private val max: Int = 3, private val windowMs: Long = 60_000) {
    private val times = HashMap<Long, List<Long>>()

    fun allow(tab: Long, now: Long): Boolean {
        val recent = times[tab].orEmpty().filter { now - it < windowMs }
        if (recent.size >= max) return false
        times[tab] = recent + now
        return true
    }

    fun forget(tab: Long) {
        times.remove(tab)
    }
}
