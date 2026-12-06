package com.grabbit.android.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object GrabbitColors {
    val Bg = Color(0xFF0E0D0B)
    val Surface = Color(0xFF131210)
    val Hover = Color(0xFF1C1B18)
    val Border = Color(0x1AF1EBDF)
    val Text = Color(0xFFF1EBDF)
    val Muted = Color(0xFFAAA398)
    val Accent = Color(0xFFCDA866)
    val AccentText = Color(0xFF1C1506)
    val Success = Color(0xFF86B885)
    val Danger = Color(0xFFE0675B)
    val Warning = Color(0xFF8FA8C4)
}

private val GrabbitDarkScheme = darkColorScheme(
    primary = GrabbitColors.Accent,
    onPrimary = GrabbitColors.AccentText,
    primaryContainer = GrabbitColors.Hover,
    onPrimaryContainer = GrabbitColors.Accent,
    secondary = GrabbitColors.Accent,
    onSecondary = GrabbitColors.AccentText,
    secondaryContainer = GrabbitColors.Hover,
    onSecondaryContainer = GrabbitColors.Accent,
    tertiary = GrabbitColors.Muted,
    onTertiary = GrabbitColors.AccentText,
    tertiaryContainer = GrabbitColors.Hover,
    onTertiaryContainer = GrabbitColors.Text,
    surfaceContainerLowest = GrabbitColors.Bg,
    surfaceContainerLow = GrabbitColors.Surface,
    surfaceContainer = GrabbitColors.Surface,
    surfaceContainerHigh = GrabbitColors.Hover,
    surfaceContainerHighest = GrabbitColors.Hover,
    outlineVariant = GrabbitColors.Border,
    background = GrabbitColors.Bg,
    onBackground = GrabbitColors.Text,
    surface = GrabbitColors.Surface,
    onSurface = GrabbitColors.Text,
    surfaceVariant = GrabbitColors.Hover,
    onSurfaceVariant = GrabbitColors.Muted,
    outline = GrabbitColors.Border,
    error = GrabbitColors.Danger,
    onError = GrabbitColors.AccentText
)

@Composable
fun GrabbitTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = GrabbitDarkScheme,
        content = content
    )
}
