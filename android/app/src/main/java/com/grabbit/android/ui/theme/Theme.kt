package com.grabbit.android.ui.theme

import android.app.Activity
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import com.grabbit.android.data.prefs.ThemeMode

/** Palette values from design/tokens.json (direction C, black/gold Pro Dashboard). */
data class GrabbitPalette(
    val bg: Color,
    val surface: Color,
    val elevated: Color,
    val border: Color,
    val text: Color,
    val textMuted: Color,
    val accent: Color,
    val accentHover: Color,
    val accentSoft: Color,
    val onAccent: Color,
    val accentInk: Color,
    val success: Color,
    val danger: Color,
    val warning: Color,
    val glass: Color,
    val edge: Color,
    val glow: Color,
    val dark: Boolean
)

val DarkPalette = GrabbitPalette(
    bg = Color(0xFF111214), surface = Color(0xFF1B1D21), elevated = Color(0xFF25282E),
    border = Color(0xFF2F333A), text = Color(0xFFF0F2F5), textMuted = Color(0xFF9AA3AE),
    accent = Color(0xFFFFC847), accentHover = Color(0xFFFFD36B), accentSoft = Color(0xFF3A2F14),
    onAccent = Color(0xFF111214), accentInk = Color(0xFFFFC847),
    success = Color(0xFF86B885), danger = Color(0xFFE87A6E), warning = Color(0xFF8FA8C4),
    glass = Color(0xB81B1D21), edge = Color(0x1AFFFFFF), glow = Color(0x2EFFC847),
    dark = true
)

val LightPalette = GrabbitPalette(
    bg = Color(0xFFFAF8F3), surface = Color(0xFFFFFFFF), elevated = Color(0xFFF0EDE4),
    border = Color(0xFFD6D1C4), text = Color(0xFF1A1B1E), textMuted = Color(0xFF586069),
    accent = Color(0xFFFFC847), accentHover = Color(0xFFFFD36B), accentSoft = Color(0xFFFFF0C6),
    onAccent = Color(0xFF1A1405), accentInk = Color(0xFF8A5F00),
    success = Color(0xFF2F6B3A), danger = Color(0xFFB03A2E), warning = Color(0xFF2F5578),
    glass = Color(0xC8FFFFFF), edge = Color(0x1A1A1B1E), glow = Color(0x38FFC847),
    dark = false
)

val LocalGrabbitPalette = staticCompositionLocalOf { DarkPalette }

/** Theme-aware color accessors; read inside composables, they follow the active scheme. */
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
    val Success: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.success
    val Danger: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.danger
    val Warning: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.warning
    /** Translucent fill of glass panels (cards, header). */
    val Glass: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glass
    /** Light rim of a glass panel. */
    val Edge: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.edge
    /** Soft gold light behind the window. */
    val Glow: Color @Composable @ReadOnlyComposable get() = LocalGrabbitPalette.current.glow
}

private fun schemeFor(p: GrabbitPalette) = if (p.dark) {
    darkColorScheme(
        primary = p.accent, onPrimary = p.onAccent,
        primaryContainer = p.accentSoft, onPrimaryContainer = p.accentInk,
        secondary = p.accent, onSecondary = p.onAccent,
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
} else {
    lightColorScheme(
        primary = p.accentInk, onPrimary = p.surface,
        primaryContainer = p.accentSoft, onPrimaryContainer = p.accentInk,
        secondary = p.accentInk, onSecondary = p.surface,
        secondaryContainer = p.accentSoft, onSecondaryContainer = p.accentInk,
        tertiary = p.textMuted, onTertiary = p.surface,
        tertiaryContainer = p.elevated, onTertiaryContainer = p.text,
        background = p.bg, onBackground = p.text,
        surface = p.surface, onSurface = p.text,
        surfaceVariant = p.elevated, onSurfaceVariant = p.textMuted,
        surfaceContainerLowest = p.bg, surfaceContainerLow = p.surface,
        surfaceContainer = p.surface, surfaceContainerHigh = p.elevated,
        surfaceContainerHighest = p.elevated,
        outline = p.border, outlineVariant = p.border,
        error = p.danger, onError = p.surface
    )
}

@Composable
fun GrabbitTheme(mode: ThemeMode = ThemeMode.AUTO, content: @Composable () -> Unit) {
    val dark = when (mode) {
        ThemeMode.AUTO -> isSystemInDarkTheme()
        ThemeMode.DARK -> true
        ThemeMode.LIGHT -> false
    }
    val palette = if (dark) DarkPalette else LightPalette
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            // Dark icons on the light bars, light icons on the dark ones.
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            val controller = WindowCompat.getInsetsController(window, view)
            controller.isAppearanceLightStatusBars = !dark
            controller.isAppearanceLightNavigationBars = !dark
        }
    }
    CompositionLocalProvider(LocalGrabbitPalette provides palette) {
        MaterialTheme(colorScheme = schemeFor(palette), content = content)
    }
}
