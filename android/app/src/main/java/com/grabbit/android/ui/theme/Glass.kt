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
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** The plain dark ground behind a screen. */
@Composable
@ReadOnlyComposable
fun glowBackground(): Brush = SolidColor(GrabbitColors.Bg)

/** A flat panel. [rim] is kept for callers and not drawn when transparent. */
fun Modifier.glassPanel(shape: Shape, fill: Color, rim: Color): Modifier =
    clip(shape).background(fill).then(if (rim.alpha > 0f) Modifier.border(1.dp, rim, shape) else Modifier)

/**
 * Flat, square progress bar with a moving sheen.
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
    Canvas(modifier = modifier.height(barHeight).clip(RectangleShape)) {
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
