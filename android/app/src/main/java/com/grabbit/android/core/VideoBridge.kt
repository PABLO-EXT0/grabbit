package com.grabbit.android.core

import android.webkit.JavascriptInterface

/** Exposed to web content as window.GrabbitBridge, so it stays tiny and validates its input. */
class GrabbitBridge(private val onDownloadVideo: (String?) -> Unit) {
    private var lastCall = -MIN_INTERVAL_MS
    private companion object { const val MIN_INTERVAL_MS = 1000L }

    /** Called by the page's overlay button on a JavaBridge thread; [src] is the video's currentSrc or "". */
    @JavascriptInterface
    fun downloadVideo(src: String?) {
        // Any frame can call this, so cap the rate: at most one request per second.
        val now = android.os.SystemClock.elapsedRealtime()
        synchronized(this) {
            if (now - lastCall < MIN_INTERVAL_MS) return
            lastCall = now
        }
        onDownloadVideo(VideoBridge.cleanSrc(src))
    }
}

/** Decides what the per-video Download button should enqueue. */
object VideoBridge {
    const val INTERFACE_NAME = "GrabbitBridge"
    private const val MAX_SRC_LENGTH = 4096

    val MEDIA_EXTENSIONS = setOf(
        "mp4", "m4v", "webm", "mkv", "mov", "m3u8", "mpd", "mp3", "m4a", "aac", "ogg", "opus"
    )

    /** Page-supplied text is untrusted: null, blank, oversized or whitespace-laden input becomes null. */
    fun cleanSrc(src: String?): String? {
        val s = src?.trim() ?: return null
        if (s.isEmpty() || s.length > MAX_SRC_LENGTH || s.any { it.isWhitespace() || it.isISOControl() }) return null
        return s
    }

    /** The URL when [src] is a plain http(s) link to a media file; null for blob:, MSE, empty or anything else. */
    fun directMediaUrl(src: String?): String? {
        val s = cleanSrc(src) ?: return null
        if (!NavigationPolicy.isWebUrl(s)) return null
        val ext = s.substringBefore('#').substringBefore('?').substringAfterLast('/')
            .substringAfterLast('.', "").lowercase()
        return s.takeIf { ext in MEDIA_EXTENSIONS }
    }
}
