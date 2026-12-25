package com.grabbit.android.core

import org.json.JSONObject

/** What counts as "a video on this page", and what the page already offers itself. */
object PageVideos {
    private val PREVIEW = Regex("""(^|[-_.])(previews?|trailers?|sprites?)([-_.]|$)""", RegexOption.IGNORE_CASE)

    private fun fileName(url: String): String =
        url.substringBefore('?').substringBefore('#').trimEnd('/').substringAfterLast('/')

    /**
     * The media of the page at [pageUrl] out of everything seen: no other page's, no preview clips, and one
     * row for a player link however often it was signed anew.
     */
    fun <T> onPage(found: List<T>, pageUrl: String, urlOf: (T) -> String, pageOf: (T) -> String): List<T> {
        val page = pageUrl.substringBefore('#')
        return found
            .filter { pageOf(it).substringBefore('#') == page && !PREVIEW.containsMatchIn(fileName(urlOf(it))) }
            .distinctBy {
                val url = urlOf(it)
                if ("/get_video/" in url || "/get_file/" in url) fileName(url) else url
            }
    }

    /** The buttons a page state from kvs_page.js says are showing ("" = none), or null when it says nothing. */
    fun buttons(json: String): String? {
        val state = runCatching { JSONObject(json) }.getOrNull() ?: return null
        if (!state.has("pills")) return null
        val pills = state.optString("pills")
        return listOf("video", "listing").filter { pills.startsWith(it) || " $it" in pills }.joinToString(" ")
    }
}
