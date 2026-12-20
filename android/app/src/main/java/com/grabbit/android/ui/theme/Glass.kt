package com.grabbit.android.ui.theme

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Radial gold obsidian light behind a screen. Paint it under transparent containers. */
@Composable
@ReadOnlyComposable
fun glowBackground(): Brush = Brush.radialGradient(
    colorStops = arrayOf(
        0.0f to GrabbitColors.Glow,
        0.45f to Color(0x0DFFC847),
        1.0f to Color.Transparent
    ),
    radius = 1200f
)

/** Glass panel: translucent fill with a crisp specular 1dp rim. Use on cards and headers. */
fun Modifier.glassPanel(shape: Shape, fill: Color, rim: Color): Modifier =
    this.clip(shape)
        .background(fill)
        .border(
            width = 1.dp,
            brush = Brush.verticalGradient(
                colors = listOf(
                    rim,
                    rim.copy(alpha = rim.alpha * 0.35f),
                    Color.Transparent
                )
            ),
            shape = shape
        )

/**
 * Smoked Obsidian Gold progress bar (`#FFC847` -> `#67D5E8`) with a moving sheen.
 * The fill eases to the new value, and the sheen runs only while [active] is true.
 */
@Composable
fun GlowProgress(
    progress: Float,
    fill: Color,
    track: Color,
    modifier: Modifier = Modifier,
    active: Boolean = true,
    barHeight: Dp = 6.dp
) {
    val accent2 = GrabbitColors.Accent2
    val target = progress.coerceIn(0f, 1f)
    val eased by animateFloatAsState(targetValue = target, animationSpec = tween(500), label = "progress")
    val sheen = if (active) {
        val transition = rememberInfiniteTransition(label = "sheen")
        val phase by transition.animateFloat(
            initialValue = -1f,
            targetValue = 2f,
            animationSpec = infiniteRepeatable(tween(2400, easing = LinearEasing), RepeatMode.Restart),
            label = "sheen-phase"
        )
        phase
    } else {
        -1f
    }
    Canvas(modifier = modifier.height(barHeight).clip(RoundedCornerShape(barHeight / 2))) {
        drawRect(color = track, size = size)
        val w = size.width * eased
        if (w > 0f) {
            drawRect(
                brush = Brush.horizontalGradient(
                    colors = listOf(fill, accent2),
                    startX = 0f,
                    endX = size.width.coerceAtLeast(1f)
                ),
                size = Size(w, size.height)
            )
            if (active && sheen in -1f..2f) {
                val x = sheen * size.width
                drawRect(
                    brush = Brush.horizontalGradient(
                        colors = listOf(Color.Transparent, Color.White.copy(alpha = 0.45f), Color.Transparent),
                        startX = x - size.width * 0.2f,
                        endX = x + size.width * 0.2f
                    ),
                    topLeft = Offset.Zero,
                    size = Size(w, size.height)
                )
            }
        }
    }
}
