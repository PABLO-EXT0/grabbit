package com.grabbit.android.core

import java.net.URI

/**
 * A pasted video link whose site wants a browser first: the Browser tab opens the page, and the
 * qualities are read from it there. The site's check runs as it does for any visit.
 */
object PastedLink {
    /** The video in the page's answer to the "single" call (JSON from kvs_page.js), or null while there is none. */
    fun video(json: String?, pageUrl: String): KvsPage.Item? =
        KvsPage.parse(json, pageUrl).firstOrNull { it.variants.isNotEmpty() }

    /** Is [current] still the pasted page? A site may add www., a language folder or a slash. */
    fun samePage(pasted: String, current: String?): Boolean {
        fun last(url: String) = runCatching { URI(url.trim()).path.orEmpty().trimEnd('/').substringAfterLast('/') }.getOrNull()
        return current != null && KvsPage.sameHost(pasted, current) && last(pasted) == last(current)
    }

    fun label(variant: KvsResolver.Variant): String = variant.height?.let { "${it}p" } ?: "Video"
}
