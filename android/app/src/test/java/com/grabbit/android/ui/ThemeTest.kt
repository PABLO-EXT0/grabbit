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
        assertEquals(Color(0xFF0F1013), DarkPalette.bg)
        assertEquals(Color(0xFFFFC847), DarkPalette.accent)
        assertEquals(Color(0xFFFFC847), DarkPalette.accentInk)
        assertEquals(DarkPalette, LightPalette)
        assertTrue(DarkPalette.dark && LightPalette.dark)
    }

    @Test
    fun glassAndGlowFollowTheDesktopLook() {
        assertEquals(Color(0xC21F2024), DarkPalette.glass)
        assertEquals(Color(0xF018191D), DarkPalette.glassStrong)
        assertEquals(Color(0x33FFC847), DarkPalette.glow)
        assertEquals(DarkPalette.glass, LightPalette.glass)
    }
}
