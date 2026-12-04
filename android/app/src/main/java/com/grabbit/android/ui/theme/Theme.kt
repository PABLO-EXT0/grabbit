package com.grabbit.android.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object GrabbitColors {
    val Bg = Color(0xFF16171A)
    val Surface = Color(0xFF1E2024)
    val Hover = Color(0xFF26292E)
    val Border = Color(0xFF2E3138)
    val Text = Color(0xFFECECEE)
    val Muted = Color(0xFF9A9EA8)
    val Accent = Color(0xFF5B8DEF)
    val AccentText = Color(0xFF0B1020)
    val Success = Color(0xFF3FB96B)
    val Danger = Color(0xFFEF5A5A)
    val Warning = Color(0xFFE0A030)
}

private val GrabbitDarkScheme = darkColorScheme(
    primary = GrabbitColors.Accent,
    onPrimary = GrabbitColors.AccentText,
    background = GrabbitColors.Bg,
    onBackground = GrabbitColors.Text,
    surface = GrabbitColors.Surface,
    onSurface = GrabbitColors.Text,
    surfaceVariant = GrabbitColors.Hover,
    onSurfaceVariant = GrabbitColors.Muted,
    outline = GrabbitColors.Border,
    error = GrabbitColors.Danger,
    onError = Color.White
)

@Composable
fun GrabbitTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = GrabbitDarkScheme,
        content = content
    )
}
