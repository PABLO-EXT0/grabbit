package com.grabbit.android.ui.screens

import com.grabbit.android.core.BrowserCompat
import com.grabbit.android.core.KvsPage
import kotlin.math.abs

/**
 * What a page must show before window.GrabbitBridge queues anything. Any script or frame can call the bridge,
 * so the proof comes from Android's touch events, which a page cannot make.
 */
internal const val BRIDGE_TAP_WINDOW_MS = 3_000L

/** A file link's answer can take a redirect or a slow server to arrive. */
internal const val FILE_TAP_WINDOW_MS = 10_000L

/** "Download all videos" reads the listing pages before it calls; the user's OK is still required after. */
internal const val BRIDGE_BATCH_WINDOW_MS = 600_000L

private const val MAX_PRESS_MS = 1_500L

/** The last real tap on the page (not a scroll, pinch or cancelled gesture). Main thread only. */
internal class TapGate(private val slop: Float) {
    private var downAt: Long? = null
    private var x = 0f
    private var y = 0f
    private var tappedAt: Long? = null
    private var spent = false

    // Kept across reset(): following a link starts a page load before the file answers.
    private var fileTapAt: Long? = null

    fun down(atX: Float, atY: Float, now: Long) {
        downAt = now
        x = atX
        y = atY
    }

    fun move(atX: Float, atY: Float) {
        if (abs(atX - x) > slop || abs(atY - y) > slop) downAt = null
    }

    /** A second finger or a cancelled gesture. */
    fun cancel() {
        downAt = null
    }

    fun up(atX: Float, atY: Float, now: Long) {
        move(atX, atY)
        val start = downAt ?: return
        downAt = null
        if (now - start > MAX_PRESS_MS) return
        tappedAt = now
        fileTapAt = now
        spent = false
    }

    /** A new page: taps made on the previous one do not count. */
    fun reset() {
        downAt = null
        tappedAt = null
    }

    /** One tap pays for one download. */
    fun consume(now: Long): Boolean {
        if (spent || !tappedWithin(now, BRIDGE_TAP_WINDOW_MS)) return false
        spent = true
        return true
    }

    /** One recent tap pays for one file link, also across the page load the link started. */
    fun consumeForFile(now: Long): Boolean {
        val at = fileTapAt ?: return false
        fileTapAt = null
        return now - at <= FILE_TAP_WINDOW_MS
    }

    fun tappedWithin(now: Long, windowMs: Long): Boolean = tappedAt?.let { now - it <= windowMs } == true
}

/**
 * Whether the user must confirm before [target] is downloaded for the page at [pageUrl]. The page's own site
 * needs none, nor does a public media file in [requested] (the page's player already fetched it from its CDN).
 * An address on the local network is only ever the page's own when the host is exactly the same.
 */
internal fun needsConfirm(target: String, pageUrl: String?, requested: Collection<String> = emptyList()): Boolean {
    val to = plainHost(target) ?: return true
    val from = plainHost(pageUrl) ?: return true
    if (to == from) return false
    if (isLocalHost(to)) return true
    if (target in requested) return false
    if (isNumericHost(to) || isNumericHost(from)) return true
    return KvsPage.registrable(to) != KvsPage.registrable(from)
}

/**
 * Whether to ask before queueing a file a page sent the browser to: when no tap led there, for an app
 * package, and for another address on the local network. Download links on other sites are ordinary.
 */
internal fun fileNeedsConfirm(url: String, name: String, pageUrl: String?, tapped: Boolean): Boolean =
    !tapped || name.endsWith(".apk", true) || needsConfirm(url, pageUrl, listOf(url))

private fun plainHost(url: String?): String? =
    BrowserCompat.hostOf(url)?.lowercase()?.trim('.')?.removePrefix("www.")?.takeIf { it.isNotEmpty() }

/** An IP address in any spelling: no real domain ends in a number. */
private fun isNumericHost(host: String): Boolean =
    ':' in host || host.substringAfterLast('.').let { it.toLongOrNull() != null || it.startsWith("0x") }

private fun isLocalHost(host: String): Boolean {
    if (':' in host || '.' !in host) return true
    if (listOf(".local", ".localhost", ".lan", ".internal", ".home.arpa", ".home").any { host.endsWith(it) }) return true
    if (!isNumericHost(host)) return false
    val p = host.split('.').map { it.toIntOrNull() ?: return true }
    if (p.size != 4) return true
    return p[0] == 0 || p[0] == 10 || p[0] == 127 || p[0] >= 224 ||
        (p[0] == 100 && p[1] in 64..127) || (p[0] == 169 && p[1] == 254) ||
        (p[0] == 172 && p[1] in 16..31) || (p[0] == 192 && p[1] == 168)
}
