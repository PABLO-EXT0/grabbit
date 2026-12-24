package com.grabbit.android.engine

import android.content.Context
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Cookies
import com.grabbit.android.core.Quality
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runInterruptible
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicInteger

/** A quality a video really has, and how large the file will be. */
data class SizedQuality(val quality: Int, val bytes: Long, val rough: Boolean)

/** What a link leads to, as its site tells it. */
data class LinkLook(
    val title: String?,
    val seconds: Long?,
    /** Best first; empty when the site does not say how large the files are. */
    val qualities: List<SizedQuality> = emptyList(),
    /** The size of a plain file. */
    val bytes: Long? = null,
) {
    companion object {
        private class Format(val json: JSONObject) {
            val height = json.optInt("height", 0)
            val video = json.optString("vcodec", "none").let { it != "none" && it != "null" } && height > 0
            val audio = json.optString("acodec", "none").let { it != "none" && it != "null" }
            val h264 = json.optString("vcodec").startsWith("avc") || json.optString("vcodec").startsWith("h264")
            val aac = json.optString("acodec").startsWith("mp4a")
            val rate = json.optDouble("tbr", 0.0).let { if (it.isNaN()) 0.0 else it }
            val exact = json.optLong("filesize", 0L)
            val bytes = if (exact > 0) exact else json.optLong("filesize_approx", 0L)
        }

        /** Reads what "yt-dlp --dump-json" prints. The choice follows the one the download itself makes. */
        fun of(text: String): LinkLook? {
            val json = runCatching { JSONObject(text) }.getOrNull() ?: return null
            val list = json.optJSONArray("formats")
            val formats = if (list == null) emptyList() else (0 until list.length()).mapNotNull { list.optJSONObject(it) }.map(::Format)
            val sounds = formats.filter { it.audio && !it.video }
            val sound = sounds.maxWithOrNull(compareBy<Format>({ it.aac }, { it.rate }))
            // For a video: H.264 before the rest, as Grabbit asks for, then the tallest, then the richest.
            val pictures = formats.filter { it.video }.sortedWith(
                compareByDescending<Format> { it.h264 }.thenByDescending { it.height }.thenByDescending { it.rate }
            )
            val sized = mutableListOf<SizedQuality>()
            val seen = HashSet<Format>()
            for ((quality, _) in Quality.options) {
                if (quality == Quality.AUDIO) {
                    val best = sounds.maxByOrNull { it.rate } ?: continue
                    if (best.bytes > 0) sized += SizedQuality(quality, best.bytes, best.exact <= 0)
                    continue
                }
                val fits = pictures.filter { quality == Quality.BEST || it.height <= quality }
                val picture = fits.firstOrNull { !it.audio && sound != null } ?: fits.firstOrNull { it.audio } ?: continue
                if (!seen.add(picture)) continue
                val extra = if (picture.audio) null else sound
                if (picture.bytes <= 0 || (extra != null && extra.bytes <= 0)) continue
                sized += SizedQuality(
                    quality, picture.bytes + (extra?.bytes ?: 0), picture.exact <= 0 || (extra != null && extra.exact <= 0),
                )
            }
            return LinkLook(
                json.optString("title").takeIf { it.isNotBlank() },
                json.optDouble("duration", 0.0).takeIf { it > 0 }?.toLong(),
                sized,
            )
        }
    }
}

/** Asks what is behind a link before it is added. It only ever helps: any failure is null. */
object LinkLooker {
    private const val PATIENCE_MS = 30_000L
    private val count = AtomicInteger()

    suspend fun look(context: Context, client: OkHttpClient, url: String): LinkLook? = withTimeoutOrNull(PATIENCE_MS) {
        runCatching { file(client, url) ?: page(context, url) }.getOrElse { if (it is kotlinx.coroutines.CancellationException) throw it else null }
    }

    /** A plain file says its size itself. */
    private suspend fun file(client: OkHttpClient, url: String): LinkLook? = withContext(Dispatchers.IO) {
        runCatching {
            client.newCall(Request.Builder().url(url).head().build()).execute().use { answer ->
                val type = answer.header("Content-Type").orEmpty().lowercase()
                val size = answer.header("Content-Length")?.toLongOrNull() ?: 0L
                if (!answer.isSuccessful || size <= 0 || "html" in type || "mpegurl" in type || "dash" in type) null
                else LinkLook(null, null, bytes = size)
            }
        }.getOrNull()
    }

    private suspend fun page(context: Context, url: String): LinkLook? {
        val id = "grabbit_look_${count.incrementAndGet()}"
        val cookies = BrowserSession.cookieFile(url, Cookies.forUrl(url, useWebView = false))?.let { text ->
            File(context.noBackupFilesDir, "cookies_$id.txt").apply { writeText(text) }
        }
        try {
            val request = YoutubeDLRequest(url).apply {
                addOption("--no-playlist")
                addOption("--dump-json")
                addOption("--playlist-items", "1")
                cookies?.let { addOption("--cookies", it.absolutePath) }
            }
            YtDlpEngine.addJsRuntime(request, context.applicationInfo.nativeLibraryDir)
            val out = runInterruptible(Dispatchers.IO) { YoutubeDL.getInstance().execute(request, id) }.out
            return out.lineSequence().firstOrNull { it.startsWith("{") }?.let(LinkLook::of)
        } finally {
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
            cookies?.delete()
        }
    }
}
