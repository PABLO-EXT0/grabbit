package com.grabbit.android.ui.stage

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Shader
import android.graphics.SweepGradient
import android.util.LruCache
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.grabbit.android.R
import java.security.MessageDigest

/** The stand-in for a download without a picture: a frame of film leader in the site's two tones. */
object Leader {
    // The same pairs of dark and light as the desktop app, picked the same way.
    private val TONES = listOf(
        0xFF3A0A24 to 0xFFFF4A8D, 0xFF0D2436 to 0xFF4FB7FF, 0xFF2B1436 to 0xFFB98BFF,
        0xFF36200A to 0xFFFFAB40, 0xFF0C2B22 to 0xFF4BD8A0, 0xFF371212 to 0xFFFF7A5C,
    )
    private val made = object : LruCache<String, Bitmap>(12 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }

    /** "www.a.com", "A.com" and "a.com" are one site, so a video keeps its colours from browser to library. */
    fun tone(site: String): Int {
        val name = site.lowercase().removePrefix("www.").ifEmpty { "direct" }
        return (MessageDigest.getInstance("SHA-1").digest(name.toByteArray())[0].toInt() and 0xFF) % TONES.size
    }

    /** [centre] is the height of the countdown circle, as a share of the frame. */
    fun of(context: Context, site: String, label: String, width: Int, height: Int, centre: Float = 0.46f): Bitmap {
        val key = "$site|$label|$width|$height|$centre"
        made.get(key)?.let { return it }
        val dark = TONES[tone(site)].first.toInt()
        val light = TONES[tone(site)].second.toInt()
        fun mix(share: Float) = ColorUtils.blendARGB(dark, light, share)

        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val x = width / 2f
        val y = height * centre
        val r = minOf(width, height) * 0.29f
        val unit = r / 206f
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)

        paint.shader = RadialGradient(
            x, y, maxOf(width, height) * 0.62f,
            intArrayOf(mix(0.42f), mix(0.12f), ColorUtils.blendARGB(dark, 0xFF000000.toInt(), 0.4f)),
            floatArrayOf(0f, 0.55f, 1f), Shader.TileMode.CLAMP,
        )
        canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), paint)

        // The hand of the countdown, part of the way round.
        val edge = mix(0.6f)
        paint.shader = SweepGradient(
            x, y,
            intArrayOf(edge and 0xFFFFFF, edge and 0xFFFFFF, ColorUtils.setAlphaComponent(edge, 40), ColorUtils.setAlphaComponent(edge, 150)),
            floatArrayOf(0f, 0.34f, 0.3401f, 1f),
        )
        canvas.save()
        canvas.rotate(-90f, x, y)
        canvas.drawCircle(x, y, (width + height).toFloat(), paint)
        canvas.restore()

        paint.shader = null
        paint.style = Paint.Style.STROKE
        paint.color = 0x50FFFFFF
        paint.strokeWidth = 3 * unit
        canvas.drawLine(0f, y, width.toFloat(), y, paint)
        canvas.drawLine(x, 0f, x, height.toFloat(), paint)
        paint.color = 0xBEFFFFFF.toInt()
        for ((radius, weight) in listOf(250f to 9f, 212f to 4f)) {
            paint.strokeWidth = weight * unit
            canvas.drawCircle(x, y, radius * unit, paint)
        }
        paint.style = Paint.Style.FILL
        paint.color = ColorUtils.setAlphaComponent(mix(0.2f), 225)
        canvas.drawCircle(x, y, r, paint)

        paint.color = 0xFFFFFFFF.toInt()
        paint.textAlign = Paint.Align.CENTER
        paint.typeface = runCatching { ResourcesCompat.getFont(context, R.font.grabbit_display_bold) }.getOrNull()
        paint.textSize = unit * when (label.length) { 0, 1 -> 230f; 2 -> 170f; 3 -> 120f; 4 -> 92f; else -> 74f }
        canvas.drawText(label, x, y - (paint.ascent() + paint.descent()) / 2, paint)

        paint.shader = LinearGradient(0f, height * 0.7f, 0f, height.toFloat(), 0x000B090E, 0x960B090E.toInt(), Shader.TileMode.CLAMP)
        canvas.drawRect(0f, height * 0.7f, width.toFloat(), height.toFloat(), paint)
        made.put(key, bitmap)
        return bitmap
    }
}

/** The film leader on its own, for videos that are not downloads yet. */
@Composable
fun FilmLeader(site: String, label: String, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    BoxWithConstraints(modifier) {
        // Drawn at no more than 720 across, so a list of them shares a few small bitmaps.
        val width = constraints.maxWidth.coerceIn(1, 720)
        val height = if (constraints.hasBoundedHeight) {
            (constraints.maxHeight.toLong() * width / constraints.maxWidth.coerceAtLeast(1)).toInt()
        } else width * 9 / 16
        val picture = remember(site, label, width, height) {
            Leader.of(context, site, label, width, height.coerceAtLeast(1), 0.5f)
        }
        PictureImage(picture, Modifier.matchParentSize())
    }
}
