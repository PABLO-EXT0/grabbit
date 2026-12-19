package com.grabbit.android.core

/**
 * Media requests the WebView made, per page, for the per-video Download button. URLs only; recording never
 * blocks or alters a request. Bounded: [perPage] newest URLs per page, [maxPages] pages. Thread-safe
 * (requests arrive on WebView threads).
 */
class PageMediaLog(
    private val perPage: Int = 50,
    private val maxPages: Int = 8,
    private val clock: () -> Long = { System.currentTimeMillis() }
) {
    data class Entry(val url: String, val pageUrl: String, val atMs: Long)

    private val pages = object : LinkedHashMap<String, ArrayDeque<Entry>>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, ArrayDeque<Entry>>?) = size > maxPages
    }

    private fun key(pageUrl: String) = pageUrl.substringBefore('#')

    /** Records a media-looking http(s) request (stream pieces are not media); false when ignored. */
    fun record(pageUrl: String?, url: String, atMs: Long = clock()): Boolean {
        if (pageUrl.isNullOrBlank() || !SniffFilter.isMediaUrl(url) || SniffFilter.isPiece(url)) return false
        synchronized(pages) {
            val list = pages.getOrPut(key(pageUrl)) { ArrayDeque() }
            list.removeAll { it.url == url }
            list.addFirst(Entry(url, key(pageUrl), atMs))
            while (list.size > perPage) list.removeLast()
        }
        return true
    }

    /** Newest first. */
    fun forPage(pageUrl: String?): List<Entry> = synchronized(pages) {
        pageUrl?.let { pages[key(it)]?.toList() }.orEmpty()
    }

    /**
     * Requests for [pageUrl]; when the page itself has none (the site swapped the video without a new page
     * load), recent ones from other pages of the same host. Newest first.
     */
    fun forTap(pageUrl: String?, sameHostWindowMs: Long = 120_000L): List<Entry> {
        val own = forPage(pageUrl)
        if (own.isNotEmpty()) return own
        val host = BrowserCompat.hostOf(pageUrl) ?: return emptyList()
        val now = clock()
        return synchronized(pages) {
            pages.values.flatten()
                .filter { BrowserCompat.hostOf(it.pageUrl) == host && now - it.atMs in 0L..sameHostWindowMs }
                .sortedByDescending { it.atMs }
        }
    }

    fun count(pageUrl: String?): Int = forPage(pageUrl).size

    fun clear() = synchronized(pages) { pages.clear() }
}
