package com.grabbit.android.ui

import androidx.compose.ui.graphics.Color
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.data.prefs.ThemeMode
import com.grabbit.android.data.prefs.storedTheme
import com.grabbit.android.ui.theme.DarkPalette
import com.grabbit.android.ui.theme.DayPalette
import com.grabbit.android.ui.theme.LightPalette
import com.grabbit.android.ui.theme.NightPalette
import com.grabbit.android.ui.theme.isNight
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeTest {
    @Test
    fun themeFollowsTheSystemUnlessChosen() {
        assertEquals(ThemeMode.AUTO, GrabbitSettings().themeMode)
        assertEquals(ThemeMode.AUTO, storedTheme(null))
        assertEquals(ThemeMode.AUTO, storedTheme("SEPIA"))
        assertEquals(ThemeMode.DARK, storedTheme("DARK"))
        assertEquals(ThemeMode.LIGHT, storedTheme("LIGHT"))
        assertTrue(isNight(ThemeMode.AUTO, systemDark = true))
        assertFalse(isNight(ThemeMode.AUTO, systemDark = false))
        assertFalse(isNight(ThemeMode.LIGHT, systemDark = true))
        assertTrue(isNight(ThemeMode.DARK, systemDark = false))
    }

    @Test
    fun compressDefaultsToOff() {
        assertEquals(com.grabbit.android.data.prefs.CompressMode.OFF, GrabbitSettings().compress)
    }

    @Test
    fun palettesMatchTokens() {
        assertEquals(Color(0xFFFFFFFF), DayPalette.bg)
        assertEquals(Color(0xFF14142B), DayPalette.text)
        assertEquals(Color(0xFF0B0B1C), NightPalette.bg)
        assertEquals(NightPalette, DarkPalette)
        assertEquals(DayPalette, LightPalette)
        assertTrue(NightPalette.dark)
        assertFalse(DayPalette.dark)
    }

    @Test
    fun surfacesAreFlat() {
        for (p in listOf(DayPalette, NightPalette)) {
            assertEquals(p.surface, p.glass)
            assertEquals(p.surface, p.glassStrong)
            assertEquals(Color.Transparent, p.glow)
            assertEquals(Color.Transparent, p.edge)
        }
    }
}
