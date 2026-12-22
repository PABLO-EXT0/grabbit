package com.grabbit.android.ui.stage

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.provider.Settings
import androidx.compose.foundation.Image
import androidx.compose.ui.layout.ContentScale
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import androidx.compose.foundation.Canvas as ComposeCanvas

/**
 * One picture at one size, cut into tiles that are blocky and dim until their bytes have arrived.
 * Composed into a cached bitmap, so a step costs only the tiles that changed.
 */
class Mosaic(
    private val cols: Int,
    private val rows: Int,
    private val dim: Float,
    private val fit: Boolean = false,
    private val centreY: Float = 0.5f,
) {
    var image: Bitmap? = null
        private set

    /** Tiles that arrived just now, and how much of their flash is left. */
    val hot = HashMap<Int, Float>()

    private var sharp: Bitmap? = null
    private var source: Bitmap? = null
    private var on = BooleanArray(0)

    fun update(picture: Bitmap, filled: List<Run>, width: Int, height: Int, flash: Boolean) {
        if (width < 1 || height < 1) return
        val next = Tiles.lit(filled, cols * rows)
        val same = source === picture && image?.width == width && image?.height == height
        val lost = same && on.indices.any { on[it] && !next[it] }
        val rebuild = !same || lost
        if (rebuild) {
            compose(picture, width, height)
            hot.clear()
        }
        val canvas = Canvas(image!!)
        for (i in next.indices) {
            if (!next[i] || (!rebuild && on[i])) continue
            val c = Tiles.cell(i, cols, rows, width, height)
            val rect = Rect(c.left, c.top, c.left + c.width, c.top + c.height)
            canvas.drawBitmap(sharp!!, rect, rect, null)
            if (!rebuild && flash) hot[i] = 1f
        }
        on = next
    }

    /** Let the flashes fade. */
    fun cool(step: Float) {
        val cells = hot.entries.iterator()
        while (cells.hasNext()) {
            val e = cells.next()
            if (e.value <= step) cells.remove() else e.setValue(e.value - step)
        }
    }

    fun cell(index: Int): Cell = Tiles.cell(index, cols, rows, image?.width ?: 0, image?.height ?: 0)

    private fun compose(picture: Bitmap, width: Int, height: Int) {
        source = picture
        // Bitmaps of the right size are painted over, not made again.
        fun sized(old: Bitmap?) = old?.takeIf { it.width == width && it.height == height }
            ?: Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        // A hardware bitmap (some thumbnails) cannot be drawn onto a software canvas.
        val readable = if (picture.config == Bitmap.Config.HARDWARE) picture.copy(Bitmap.Config.ARGB_8888, false) else picture
        val whole = Rect(0, 0, width, height)
        sharp = sized(sharp).also {
            val canvas = Canvas(it)
            if (fit) {
                // A blurred copy of the picture fills the space around it. A tiny copy, stretched back up with
                // smoothing, reads as a blur on every Android version (Modifier.blur needs Android 12).
                val tiny = Bitmap.createScaledBitmap(
                    readable,
                    (width / BLUR_SHRINK).coerceAtLeast(1),
                    (height / BLUR_SHRINK).coerceAtLeast(1),
                    true,
                )
                canvas.drawBitmap(tiny, null, whole, Paint(Paint.FILTER_BITMAP_FLAG))
                tiny.recycle()
                canvas.drawColor(BLUR_DIM)
                // The whole picture, centred on the blurred backdrop: nothing cut off, the blur where the shape differs.
                val c = Tiles.contain(readable.width, readable.height, width, height, centreY)
                canvas.drawBitmap(readable, null, Rect(c.left, c.top, c.left + c.width, c.top + c.height), Paint(Paint.FILTER_BITMAP_FLAG))
            } else {
                val from = Tiles.cover(readable.width, readable.height, width, height)
                canvas.drawBitmap(
                    readable, Rect(from.left, from.top, from.left + from.width, from.top + from.height), whole,
                    Paint(Paint.FILTER_BITMAP_FLAG),
                )
            }
        }
        // The blocky version: a few pixels across, blown up without smoothing.
        val lowWidth = (cols * 3 / 2).coerceAtMost(width)
        val low = Bitmap.createScaledBitmap(sharp!!, lowWidth, (lowWidth * height / width).coerceAtLeast(1), true)
        image = sized(image).also {
            val canvas = Canvas(it)
            canvas.drawBitmap(low, null, whole, null)
            canvas.drawColor(((dim * 255).toInt() shl 24) or 0x0B090E)
        }
    }
}

/** [picture] as a mosaic filling this space, drawn at no more than [maxWidth] pixels across. */
@Composable
fun MosaicImage(
    picture: Bitmap,
    filled: List<Run>,
    modifier: Modifier = Modifier,
    grid: Pair<Int, Int>? = null,
    dim: Float = 0.5f,
    flash: Boolean = false,
    grey: Boolean = false,
    maxWidth: Int = 720,
    fit: Boolean = false,
    centreY: Float = 0.5f,
) {
    // A whole picture needs no tiles and no copies of its own.
    if (filled == Tiles.WHOLE && !fit) {
        PictureImage(picture, modifier, grey)
        return
    }
    val context = LocalContext.current
    var size by remember { mutableStateOf(IntSize.Zero) }
    val cells = grid ?: Tiles.grid(size.width.coerceAtLeast(1), size.height.coerceAtLeast(1))
    val mosaic = remember(cells, dim, fit, centreY) { Mosaic(cells.first, cells.second, dim, fit, centreY) }
    var frame by remember { mutableIntStateOf(0) }
    val moving = remember {
        Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f
    }

    LaunchedEffect(mosaic, picture, filled, size) {
        if (size.width < 1 || size.height < 1) return@LaunchedEffect
        val width = minOf(size.width, maxWidth)
        mosaic.update(picture, filled, width, (size.height.toLong() * width / size.width).toInt(), flash && moving)
        frame++
        while (mosaic.hot.isNotEmpty()) {
            withFrameNanos { }
            mosaic.cool(0.05f)
            frame++
        }
    }

    ComposeCanvas(modifier.clipToBounds().onSizeChanged { size = it }) {
        frame // redraw when the bitmap changed in place
        val image = mosaic.image ?: return@ComposeCanvas
        drawImage(
            image.asImageBitmap(),
            dstOffset = IntOffset.Zero,
            dstSize = IntSize(this.size.width.toInt(), this.size.height.toInt()),
            colorFilter = if (grey) greyFilter else null,
        )
        if (mosaic.hot.isEmpty()) return@ComposeCanvas
        val sx = this.size.width / image.width
        val sy = this.size.height / image.height
        for ((index, left) in mosaic.hot) {
            val c = mosaic.cell(index)
            drawRect(
                Color(1f, 0.88f, 0.93f, 0.8f * left),
                Offset(c.left * sx, c.top * sy),
                Size(c.width * sx, c.height * sy),
            )
        }
    }
}

private val greyFilter = ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0f) })

/** How far the backdrop picture is shrunk before it is stretched back up: the bigger, the softer. */
private const val BLUR_SHRINK = 24

/** The dark laid over the blurred backdrop, so the sharp picture stands out. Same dark as the screens' background. */
private const val BLUR_DIM = (0xB3 shl 24) or 0x0B090E

/** [picture] filling this space, cropped rather than stretched. */
@Composable
fun PictureImage(picture: Bitmap, modifier: Modifier = Modifier, grey: Boolean = false) {
    Image(
        remember(picture) { picture.asImageBitmap() },
        contentDescription = null,
        contentScale = ContentScale.Crop,
        colorFilter = if (grey) greyFilter else null,
        modifier = modifier,
    )
}

/** The job's picture: its own when there is one, the film leader until then. */
@Composable
fun rememberPicture(job: DownloadJob, small: Boolean, leaderSize: IntSize, leaderCentre: Float = 0.46f): Bitmap {
    val context = LocalContext.current
    val pictures = remember(context) { Pictures.of(context) }
    val key = remember(job.id, job.createdAt, job.url) { Pictures.key(job) }
    val stamp = pictures.arrived[key]
    val found by produceState(pictures.cached(job, small), key, small, stamp, job.filePath, job.status) {
        value = pictures.find(job, small)
    }
    val site = JobList.siteOf(job)
    val label = Words.label(job)
    return found ?: remember(site, label, leaderSize, leaderCentre) {
        Leader.of(context, site, label, leaderSize.width, leaderSize.height, leaderCentre)
    }
}

/** A small picture of a job, filled as far as it has arrived. */
@Composable
fun JobPicture(job: DownloadJob, filled: List<Run>, modifier: Modifier = Modifier, grey: Boolean = false) {
    androidx.compose.runtime.key(job.id) {
        val picture = rememberPicture(job, small = true, leaderSize = IntSize(320, 180))
        MosaicImage(picture, filled, modifier, grid = 16 to 9, dim = 0.45f, grey = grey, maxWidth = 320)
    }
}
