package com.grabbit.android.ui.theme

import android.app.Activity
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import com.grabbit.android.R
import com.grabbit.android.data.prefs.ThemeMode

/** Palette values of the Big screen look (dark mode only). */
data class GrabbitPalette(
    val bg: Color,
    val surface: Color,
    val elevated: Color,
    val border: Color,
    val text: Color,
    val textMuted: Color,
    val accent: Color,
    val accentHover: Color = Color(0xFFFFD56B),
    val accentSoft: Color,
    val onAccent: Color,
    val accentInk: Color,
    val success: Color,
    val danger: Color,
    val warning: Color,
    val glass: Color,
    val edge: Color,
    val glow: Color,
    val dark: Boolean,
    val accent2: Color = Color(0xFF67D5E8),
    val glassStrong: Color = Color(0xF018191D)
)

val DarkPalette = GrabbitPalette(
    bg = Color(0xFF0B090E), surface = Color(0xFF1A171F), elevated = Color(0xFF2A2631),
    border = Color(0xFF4A4454), text = Color(0xFFFFFFFF), textMuted = Color(0xFFB9B3C2),
    accent = Color(0xFFFF4A8D), accentHover = Color(0xFFFF6CA3), accentSoft = Color(0xFF4A1830),
    onAccent = Color(0xFF23000F), accentInk = Color(0xFFFF7FB0),
    success = Color(0xFF7BE0AE), danger = Color(0xFFFF8A70), warning = Color(0xFFFFD58A),
    glass = Color(0xFF1A171F), edge = Color.Transparent, glow = Color.Transparent,
    dark = true,
    accent2 = Color(0xFFFF4A8D),
    glassStrong = Color(0xFF1A171F)
)

/** Text: weights 400 and 700. */
val GrabbitSans = FontFamily(
    Font(R.font.grabbit_sans_regular, FontWeight.Normal),
    Font(R.font.grabbit_sans_bold, FontWeight.Bold)
)

/** Titles and big numbers: one wide, heavy weight. Always ask for [FontWeight.Bold]. */
val GrabbitDisplay = FontFamily(Font(R.font.grabbit_display_bold, FontWeight.Bold))

private fun type(size: Int, line: Int, bold: Boolean = false, display: Boolean = false) = TextStyle(
    fontFamily = if (display) GrabbitDisplay else GrabbitSans,
    fontWeight = if (bold || display) FontWeight.Bold else FontWeight.Normal,
    fontSize = size.sp,
    lineHeight = line.sp,
    letterSpacing = if (display) (-0.02).em else 0.em
)

private val GrabbitType = Typography(
    displayLarge = type(62, 62, display = true), displayMedium = type(44, 45, display = true),
    displaySmall = type(37, 38, display = true), headlineLarge = type(37, 38, display = true),
    headlineMedium = type(30, 32, display = true), headlineSmall = type(25, 28, display = true),
    titleLarge = type(21, 25, display = true), titleMedium = type(17, 22, bold = true),
    titleSmall = type(15, 20, bold = true), bodyLarge = type(17, 24), bodyMedium = type(15, 21),
    bodySmall = type(14, 19), labelLarge = type(15, 20, bold = true),
    labelMedium = type(14, 18, bold = true), labelSmall = type(13, 17, bold = true)
)

/** Square and quiet: pictures have no rounding, controls hardly any. */
private val GrabbitShapes = Shapes(
    extraSmall = RoundedCornerShape(3.dp), small = RoundedCornerShape(4.dp),
    medium = RoundedCornerShape(4.dp), large = RoundedCornerShape(6.dp),
    extraLarge = RoundedCornerShape(6.dp)
)

/** Alias retained for backward compatibility; Grabbit is dark mode only. */
val LightPalette = DarkPalette

val LocalGrabbitPalette = staticCompositionLocalOf { DarkPalette }

/** Colour accessors of the Big screen look (dark mode only). */
object GrabbitColors {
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
    /** Translucent fill of glass panels (cards, header). */
    val Glass: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glass
    /** Stronger translucent fill for elevated overlays and sheets. */
    val GlassStrong: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glassStrong
    /** Light rim of a glass panel. */
    val Edge: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.edge
    /** Kept for callers; the Big screen look has no glow. */
    val Glow: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glow
}

private fun schemeFor(p: GrabbitPalette) = darkColorScheme(
    primary = p.accent, onPrimary = p.onAccent,
    primaryContainer = p.accentSoft, onPrimaryContainer = p.accentInk,
    secondary = p.accent2, onSecondary = p.onAccent,
    secondaryContainer = p.accentSoft, onSecondaryContainer = p.accentInk,
    tertiary = p.textMuted, onTertiary = p.onAccent,
    tertiaryContainer = p.elevated, onTertiaryContainer = p.text,
    background = p.bg, onBackground = p.text,
    surface = p.surface, onSurface = p.text,
    surfaceVariant = p.elevated, onSurfaceVariant = p.textMuted,
    surfaceContainerLowest = p.bg, surfaceContainerLow = p.surface,
    surfaceContainer = p.surface, surfaceContainerHigh = p.elevated,
    surfaceContainerHighest = p.elevated,
    outline = p.border, outlineVariant = p.border,
    error = p.danger, onError = p.onAccent
)

@Composable
fun GrabbitTheme(mode: ThemeMode = ThemeMode.AUTO, content: @Composable () -> Unit) {
    // Dark mode only, regardless of requested ThemeMode.
    val palette = DarkPalette
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            val controller = WindowCompat.getInsetsController(window, view)
            controller.isAppearanceLightStatusBars = false
            controller.isAppearanceLightNavigationBars = false
        }
    }
    CompositionLocalProvider(LocalGrabbitPalette provides palette) {
        MaterialTheme(
            colorScheme = schemeFor(palette),
            typography = GrabbitType,
            shapes = GrabbitShapes,
            content = content
        )
    }
}
