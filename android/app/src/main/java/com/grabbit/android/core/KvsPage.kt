package com.grabbit.android.core

import org.json.JSONObject

/**
 * Downloads of KVS videos whose links the page itself already decoded (assets/kvs_page.js). Everything the
 * page sends is untrusted: only http(s) links, at most [MAX_ITEMS] videos, referers on the page's own site.
 */
object KvsPage {
    const val MAX_ITEMS = 200
    const val MAX_JSON = 2_000_000
    private const val MAX_VARIANTS = 12
    private const val MAX_TITLE = 200

    data class Item(val title: String, val referer: String, val variants: List<KvsResolver.Variant>)

    /** One video to download: [url] with [referer], named [title]. */
    data class Chosen(val url: String, val referer: String, val title: String, val height: Int? = null)

    /** [json] is `{items:[{title, referer, variants:[{url, height}]}]}`; bad entries are dropped, never fatal. */
    fun parse(json: String?, pageUrl: String?): List<Item> {
        if (json.isNullOrBlank() || json.length > MAX_JSON) return emptyList()
        val pageHost = BrowserCompat.hostOf(pageUrl) ?: return emptyList()
        return try {
            val arr = JSONObject(json).optJSONArray("items") ?: return emptyList()
            (0 until minOf(arr.length(), MAX_ITEMS)).mapNotNull { i ->
                val o = arr.optJSONObject(i) ?: return@mapNotNull null
                val referer = o.optString("referer", pageUrl.orEmpty()).takeIf { NavigationPolicy.isWebUrl(it) } ?: pageUrl!!
                if (BrowserCompat.hostOf(referer) != pageHost) return@mapNotNull null
                val vs = o.optJSONArray("variants") ?: return@mapNotNull null
                val variants = (0 until minOf(vs.length(), MAX_VARIANTS)).mapNotNull { j ->
                    val v = vs.optJSONObject(j) ?: return@mapNotNull null
                    val url = VideoBridge.cleanSrc(v.optString("url", "")) ?: return@mapNotNull null
                    if (!NavigationPolicy.isWebUrl(url)) return@mapNotNull null
                    KvsResolver.Variant(v.optInt("height", 0).takeIf { it in 1..10_000 }, url)
                }
                if (variants.isEmpty()) return@mapNotNull null
                val title = o.optString("title", "").filterNot { it.isISOControl() }.trim().take(MAX_TITLE)
                Item(title, referer, variants)
            }
        } catch (e: Exception) {
            emptyList()
        }
    }

    /** Best variant of each video not above [maxHeight]; titles get "01 - " style numbers when [numbered]. */
    fun choose(items: List<Item>, maxHeight: Int?, numbered: Boolean = items.size > 1): List<Chosen> {
        val digits = maxOf(2, items.size.toString().length)
        return items.mapIndexedNotNull { i, item ->
            val pick = KvsResolver.pick(item.variants.sortedByDescending { it.height ?: 0 }, maxHeight) ?: return@mapIndexedNotNull null
            val base = Categories.safeFileName(item.title.ifBlank { "Video ${i + 1}" }, "Video ${i + 1}")
            val named = if (numbered) String.format(java.util.Locale.US, "%0${digits}d - %s", i + 1, base) else base
            Chosen(pick.url, item.referer, Categories.withExtension(named, "mp4"), pick.height)
        }
    }

    /** Same registrable site (last two host labels), so the page's cookies never go to an unrelated CDN. */
    fun sharesSite(a: String?, b: String?): Boolean {
        val x = BrowserCompat.hostOf(a)?.split('.')?.takeLast(2) ?: return false
        val y = BrowserCompat.hostOf(b)?.split('.')?.takeLast(2) ?: return false
        return x == y
    }

    /** Referer = the video page; the browser's UA; its cookies only when the file is on the page's own site. */
    fun headers(chosen: Chosen, userAgent: String?, cookie: String?): Map<String, String> = buildMap {
        put("Referer", chosen.referer)
        if (!userAgent.isNullOrBlank()) put("User-Agent", userAgent)
        if (!cookie.isNullOrBlank() && sharesSite(chosen.url, chosen.referer)) put("Cookie", cookie)
    }
}
