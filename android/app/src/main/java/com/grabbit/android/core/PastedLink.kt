package com.grabbit.android.core

import org.json.JSONTokener
import java.net.URI

/**
 * A pasted video link whose site wants a browser first: the Browser tab opens the page, and the
 * qualities are read from it there. The site's check runs as it does for any visit.
 */
object PastedLink {
    /** Reads the loaded page's video, or null while there is none (needs assets/kvs_page.js). */
    const val SCRIPT = "(function(){try{var a=window.__grabbitKvsPage;" +
        "var p=a&&a.singlePayload(window,document);return p?JSON.stringify(p):null;}catch(e){return null;}})()"

    /** The video in what [SCRIPT] returned: evaluateJavascript hands the string back JSON-encoded. */
    fun video(result: String?, pageUrl: String): KvsPage.Item? {
        val json = runCatching { JSONTokener(result.orEmpty()).nextValue() as? String }.getOrNull() ?: return null
        return KvsPage.parse(json, pageUrl).firstOrNull { it.variants.isNotEmpty() }
    }

    /** Is [current] still the pasted page? A site may add www., a language folder or a slash. */
    fun samePage(pasted: String, current: String?): Boolean {
        fun last(url: String) = runCatching { URI(url.trim()).path.orEmpty().trimEnd('/').substringAfterLast('/') }.getOrNull()
        return current != null && KvsPage.sameHost(pasted, current) && last(pasted) == last(current)
    }

    fun label(variant: KvsResolver.Variant): String = variant.height?.let { "${it}p" } ?: "Video"
}
