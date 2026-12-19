package com.grabbit.android.core

/** Tells apart a video from the pieces and teasers a player also requests. Judged by the URL alone. */
object SniffFilter {
    // Players name stream pieces like "seg-12.mp4" or "init-stream0.mp4".
    private val PIECE = Regex("""(^|[-_.])(seg|segment|frag|fragment|chunk)[-_]?\d+[^/]*$|^init([-_.]|$)""")
    private val BYTE_RANGE = Regex("""(^|&)(range|bytestart|byteend)=\d""")
    // shortcut: goes by common names only; a size check would need a request per sniffed URL.
    private val TEASER = Regex("""(^|[-_.])(previews?|trailers?|thumbs?|thumbnails?|sprites?)([-_.]|$)""")

    fun isJunk(url: String): Boolean = isTeaser(url) || isPiece(url)

    private fun pathOf(url: String): String =
        url.substringBefore('#').substringBefore('?').substringAfter("://").substringAfter('/', "").lowercase()

    /** A preview, trailer, thumbnail or sprite, judged by name. Never the full video. */
    fun isTeaser(url: String): Boolean {
        val parts = pathOf(url).split('/').filter { it.isNotEmpty() }.ifEmpty { listOf("") }
        // A whole folder only counts when its name says nothing else, e.g. "/previews/".
        return TEASER.containsMatchIn(parts.last()) || parts.dropLast(1).any { TEASER.matchEntire(it) != null }
    }

    /** A stream piece (seg-12.mp4, init.mp4) or a byte-range request; a manifest is never a piece. */
    fun isPiece(url: String): Boolean {
        val noFragment = url.substringBefore('#')
        val name = pathOf(url).split('/').lastOrNull { it.isNotEmpty() }.orEmpty()
        if (name.endsWith(".m3u8") || name.endsWith(".mpd")) return false
        return PIECE.containsMatchIn(name) || BYTE_RANGE.containsMatchIn(noFragment.substringAfter('?', ""))
    }

    /** Extension of the last non-empty path segment ("…/12_720p.mp4/" gives "mp4"), lower case, or "". */
    fun extOf(url: String): String {
        val seg = pathOf(url).split('/').lastOrNull { it.isNotEmpty() } ?: return ""
        return if ('.' in seg) seg.substringAfterLast('.') else ""
    }

    /** An http(s) request that looks like media: a known extension on the last path segment, or KVS /get_file/. */
    fun isMediaUrl(url: String): Boolean {
        if (!NavigationPolicy.isWebUrl(url)) return false
        return extOf(url) in VideoBridge.MEDIA_EXTENSIONS || "/get_file/" in pathOf(url).let { "/$it" }
    }
}
