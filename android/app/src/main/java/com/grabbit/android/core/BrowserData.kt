package com.grabbit.android.core

import org.json.JSONArray
import org.json.JSONObject

data class Page(val url: String, val title: String)

object BrowserData {
    private const val MAX_HISTORY = 200

    fun visited(history: List<Page>, page: Page): List<Page> =
        if (!page.url.startsWith("http")) history
        else {
            // A revisit is reported before its title is known.
            val title = page.title.ifBlank { history.firstOrNull { it.url == page.url }?.title.orEmpty() }
            (listOf(page.copy(title = title)) + history.filterNot { it.url == page.url }).take(MAX_HISTORY)
        }

    fun toggle(bookmarks: List<Page>, page: Page): List<Page> =
        if (bookmarks.any { it.url == page.url }) bookmarks.filterNot { it.url == page.url }
        else listOf(page) + bookmarks

    fun encode(pages: List<Page>): String =
        JSONArray(pages.map { JSONObject().put("url", it.url).put("title", it.title) }).toString()

    fun decode(text: String?): List<Page> = runCatching {
        val array = JSONArray(text ?: "[]")
        (0 until array.length()).map { array.getJSONObject(it) }
            .map { Page(it.getString("url"), it.optString("title")) }
    }.getOrDefault(emptyList())
}
