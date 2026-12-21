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

    /** An http(s) request that looks like media: a known extension on the last path segment, or KVS /get_file/ or /get_video/. */
    fun isMediaUrl(url: String): Boolean {
        if (!NavigationPolicy.isWebUrl(url)) return false
        val path = "/" + pathOf(url)
        return extOf(url) in VideoBridge.MEDIA_EXTENSIONS || "/get_file/" in path || "/get_video/" in path
    }

    private val AD_HOST = Regex(
        """(^|\.)(vesexihutunujo\.com|magsrv\.com|pemsrv\.com|tsyndicate\.com|happyleafmotion\.com|medfoodsafety\.com|doubleclick\.net|exoclick\.com|juicyads\.com|trafficjunky\.net|popads\.net|adsterra\.com|video\.saawsedge\.com)$""",
        RegexOption.IGNORE_CASE
    )
    private val SECOND_LEVEL = setOf("co", "com", "org", "net", "gov", "edu", "ac")

    private fun hostOf(url: String?): String =
        url?.substringAfter("://", "")?.substringBefore('/')?.substringBefore('?')?.substringBefore('#')
            ?.substringAfterLast('@')?.substringBefore(':')?.lowercase().orEmpty()

    fun isAdHost(url: String?): Boolean = AD_HOST.containsMatchIn(hostOf(url))

    /** Roughly the registrable domain: the last two host labels (three under co.uk and the like). */
    fun siteOf(url: String?): String {
        val labels = hostOf(url).split('.').filter { it.isNotEmpty() }
        val three = labels.size > 2 && labels.last().length == 2 && labels[labels.size - 2] in SECOND_LEVEL
        return labels.takeLast(if (three) 3 else 2).joinToString(".")
    }

    private fun isPlayerDelivery(url: String): Boolean = "/get_video/" in "/" + pathOf(url) || "/get_file/" in "/" + pathOf(url)

    /**
     * The page's own video: ad-network media is dropped; with a [pageUrl], a same-site /get_video/, /get_file/ or
     * .mp4 file wins over anything from another site, but only when at least one of those is a /get_video/ or
     * /get_file/ (player delivery). Otherwise nothing else is dropped.
     */
    fun mainCandidates(urls: List<String>, pageUrl: String?): List<String> {
        val clean = urls.filterNot { isAdHost(it) }
        if (pageUrl.isNullOrBlank()) return clean
        val site = siteOf(pageUrl)
        val same = clean.filter { siteOf(it) == site && (isPlayerDelivery(it) || extOf(it) == "mp4") }
        return if (same.any { isPlayerDelivery(it) }) same else clean
    }
}
