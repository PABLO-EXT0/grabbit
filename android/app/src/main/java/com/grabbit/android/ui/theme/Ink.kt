package com.grabbit.android.ui.theme

import androidx.compose.ui.graphics.Color

/**
 * One printing ink in four tones. [full] is the ink itself; [on] is the text colour that reads on it.
 * [word] is the ink for words on white, [wordNight] for words on the night ground.
 */
data class Ink(
    val name: String,
    val pale: Color,
    val light: Color,
    val full: Color,
    val deep: Color,
    val on: Color,
    val word: Color,
    val wordNight: Color,
)

private fun ink(name: String, pale: Long, light: Long, full: Long, deep: Long, on: Long, word: Long) = Ink(
    name, Color(pale), Color(light), Color(full), Color(deep), Color(on), Color(word), Color(light),
)

private const val WHITE = 0xFFFFFFFF
private const val BLACK = 0xFF14142B

/** The inks in the order the hash picks from. The desktop app has the same table in the same order. */
val Inks: List<Ink> = listOf(
    ink("cobalt", 0xFFC9D3FF, 0xFF7F97FF, 0xFF2547F4, 0xFF1428C4, WHITE, 0xFF2547F4),
    ink("coral", 0xFFFFD2C4, 0xFFFF9A7D, 0xFFFF5A3C, 0xFFDB2D2A, BLACK, 0xFFC4281F),
    ink("marigold", 0xFFFFE7AE, 0xFFFFD05C, 0xFFFFB60A, 0xFFEE8A00, BLACK, 0xFF8F5600),
    ink("jade", 0xFFBDEBDB, 0xFF5CCBA8, 0xFF00A37A, 0xFF007A62, BLACK, 0xFF007A62),
    ink("plum", 0xFFE3CBF4, 0xFFB983E0, 0xFF8A2BC2, 0xFF601A97, WHITE, 0xFF8A2BC2),
    ink("magenta", 0xFFFFD0E8, 0xFFFF8AC6, 0xFFE0218A, 0xFFAB0F63, WHITE, 0xFFC4177A),
    ink("sky", 0xFFC6EBFF, 0xFF6CCBF7, 0xFF0093D6, 0xFF0068A8, BLACK, 0xFF0068A8),
    ink("moss", 0xFFDCEBB4, 0xFFAFCF55, 0xFF5E8C00, 0xFF456800, 0xFF0B0B1C, 0xFF456800),
)

/** FNV-1a, 32 bit, of the lower-case host without a leading "www.", as an index into [Inks]. */
internal fun inkIndex(host: String): Int {
    var hash = 0x811C9DC5.toInt()
    for (byte in host.trim().lowercase(java.util.Locale.ROOT).removePrefix("www.").toByteArray(Charsets.UTF_8)) {
        hash = (hash xor (byte.toInt() and 0xFF)) * 0x01000193
    }
    return (hash.toUInt() % Inks.size.toUInt()).toInt()
}

/** The one ink of a site, always the same one. */
fun inkFor(host: String): Ink = Inks[inkIndex(host)]
