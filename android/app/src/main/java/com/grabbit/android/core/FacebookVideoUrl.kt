package com.grabbit.android.core

import java.net.URI

/**
 * Picks a Facebook URL that names one video. yt-dlp rejects page-level URLs such as
 * `/watch/<page>/` or `/watch/live/` ("Unsupported URL"), so those never count as candidates.
 */
private val FB_HOST = Regex("^((www|m|web|mbasic)\\.)?facebook\\.com$")
private val FB_ID = Regex("^\\d{5,25}$")
private val FB_CODE = Regex("^[A-Za-z0-9_-]{3,64}$")
private const val MAX_CANDIDATE_LENGTH = 2048

private fun watchUrl(id: String) = "https://www.facebook.com/watch/?v=$id"

private fun queryValue(query: String?, key: String): String? =
    query.orEmpty().split('&').firstNotNullOfOrNull { part ->
        val i = part.indexOf('=')
        if (i > 0 && part.substring(0, i) == key) part.substring(i + 1) else null
    }

/** The canonical video URL for one candidate, or null when it is page-level, not Facebook, or garbage. */
fun facebookVideoUrlOf(candidate: String): String? {
    val text = candidate.trim()
    if (text.isEmpty() || text.length > MAX_CANDIDATE_LENGTH) return null
    val uri = runCatching { URI(text) }.getOrNull() ?: return null
    if (uri.scheme?.lowercase() !in listOf("http", "https")) return null
    val host = uri.host.orEmpty().lowercase()
    val segs = uri.rawPath.orEmpty().split('/').filter { it.isNotEmpty() }
    if (host == "fb.watch") {
        return segs.singleOrNull()?.takeIf { FB_CODE.matches(it) }?.let { "https://fb.watch/$it/" }
    }
    if (!FB_HOST.matches(host) || segs.isEmpty()) return null
    val first = segs[0].lowercase()
    val v = queryValue(uri.rawQuery, "v")?.takeIf { FB_ID.matches(it) }
    return when {
        (first == "watch" || first == "video.php" || first == "photo.php") && v != null -> watchUrl(v)
        first == "watch" -> null
        first == "reel" || first == "reels" ->
            segs.getOrNull(1)?.takeIf { FB_ID.matches(it) }?.let { watchUrl(it) }
        first == "share" && segs.size >= 3 && segs[1].lowercase() in listOf("v", "r") &&
            FB_CODE.matches(segs[2]) -> "https://www.facebook.com/share/${segs[1].lowercase()}/${segs[2]}/"
        else -> {
            val at = segs.indexOfFirst { it.lowercase() == "videos" }
            if (at < 0) return null
            // /<page>/videos/<id> and /<page>/videos/<vanity>/<id>
            segs.drop(at + 1).lastOrNull()?.takeIf { FB_ID.matches(it) }?.let { watchUrl(it) }
        }
    }
}

/** The first candidate that carries a video id, canonicalized (e.g. `https://www.facebook.com/watch/?v=ID`). */
fun facebookVideoUrl(candidates: List<String>): String? =
    candidates.firstNotNullOfOrNull { facebookVideoUrlOf(it) }
