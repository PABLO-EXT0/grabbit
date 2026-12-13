package com.grabbit.android.core

import java.net.URLDecoder

/** What the browser tab should do with a main-frame navigation request. */
sealed class NavDecision {
    /** Let the WebView load the URL normally. */
    object Allow : NavDecision()

    /** Swallow the navigation and stay on the current page. */
    object Block : NavDecision()

    /** Swallow the navigation and load [url] (an http(s) URL) instead. */
    data class Redirect(val url: String) : NavDecision()
}

/**
 * Pure URL policy for the in-app browser. Sites such as Facebook redirect mobile
 * visitors to app deep links (fb://, intent://, market://) that a WebView cannot
 * load and would show as net::ERR_UNKNOWN_URL_SCHEME. We keep the user on the web page.
 * Plain string parsing only, so it runs in JVM unit tests.
 */
object NavigationPolicy {
    private const val FALLBACK_KEY = "S.browser_fallback_url="
    private val FB_FULLSCREEN_VIDEO =
        Regex("^fb://fullscreen_video/(\\d{1,30})(?:[/?#].*)?$", RegexOption.IGNORE_CASE)

    fun decide(url: String): NavDecision {
        val u = url.trim()
        val scheme = u.substringBefore(':', "").lowercase()
        return when {
            scheme == "http" || scheme == "https" -> NavDecision.Allow
            // about:blank and similar internal pages are harmless; javascript: is never a navigation target.
            scheme == "about" -> NavDecision.Allow
            // blob: and data: are in-page resources (e.g. player blobs), not app deep links.
            scheme == "blob" || scheme == "data" -> NavDecision.Allow
            scheme == "fb" -> facebookWatchUrl(u)?.let { NavDecision.Redirect(it) } ?: NavDecision.Block
            scheme == "intent" -> intentFallback(u)?.let { NavDecision.Redirect(it) } ?: NavDecision.Block
            else -> NavDecision.Block
        }
    }

    /** fb://fullscreen_video/<id>(?...) becomes the web watch page for that video; anything else is null. */
    fun facebookWatchUrl(url: String): String? {
        val id = FB_FULLSCREEN_VIDEO.matchEntire(url.trim())?.groupValues?.get(1) ?: return null
        return "https://www.facebook.com/watch/?v=$id"
    }

    fun isWebUrl(url: String?): Boolean {
        val s = url?.trimStart()?.lowercase() ?: return false
        return s.startsWith("http://") || s.startsWith("https://")
    }

    private fun intentFallback(url: String): String? {
        val extras = url.substringAfter("#Intent;", "")
        if (extras.isEmpty()) return null
        val raw = extras.split(';')
            .firstOrNull { it.startsWith(FALLBACK_KEY) }
            ?.removePrefix(FALLBACK_KEY) ?: return null
        val decoded = runCatching { URLDecoder.decode(raw, "UTF-8") }.getOrNull() ?: return null
        return decoded.takeIf { isWebUrl(it) }
    }
}
