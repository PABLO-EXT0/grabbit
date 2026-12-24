package com.grabbit.android.ui.river

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.res.ResourcesCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.grabbit.android.R
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import com.grabbit.android.ui.common.rememberMotionOn
import com.grabbit.android.ui.stage.Pictures
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.Ink
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withContext
import kotlin.math.max
import kotlin.math.min

/** The river of one page, with the clock that runs it: only while it is in front and something moves. */
internal class RiverHost {
    val river = River()
    private val bell = Channel<Unit>(Channel.CONFLATED)

    /** Something has changed or was touched: the clock runs again. */
    fun wake() {
        bell.trySend(Unit)
    }

    suspend fun run() {
        var last = 0L
        while (true) {
            if (!river.moving) {
                bell.receive()
                last = 0L
            }
            withFrameNanos { now ->
                // Screens that refresh faster than 60 times a second get every other frame.
                if (last == 0L) last = now
                else if (now - last > 12_000_000L) {
                    river.advance((now - last) / 1e9f)
                    last = now
                }
            }
        }
    }
}

@Composable
internal fun rememberRiver(): RiverHost {
    val host = remember { RiverHost() }
    val motion = rememberMotionOn()
    host.river.still = !motion
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(host, motion, owner) {
        if (motion) owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { host.run() }
    }
    return host
}

/** Each running file's parts and their speeds, read again whenever its progress moves. */
@Composable
internal fun rememberParts(jobs: List<DownloadJob>, load: suspend (Long) -> List<SegmentEntity>): Map<Long, Pair<List<Part>, LongArray>> {
    val found = remember { mutableStateMapOf<Long, Pair<List<Part>, LongArray>>() }
    for (job in jobs) key(job.id) {
        val meter = remember { PartMeter() }
        LaunchedEffect(job.downloadedBytes, job.status) {
            if (job.kind != JobKind.FILE || job.status == JobStatus.DONE) {
                found.remove(job.id)
                return@LaunchedEffect
            }
            val rows = load(job.id)
            meter.read(rows, job.totalBytes, android.os.SystemClock.elapsedRealtime())
            if (meter.parts.isEmpty()) found.remove(job.id) else found[job.id] = meter.parts to meter.speeds
        }
    }
    return found
}

/** Gives each file on the river its picture, or a printed cover where there is none. */
@Composable
internal fun RiverPictures(host: RiverHost, jobs: List<DownloadJob>, inkOf: (DownloadJob) -> Ink) {
    val context = LocalContext.current
    val pictures = remember(context) { Pictures.of(context) }
    for (job in jobs) key(job.id) {
        val stamp = pictures.arrived[remember(job.createdAt, job.url) { Pictures.key(job) }]
        val label = Words.label(job)
        val ink = inkOf(job)
        LaunchedEffect(stamp, label, ink, job.status == JobStatus.DONE) {
            val image = withContext(Dispatchers.Default) {
                val found = runCatching { pictures.find(job, small = false) }.getOrNull()
                if (found != null) wide(found) else cover(context, ink, label)
            }.asImageBitmap()
            host.river.picture(job.id, image)
            host.wake()
        }
    }
}

private const val WIDE = 640
private const val HIGH = 360

/** The middle of a picture, 16 to 9, no larger than it is ever shown. */
private fun wide(picture: Bitmap): Bitmap {
    val out = Bitmap.createBitmap(WIDE, HIGH, Bitmap.Config.ARGB_8888)
    val scale = max(WIDE / picture.width.toFloat(), HIGH / picture.height.toFloat())
    val w = picture.width * scale
    val h = picture.height * scale
    val place = RectF((WIDE - w) / 2, (HIGH - h) / 2, (WIDE + w) / 2, (HIGH + h) / 2)
    Canvas(out).drawBitmap(picture, null, place, Paint(Paint.FILTER_BITMAP_FLAG))
    return out
}

/** Flat ink with the type of file on it. */
private fun cover(context: Context, ink: Ink, label: String): Bitmap {
    val out = Bitmap.createBitmap(WIDE, HIGH, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(out)
    canvas.drawColor(ink.full.toArgb())
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = ink.on.toArgb()
        typeface = runCatching { ResourcesCompat.getFont(context, R.font.familjen_grotesk) }.getOrNull()
        isFakeBoldText = true
        textAlign = Paint.Align.CENTER
        letterSpacing = -0.03f
        textSize = 100f
    }
    paint.textSize = min(190f, 100f * WIDE * 0.72f / paint.measureText(label).coerceAtLeast(1f))
    canvas.drawText(label, WIDE / 2f, HIGH / 2f - (paint.ascent() + paint.descent()) / 2, paint)
    return out
}
