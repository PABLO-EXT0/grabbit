package com.grabbit.android.ui.common

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.GrabbitDisplay
import com.grabbit.android.ui.theme.Ink
import com.grabbit.android.ui.theme.VesselShape
import kotlin.math.sin

private val grey = ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0f) })

/**
 * A download as a vessel: its picture, or a printed cover in the site's ink, filled from below as far as
 * [level]. Above the water it is only a pale print.
 */
@Composable
fun RiverPicture(
    picture: ImageBitmap?,
    ink: Ink,
    label: String,
    modifier: Modifier = Modifier,
    level: Float = 1f,
    paused: Boolean = false,
    shape: Shape = VesselShape,
) {
    val paper = GrabbitColors.Bg
    Box(modifier.clip(shape)) {
        if (picture != null) {
            Image(
                picture,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                colorFilter = if (paused) grey else null,
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            InkCover(ink, label, Modifier.fillMaxSize())
        }
        if (level < 1f) {
            Canvas(Modifier.fillMaxSize()) {
                val line = size.height * (1f - level.coerceIn(0f, 1f))
                val dry = Path().apply {
                    moveTo(0f, 0f)
                    lineTo(0f, line)
                    var x = 0f
                    while (x < size.width) {
                        x += size.width / 24f
                        lineTo(x, line + size.height * 0.025f * sin(x / size.width * 11f) * if (level > 0f) 1f else 0f)
                    }
                    lineTo(size.width, 0f)
                    close()
                }
                drawPath(dry, ink.light, alpha = 0.55f)
                drawPath(dry, paper, alpha = 0.62f)
            }
        }
    }
}

/** The printed cover of a file without a picture: flat ink, two waves and the type of file. */
@Composable
fun InkCover(ink: Ink, label: String, modifier: Modifier = Modifier) {
    val measurer = rememberTextMeasurer(cacheSize = 2)
    val words = remember(label) { label.take(5) }
    Canvas(modifier) {
        val w = size.width
        val h = size.height
        fun wave(y: Float, high: Float, waves: Float, shift: Float, below: Boolean) = Path().apply {
            val edge = if (below) h else 0f
            moveTo(0f, edge)
            for (i in 0..24) lineTo(w * i / 24f, h * (y + high * sin(i / 24f * waves + shift)))
            lineTo(w, edge)
            close()
        }
        drawRect(ink.full)
        drawPath(wave(0.65f, 0.096f, 7f, words.length.toFloat(), below = true), ink.deep)
        drawPath(wave(0.23f, 0.11f, 5.3f, 2f + words.length, below = false), ink.light, alpha = 0.5f)
        // As tall as it can be, but never wider than the cover.
        val share = when (words.length) { 0, 1, 2 -> 0.7f; 3 -> 0.62f; 4 -> 0.48f; else -> 0.38f }
        val tall = minOf(h * share, w * share * 0.62f)
        val text = measurer.measure(
            words,
            TextStyle(
                fontFamily = GrabbitDisplay, fontWeight = FontWeight.Bold, letterSpacing = (-0.045).em,
                fontSize = (tall / density / fontScale).sp,
                // Letters this large need less contrast; only marigold is too light for white ones.
                color = if (ink.full.luminance() > 0.4f) ink.on else Color.White,
            ),
            maxLines = 1, softWrap = false,
        )
        drawText(text, topLeft = Offset((w - text.size.width) / 2f, (h - text.size.height) / 2f + h * 0.02f))
    }
}
