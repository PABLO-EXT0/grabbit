@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package com.grabbit.android.engine

import android.content.Context
import android.media.MediaMetadataRetriever
import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.transformer.Composition
import androidx.media3.transformer.DefaultEncoderFactory
import androidx.media3.transformer.ExportException
import androidx.media3.transformer.ExportResult
import androidx.media3.transformer.Transformer
import androidx.media3.transformer.VideoEncoderSettings
import com.grabbit.android.data.prefs.CompressMode
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import kotlin.coroutines.resume

/** Re-encodes a finished video to H.265 (H.264 if the device has no HEVC encoder) with Media3 Transformer. */
object VideoCompressor {
    private const val TAG = "VideoCompressor"
    private val VIDEO_EXT = setOf("mp4", "mkv", "webm", "mov")

    /** Whether [compress] would look at this file at all. */
    fun isVideo(path: String): Boolean = path.substringAfterLast('.', "").lowercase() in VIDEO_EXT

    /** Target bitrate in bits/s from pixels, capped at the source bitrate. */
    internal fun targetBitrate(width: Int, height: Int, fps: Float, bpp: Double, sourceBitrate: Long?): Int {
        val raw = (bpp * width * height * fps).toLong().coerceAtLeast(100_000L)
        val capped = if (sourceBitrate != null && sourceBitrate > 0) minOf(raw, sourceBitrate) else raw
        return capped.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
    }

    /**
     * Returns the path of the final file: the compressed one if it replaced the original, else [path].
     * [onFailure] gets a short reason when compression failed and the original was kept; a result that is
     * not smaller is not a failure. Never throws except on cancellation.
     */
    suspend fun compress(
        context: Context,
        path: String,
        mode: CompressMode,
        onFailure: (String) -> Unit = {},
    ): String {
        val src = File(path)
        if (mode == CompressMode.OFF || !src.isFile || !isVideo(src.name)) return path
        val tmp = File(src.parentFile, ".${src.nameWithoutExtension}.grabbit-compress.mp4")
        try {
            val bitrate = withContext(Dispatchers.IO) { probeBitrate(src, mode) } ?: return path
            tmp.delete() // a leftover from an interrupted run of the same file
            val limitMs = maxOf(10 * 60_000L, 3 * probeDurationMs(src))
            val ok = withContext(Dispatchers.Main) {
                withTimeoutOrNull(limitMs) { transcode(context, src, tmp, bitrate) } ?: false
            }
            if (!ok || !tmp.isFile || tmp.length() <= 0L) {
                tmp.delete()
                onFailure("the encoder did not finish")
                return path
            }
            if (tmp.length() >= src.length()) { // not smaller: kept as is, not a failure
                tmp.delete()
                return path
            }
            val dest = File(src.parentFile, src.nameWithoutExtension + ".mp4")
            if (dest != src && dest.exists()) {
                tmp.delete()
                onFailure("${dest.name} already exists")
                return path
            }
            // renameTo replaces an existing dest atomically, so the original is never left missing.
            if (!tmp.renameTo(dest)) {
                tmp.delete()
                onFailure("could not replace the file")
                return path
            }
            if (dest != src) src.delete()
            return dest.absolutePath
        } catch (e: CancellationException) {
            tmp.delete()
            throw e
        } catch (e: Throwable) {
            Log.w(TAG, "compression failed for $path", e)
            tmp.delete()
            onFailure(e.message?.takeIf { it.isNotBlank() } ?: e.javaClass.simpleName)
            return path
        }
    }

    private fun probeDurationMs(src: File): Long {
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(src.absolutePath)
            r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
        } catch (e: Exception) {
            0L
        } finally {
            runCatching { r.release() }
        }
    }

    private fun probeBitrate(src: File, mode: CompressMode): Int? {
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(src.absolutePath)
            fun num(k: Int) = r.extractMetadata(k)?.toLongOrNull()
            val w = num(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toInt() ?: return null
            val h = num(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toInt() ?: return null
            val fps = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_CAPTURE_FRAMERATE)?.toFloatOrNull()
                ?.takeIf { it > 0f } ?: 30f
            targetBitrate(w, h, fps, mode.bitsPerPixel, num(MediaMetadataRetriever.METADATA_KEY_BITRATE))
        } catch (e: Exception) {
            Log.w(TAG, "probe failed", e); null
        } finally {
            runCatching { r.release() }
        }
    }

    /** Must run on the main looper thread. */
    private suspend fun transcode(context: Context, src: File, out: File, bitrate: Int): Boolean =
        suspendCancellableCoroutine { cont ->
            val transformer = Transformer.Builder(context)
                .setVideoMimeType(MimeTypes.VIDEO_H265)
                .setEncoderFactory(
                    DefaultEncoderFactory.Builder(context)
                        .setRequestedVideoEncoderSettings(VideoEncoderSettings.Builder().setBitrate(bitrate).build())
                        .setEnableFallback(true)
                        .build()
                )
                .addListener(object : Transformer.Listener {
                    override fun onCompleted(composition: Composition, exportResult: ExportResult) {
                        if (cont.isActive) cont.resume(true)
                    }

                    override fun onError(composition: Composition, exportResult: ExportResult, exportException: ExportException) {
                        Log.w(TAG, "transform error", exportException)
                        if (cont.isActive) cont.resume(false)
                    }
                })
                .build()
            cont.invokeOnCancellation { Handler(Looper.getMainLooper()).post { runCatching { transformer.cancel() } } }
            transformer.start(MediaItem.fromUri(android.net.Uri.fromFile(src)), out.absolutePath)
        }
}
