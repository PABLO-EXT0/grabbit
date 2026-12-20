package com.grabbit.android.ui.theme

import android.app.Activity
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import com.grabbit.android.data.prefs.ThemeMode

/** Palette values for Direction A — Smoked Obsidian Gold (dark mode only). */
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
    bg = Color(0xFF0F1013), surface = Color(0xFF18191D), elevated = Color(0xFF22242A),
    border = Color(0xFF2C2F36), text = Color(0xFFF5F2EB), textMuted = Color(0xFFB6B2AA),
    accent = Color(0xFFFFC847), accentHover = Color(0xFFFFD56B), accentSoft = Color(0xFF3A2F14),
    onAccent = Color(0xFF17130A), accentInk = Color(0xFFFFC847),
    success = Color(0xFF69D39A), danger = Color(0xFFFF8585), warning = Color(0xFFFFD166),
    glass = Color(0xC21F2024), edge = Color(0x29FFFFFF), glow = Color(0x33FFC847),
    dark = true,
    accent2 = Color(0xFF67D5E8),
    glassStrong = Color(0xF018191D)
)

/** Alias retained for backward compatibility; GrabBit is dark mode only. */
val LightPalette = DarkPalette

val LocalGrabbitPalette = staticCompositionLocalOf { DarkPalette }

/** Theme-aware color accessors locked to Smoked Obsidian Gold (dark mode only). */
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
    /** Soft gold light behind the window. */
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
    // Dark mode only (Smoked Obsidian Gold) regardless of requested ThemeMode.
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
        MaterialTheme(colorScheme = schemeFor(palette), content = content)
    }
}
