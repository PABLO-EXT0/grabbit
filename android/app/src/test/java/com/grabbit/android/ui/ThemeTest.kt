package com.grabbit.android.ui

import androidx.compose.ui.graphics.Color
import com.grabbit.android.data.prefs.GrabbitSettings
import com.grabbit.android.data.prefs.ThemeMode
import com.grabbit.android.ui.theme.DarkPalette
import com.grabbit.android.ui.theme.LightPalette
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeTest {
    @Test
    fun themeDefaultsToDark() {
        assertEquals(ThemeMode.DARK, GrabbitSettings().themeMode)
    }

    @Test
    fun compressDefaultsToOff() {
        assertEquals(com.grabbit.android.data.prefs.CompressMode.OFF, GrabbitSettings().compress)
    }

    @Test
    fun palettesMatchTokens() {
        assertEquals(Color(0xFF0B090E), DarkPalette.bg)
        assertEquals(Color(0xFFFF4A8D), DarkPalette.accent)
        assertEquals(Color(0xFF23000F), DarkPalette.onAccent)
        assertEquals(DarkPalette, LightPalette)
        assertTrue(DarkPalette.dark && LightPalette.dark)
    }

    @Test
    fun surfacesAreFlat() {
        assertEquals(Color(0xFF1A171F), DarkPalette.glass)
        assertEquals(Color(0xFF1A171F), DarkPalette.glassStrong)
        assertEquals(Color.Transparent, DarkPalette.glow)
        assertEquals(Color.Transparent, DarkPalette.edge)
        assertEquals(DarkPalette.glass, LightPalette.glass)
    }
}
