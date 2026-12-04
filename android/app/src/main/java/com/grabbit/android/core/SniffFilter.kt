package com.grabbit.android.core

/** Tells apart a video from the pieces and teasers a player also requests. Judged by the URL alone. */
object SniffFilter {
    // Players name stream pieces like "seg-12.mp4" or "init-stream0.mp4".
    private val PIECE = Regex("""(^|[-_.])(seg|segment|frag|fragment|chunk)[-_]?\d+[^/]*$|^init([-_.]|$)""")
    private val BYTE_RANGE = Regex("""(^|&)(range|bytestart|byteend)=\d""")
    // shortcut: goes by common names only; a size check would need a request per sniffed URL.
    private val TEASER = Regex("""(^|[-_.])(previews?|thumbs?|thumbnails?|sprites?)([-_.]|$)""")

    fun isJunk(url: String): Boolean {
        val noFragment = url.substringBefore('#')
        val path = noFragment.substringBefore('?').substringAfter("://").substringAfter('/', "").lowercase()
        val parts = path.split('/')
        val name = parts.last()
        // A whole folder only counts when its name says nothing else, e.g. "/previews/".
        if (TEASER.containsMatchIn(name) || parts.dropLast(1).any { TEASER.matchEntire(it) != null }) return true
        if (name.endsWith(".m3u8") || name.endsWith(".mpd")) return false
        return PIECE.containsMatchIn(name) || BYTE_RANGE.containsMatchIn(noFragment.substringAfter('?', ""))
    }
}
