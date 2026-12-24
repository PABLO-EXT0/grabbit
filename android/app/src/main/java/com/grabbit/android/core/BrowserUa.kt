package com.grabbit.android.core

/**
 * The User-Agent the Browser tab sends. Downloads that carry the browser's cookies must send the same one:
 * a site's browser check ties its cookie to it.
 */
object BrowserUa {
    /** As last seen on the browser's own requests, or null before the first. */
    @Volatile var seen: String? = null

    /** [seen], else the browser engine's default; null where there is no engine (unit tests). */
    fun current(): String? = seen ?: runCatching { org.mozilla.geckoview.GeckoSession.getDefaultUserAgent() }.getOrNull()
}
