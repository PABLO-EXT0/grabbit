package com.grabbit.android.engine

import com.grabbit.android.core.Categories
import com.grabbit.android.core.KvsPage
import com.grabbit.android.data.model.JobKind
import kotlinx.coroutines.delay
import org.json.JSONObject

/**
 * The list of videos as the loaded page itself reads it (the yellow "Download all videos" button's crawl). A site
 * with a browser check answers that page, and nothing the app could fetch on its own.
 */
object PageListing {
    private const val WAIT_SECONDS = 120

    /** Null when the page offers no list, so the usual ways are tried. */
    suspend fun fetch(page: BrowserHandle, url: String, limit: Int, existingUrls: Set<String>): PlaylistResult? {
        if (page.topUrl()?.substringBefore('#') != url.substringBefore('#')) return null
        repeat(WAIT_SECONDS) {
            val answer = page.call("list") as? String ?: return null
            val state = JSONObject(answer)
            if (!state.optBoolean("busy")) {
                return result(KvsPage.parse(answer, url), state.optString("title"), limit, existingUrls)
            }
            delay(1000)
        }
        return null
    }

    internal fun result(items: List<KvsPage.Item>, title: String, limit: Int, existingUrls: Set<String>): PlaylistResult? {
        val videos = items.filter { it.permalink }.take(limit)
        if (videos.isEmpty()) return null
        return PlaylistResult(
            title = Categories.safeFileName(title.ifBlank { "Videos" }, "Videos"),
            entries = videos.mapIndexed { i, v ->
                val name = Categories.safeFileName(v.title.ifBlank { "video ${i + 1}" }, "video")
                PlaylistEntry(i + 1, v.referer, name, null, "mp4", JobKind.WEBVIEW, v.referer in existingUrls)
            },
            single = false,
            guessed = false
        )
    }
}
