package com.grabbit.android.ui

import com.grabbit.android.ui.common.Rope
import com.grabbit.android.ui.screens.bob
import com.grabbit.android.ui.screens.settingMatches
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class RopeTest {
    @Test
    fun calmWaterStaysNearItsRestAtAnyTime() {
        val rope = Rope(3)
        for (x in 0..1200 step 40) for (t in 0..600 step 7) {
            assertTrue(abs(rope.sway(x.toFloat(), t.toFloat())) < 7f)
            assertTrue(abs(bob(x.toLong(), 1, 2, t.toFloat())) < 8f)
        }
    }

    @Test
    fun aTouchMovesTheWaterWhereItIsAndDiesDown() {
        val rope = Rope(3)
        fun pushedBy(x: Float, t: Float): Float = rope.sway(x, t) - Rope(3).sway(x, t)
        rope.push(200f, 50f)
        assertTrue("the wave is felt", (0..20).any { abs(pushedBy(200f + it * 5f, 50.15f)) > 2f })
        assertEquals("not yet far away", 0f, pushedBy(900f, 50.1f), 0.01f)
        assertEquals("over", 0f, pushedBy(200f, 53f), 0f)
    }

    @Test
    fun theLookIsFoundInTheSettings() {
        val words = "look theme day night dark light mode system colours colors appearance"
        for (query in listOf("dark", "Theme", "night mode")) assertTrue(query, settingMatches(query, words))
    }
}
