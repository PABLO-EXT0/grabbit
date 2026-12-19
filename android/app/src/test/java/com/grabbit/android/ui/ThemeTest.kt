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
    fun themeDefaultsToAuto() {
        assertEquals(ThemeMode.AUTO, GrabbitSettings().themeMode)
    }

    @Test
    fun compressDefaultsToOff() {
        assertEquals(com.grabbit.android.data.prefs.CompressMode.OFF, GrabbitSettings().compress)
    }

    @Test
    fun palettesMatchTokens() {
        assertEquals(Color(0xFF111214), DarkPalette.bg)
        assertEquals(Color(0xFFFFC847), DarkPalette.accent)
        assertEquals(Color(0xFFFAF8F3), LightPalette.bg)
        assertEquals(Color(0xFF8A5F00), LightPalette.accentInk)
        assertTrue(DarkPalette.dark && !LightPalette.dark)
    }

    @Test
    fun glassAndGlowFollowTheDesktopLook() {
        assertEquals(Color(0xB81B1D21), DarkPalette.glass)
        assertEquals(Color(0x2EFFC847), DarkPalette.glow)
        assertEquals(Color(0xC8FFFFFF), LightPalette.glass)
    }
}
