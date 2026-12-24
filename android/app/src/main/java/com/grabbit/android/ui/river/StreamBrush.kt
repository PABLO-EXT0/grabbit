package com.grabbit.android.ui.river

import android.graphics.Bitmap
import android.graphics.BlendMode
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.os.Build

/**
 * Prints streams over each other like inks: the first on bare paper, every other one multiplied (by night: lit) into
 * what is there. Android 8 and 9 cannot draw coloured triangles on the screen, so there the water is painted at half
 * size into a picture first.
 */
internal class StreamBrush(private val direct: Boolean = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
    /** How many of the page's pixels one painted pixel is. */
    val pixel = if (direct) 1f else 2f
    private val ink = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private val blend = Paint()
    private val smooth = Paint(Paint.FILTER_BITMAP_FLAG)
    private var first = true
    private var night: Boolean? = null
    private var from = 0f
    private var small: Bitmap? = null
    private val onSmall = Canvas()

    fun begin(width: Float, from: Float, to: Float, night: Boolean) {
        first = true
        this.from = from
        if (this.night != night) {
            this.night = night
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) blend.blendMode = if (night) BlendMode.SCREEN else BlendMode.MULTIPLY
            else blend.xfermode = PorterDuffXfermode(if (night) PorterDuff.Mode.SCREEN else PorterDuff.Mode.DARKEN)
        }
        if (direct) return
        val w = (width / pixel).toInt().coerceAtLeast(1)
        val h = ((to - from) / pixel).toInt().coerceAtLeast(1)
        val bitmap = small?.takeIf { it.width == w && it.height == h }
            ?: Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { small = it; onSmall.setBitmap(it) }
        bitmap.eraseColor(0)
        onSmall.save()
        onSmall.scale(1 / pixel, 1 / pixel)
        onSmall.translate(0f, -from)
    }

    fun print(screen: Canvas, mesh: StreamMesh, stream: Stream) {
        val canvas = if (direct) screen else onSmall
        val layer = !first || stream.alpha < 0.995f
        first = false
        if (layer) {
            blend.alpha = (stream.alpha.coerceIn(0f, 1f) * 255).toInt()
            canvas.saveLayer(stream.left, stream.top, stream.right, stream.bottom, blend)
        }
        canvas.drawVertices(
            Canvas.VertexMode.TRIANGLES, StreamMesh.VERTICES * 2, mesh.at, 0, null, 0, mesh.colors, 0,
            mesh.indices, 0, StreamMesh.INDICES, ink,
        )
        if (layer) canvas.restore()
    }

    fun end(screen: Canvas) {
        if (direct) return
        onSmall.restore()
        val bitmap = small ?: return
        screen.save()
        screen.translate(0f, from)
        screen.scale(pixel, pixel)
        screen.drawBitmap(bitmap, 0f, 0f, smooth)
        screen.restore()
    }
}
