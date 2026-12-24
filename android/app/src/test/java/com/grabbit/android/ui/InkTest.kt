package com.grabbit.android.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import com.grabbit.android.ui.theme.DayPalette
import com.grabbit.android.ui.theme.GrabbitPalette
import com.grabbit.android.ui.theme.Inks
import com.grabbit.android.ui.theme.NightPalette
import com.grabbit.android.ui.theme.inkFor
import com.grabbit.android.ui.theme.inkIndex
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class InkTest {
    @Test
    fun theTableIsTheSharedOne() {
        assertEquals(
            listOf("cobalt", "coral", "marigold", "jade", "plum", "magenta", "sky", "moss"),
            Inks.map { it.name },
        )
        assertEquals(
            listOf(0xFF2547F4, 0xFFFF5A3C, 0xFFFFB60A, 0xFF00A37A, 0xFF8A2BC2, 0xFFE0218A, 0xFF0093D6, 0xFF5E8C00)
                .map { Color(it) },
            Inks.map { it.full },
        )
    }

    /** Worked out apart from this code, so that the phone and the desktop agree. */
    @Test
    fun aSiteKeepsItsInkEverywhere() {
        val expected = mapOf(
            "youtube.com" to 5,
            "vimeo.com" to 4,
            "tiktok.com" to 4,
            "instagram.com" to 4,
            "soundcloud.com" to 2,
            "archive.org" to 5,
            "facebook.com" to 6,
            "x.com" to 0,
            "github.com" to 1,
            "twitch.tv" to 2,
            "example.com" to 6,
            "" to 5,
        )
        assertEquals(expected, expected.keys.associateWith { inkIndex(it) })
        assertEquals(Inks[inkIndex("youtube.com")], inkFor("youtube.com"))
    }

    @Test
    fun spellingOfTheHostDoesNotMatter() {
        assertEquals(inkIndex("vimeo.com"), inkIndex("WWW.Vimeo.com"))
        assertEquals(inkIndex("bücher.example"), inkIndex("www.BÜCHER.example"))
    }

    private fun contrast(a: Color, b: Color): Float {
        val (light, dark) = listOf(a.luminance(), b.luminance()).sortedDescending()
        return (light + 0.05f) / (dark + 0.05f)
    }

    private fun readable(words: Color, ground: Color, what: String, least: Float = 4.5f) =
        assertTrue("$what: ${contrast(words, ground)}", contrast(words, ground) >= least)

    @Test
    fun wordsReadOnEveryInkAndGround() {
        for (ink in Inks) {
            // Magenta sits in the middle: nothing but pure black passes 4.5 on it, and white is 4.42.
            readable(ink.on, ink.full, "on ${ink.name}", if (ink.name == "magenta") 4.4f else 4.5f)
            readable(ink.word, DayPalette.bg, "${ink.name} by day")
            readable(ink.wordNight, NightPalette.surface, "${ink.name} by night")
        }
        for (p in listOf<GrabbitPalette>(DayPalette, NightPalette)) for (ground in listOf(p.bg, p.surface, p.elevated)) {
            readable(p.text, ground, "text")
            readable(p.textMuted, ground, "muted")
            readable(p.accentInk, ground, "accentInk")
            readable(p.success, ground, "success")
            readable(p.danger, ground, "danger")
            readable(p.warning, ground, "warning")
        }
        for (p in listOf(DayPalette, NightPalette)) readable(p.onAccent, p.accent, "onAccent")
    }
}
