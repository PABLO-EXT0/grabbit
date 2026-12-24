package com.grabbit.android.ui.theme

import android.app.Activity
import android.graphics.drawable.ColorDrawable
import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import com.grabbit.android.R
import com.grabbit.android.data.prefs.ThemeMode

/** The colours of River: ink on paper, by day and by night. */
data class GrabbitPalette(
    val bg: Color,
    val surface: Color,
    val elevated: Color,
    val border: Color,
    val text: Color,
    val textMuted: Color,
    /** The one filled action of a view and whatever is chosen: ink, with paper-coloured words on it. */
    val accent: Color,
    val accentHover: Color,
    val accentSoft: Color,
    val onAccent: Color,
    /** An ink that stands out from the text and still reads as words. */
    val accentInk: Color,
    val success: Color,
    val danger: Color,
    val warning: Color,
    val glass: Color,
    val edge: Color,
    val glow: Color,
    val dark: Boolean,
    /** The ink of moving water where no site gives one. */
    val accent2: Color,
    val glassStrong: Color
)

val DayPalette = GrabbitPalette(
    bg = Color(0xFFFFFFFF), surface = Color(0xFFFFFFFF), elevated = Color(0xFFEEEEF4),
    border = Color(0xFFD5D5E2), text = Color(0xFF14142B), textMuted = Color(0xFF5A5A72),
    accent = Color(0xFF14142B), accentHover = Color(0xFF2B2B4D), accentSoft = Color(0xFFE4E9FF),
    onAccent = Color(0xFFFFFFFF), accentInk = Color(0xFF2547F4),
    success = Color(0xFF007A62), danger = Color(0xFFC4122F), warning = Color(0xFF8F5600),
    glass = Color(0xFFFFFFFF), edge = Color.Transparent, glow = Color.Transparent,
    dark = false,
    accent2 = Color(0xFF2547F4),
    glassStrong = Color(0xFFFFFFFF)
)

val NightPalette = GrabbitPalette(
    bg = Color(0xFF0B0B1C), surface = Color(0xFF15152B), elevated = Color(0xFF20203A),
    border = Color(0xFF3A3A5C), text = Color(0xFFF4F3FF), textMuted = Color(0xFFA9A8C6),
    accent = Color(0xFFF4F3FF), accentHover = Color(0xFFFFFFFF), accentSoft = Color(0xFF242A5C),
    onAccent = Color(0xFF0B0B1C), accentInk = Color(0xFF9DB0FF),
    success = Color(0xFF5CCBA8), danger = Color(0xFFFF8593), warning = Color(0xFFFFD05C),
    glass = Color(0xFF15152B), edge = Color.Transparent, glow = Color.Transparent,
    dark = true,
    accent2 = Color(0xFF7F97FF),
    glassStrong = Color(0xFF15152B)
)

/** The name the night look had when it was the only one. */
val DarkPalette = NightPalette

@OptIn(ExperimentalTextApi::class)
private fun familjen(weight: Int) = Font(
    R.font.familjen_grotesk,
    FontWeight(weight),
    variationSettings = FontVariation.Settings(FontVariation.weight(weight))
)

/** Familjen Grotesk, one variable file, from 400 to 700. Its licence is assets/fonts/FamiljenGrotesk-OFL.txt. */
val GrabbitSans = FontFamily(familjen(400), familjen(500), familjen(600), familjen(700))

/** Titles and big numbers: the same letters, heavy and tight. */
val GrabbitDisplay = GrabbitSans

/** Digits of one width, for numbers that change. */
const val TABULAR = "tnum"

private fun type(size: Int, line: Int, weight: Int = 500, tight: Float = 0f) = TextStyle(
    fontFamily = GrabbitSans,
    fontWeight = FontWeight(weight),
    fontSize = size.sp,
    lineHeight = line.sp,
    letterSpacing = tight.em,
    fontFeatureSettings = TABULAR
)

private val GrabbitType = Typography(
    displayLarge = type(62, 62, 700, -0.045f), displayMedium = type(44, 45, 700, -0.04f),
    displaySmall = type(37, 38, 700, -0.035f), headlineLarge = type(37, 38, 700, -0.035f),
    headlineMedium = type(30, 32, 700, -0.028f), headlineSmall = type(24, 27, 700, -0.025f),
    titleLarge = type(21, 25, 700, -0.02f), titleMedium = type(17, 21, 700, -0.012f),
    titleSmall = type(15, 18, 600, -0.01f), bodyLarge = type(17, 23), bodyMedium = type(15, 20),
    bodySmall = type(14, 18), labelLarge = type(15, 19, 600),
    labelMedium = type(14, 18, 600), labelSmall = type(13, 17, 600)
)

/** Soft corners; buttons and chips are fully round. */
private val GrabbitShapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp), small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(18.dp), large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(28.dp)
)

/** A picture: nearly square above, round below, like a vessel. */
val VesselShape = RoundedCornerShape(topStart = 4.dp, topEnd = 4.dp, bottomEnd = 20.dp, bottomStart = 20.dp)

/** The same for pictures the size of a stamp. */
val SmallVesselShape = RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp, bottomEnd = 12.dp, bottomStart = 12.dp)

/** A sheet that rises from the foot of the page. */
val SheetShape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp)

val LightPalette = DayPalette

val LocalGrabbitPalette = staticCompositionLocalOf { DayPalette }

/** Colour accessors of the look in force. */
object GrabbitColors {
    val Night: Boolean @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.dark
    val Bg: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.bg
    val Surface: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.surface
    val Hover: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.elevated
    val Elevated: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.elevated
    val Border: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.border
    val Text: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.text
    val Muted: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.textMuted
    val Accent: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.accent
    val AccentHover: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.accentHover
    val AccentSoft: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.accentSoft
    val AccentText: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.onAccent
    val AccentInk: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.accentInk
    val Accent2: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.accent2
    val Success: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.success
    val Danger: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.danger
    val Warning: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.warning
    val Glass: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glass
    /** Fill of overlays and sheets. */
    val GlassStrong: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glassStrong
    /** Over the page while a sheet is up. */
    val Scrim: Color @Composable @ReadOnlyComposable get() =
        if (LocalGrabbitPalette.current.dark) Color(0xB3000000) else Color(0x6614142B)
    val Edge: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.edge
    /** Kept for callers; River has no glow. */
    val Glow: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glow
}

/** The site's ink for words on the ground in force. */
val Ink.words: Color @Composable @ReadOnlyComposable get() = if (GrabbitColors.Night) wordNight else word

private fun schemeFor(p: GrabbitPalette) = (if (p.dark) darkColorScheme() else lightColorScheme()).copy(
    primary = p.accent, onPrimary = p.onAccent,
    primaryContainer = p.accentSoft, onPrimaryContainer = p.text,
    inversePrimary = p.accentInk,
    secondary = p.accentInk, onSecondary = p.onAccent,
    secondaryContainer = p.accentSoft, onSecondaryContainer = p.text,
    tertiary = p.textMuted, onTertiary = p.onAccent,
    tertiaryContainer = p.elevated, onTertiaryContainer = p.text,
    background = p.bg, onBackground = p.text,
    surface = p.surface, onSurface = p.text,
    surfaceVariant = p.elevated, onSurfaceVariant = p.textMuted,
    surfaceTint = Color.Transparent,
    inverseSurface = p.text, inverseOnSurface = p.bg,
    surfaceBright = p.surface, surfaceDim = p.elevated,
    surfaceContainerLowest = p.bg, surfaceContainerLow = p.surface,
    surfaceContainer = p.surface, surfaceContainerHigh = p.surface,
    surfaceContainerHighest = p.elevated,
    outline = p.text, outlineVariant = p.border,
    error = p.danger, onError = p.onAccent
)

/** Whether [mode] means the night look, where the system is in its [systemDark] one. */
internal fun isNight(mode: ThemeMode, systemDark: Boolean): Boolean = when (mode) {
    ThemeMode.AUTO -> systemDark
    ThemeMode.LIGHT -> false
    ThemeMode.DARK -> true
}

/** Draws [content] in the colours of [palette], whatever the look around it. */
@Composable
fun InPalette(palette: GrabbitPalette, content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalGrabbitPalette provides palette) {
        MaterialTheme(
            colorScheme = schemeFor(palette),
            typography = GrabbitType,
            shapes = GrabbitShapes,
            content = content
        )
    }
}

@Composable
fun GrabbitTheme(mode: ThemeMode = ThemeMode.AUTO, content: @Composable () -> Unit) {
    val palette = if (isNight(mode, isSystemInDarkTheme())) NightPalette else DayPalette
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            // Behind everything Compose draws; it shows while the window is resized or turned.
            window.setBackgroundDrawable(ColorDrawable(palette.bg.toArgb()))
            window.statusBarColor = android.graphics.Color.TRANSPARENT
            window.navigationBarColor = android.graphics.Color.TRANSPARENT
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) window.isNavigationBarContrastEnforced = false
            val controller = WindowCompat.getInsetsController(window, view)
            controller.isAppearanceLightStatusBars = !palette.dark
            controller.isAppearanceLightNavigationBars = !palette.dark
        }
    }
    InPalette(palette, content)
}
