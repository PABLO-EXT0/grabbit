package com.grabbit.android.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RevivalsTest {
    @Test
    fun `a page that keeps crashing is given up, and tried again later`() {
        val revivals = Revivals(max = 3, windowMs = 60_000)
        repeat(3) { assertTrue(revivals.allow(1, it * 1_000L)) }
        assertFalse(revivals.allow(1, 4_000))
        assertTrue("another tab has its own count", revivals.allow(2, 4_000))
        assertTrue(revivals.allow(1, 61_000))
    }

    @Test
    fun `stops far apart never use a tab up`() {
        val revivals = Revivals()
        repeat(20) { assertTrue(revivals.allow(1, it * 600_000L)) }
    }
}
