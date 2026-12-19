package com.grabbit.android.core

/** Browser identity helpers. Plain string work only, so it runs in JVM unit tests. */
object BrowserCompat {
    private val WV_MARKER = Regex(""";\s*wv\)""")
    private val VERSION_TOKEN = Regex("""Version/\d+(\.\d+)*\s+""")

    /**
     * Turns the WebView's default user agent into a plain Chrome Mobile one. Sites such as Facebook
     * treat the "; wv" marker and the "Version/x.y" token as an embedded browser and serve a broken page.
     */
    fun chromeMobileUserAgent(default: String): String =
        default.replace(WV_MARKER, ")").replace(VERSION_TOKEN, "")

    private val CHROME_VERSION = Regex("""Chrome/(\d+(\.\d+)*)""")

    /** Desktop Chrome on Linux, reusing the WebView's own Chrome version so the UA stays plausible. */
    fun desktopChromeUserAgent(default: String): String {
        val version = CHROME_VERSION.find(default)?.groupValues?.get(1) ?: "120.0.0.0"
        return "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) " +
            "Chrome/$version Safari/537.36"
    }

    /** Lower-case host of an http(s) URL, or null. */
    fun hostOf(url: String?): String? {
        if (url == null) return null
        val uri = runCatching { java.net.URI(url.trim()) }.getOrNull() ?: return null
        if (uri.scheme?.lowercase() !in listOf("http", "https")) return null
        return uri.host?.lowercase()?.takeIf { it.isNotEmpty() }
    }

    private val FACEBOOK_DOMAINS = listOf("facebook.com", "fb.watch", "fb.com", "fbcdn.net")

    /** facebook.com, fb.watch, fb.com, fbcdn.net and any subdomain of them. */
    fun isFacebookFamilyHost(host: String?): Boolean {
        val h = host?.lowercase() ?: return false
        return FACEBOOK_DOMAINS.any { h == it || h.endsWith(".$it") }
    }

    /**
     * The concrete mode to apply to a page: AUTO means desktop Chrome for Facebook hosts and Chrome
     * mobile elsewhere; explicit modes are manual overrides and are returned unchanged.
     */
    fun effectiveUserAgentMode(mode: UserAgentMode, url: String?): UserAgentMode {
        if (mode != UserAgentMode.AUTO) return mode
        return if (isFacebookFamilyHost(hostOf(url))) UserAgentMode.DESKTOP_CHROME else UserAgentMode.CHROME_MOBILE
    }

    /** What the per-video Download button should do. */
    sealed class VideoTapPlan {
        /** Enqueue the page URL (yt-dlp resolves it). */
        data class Page(
            val url: String,
            val reason: String,
            val tryObserved: Boolean = false,
            val declaredMedia: Set<String> = emptySet(),
            val allowUnboundSingle: Boolean = false,
        ) : VideoTapPlan()

        /** Enqueue the plain media file with the browser's cookies. */
        data class Direct(val url: String) : VideoTapPlan()

        data class Reject(val reason: String) : VideoTapPlan()

        /** A Facebook page where no video id could be found; nothing is enqueued. */
        data class Unresolved(val detail: String) : VideoTapPlan()
    }

    /**
     * For Facebook, the first link with a video ID wins. For a blob player, the caller can
     * use a matching observed request before falling back to the page URL.
     */
    fun planVideoTap(
        src: String?,
        pageUrl: String?,
        permalink: String? = null,
        candidates: List<String> = emptyList(),
        declaredMedia: List<String> = emptyList(),
    ): VideoTapPlan {
        if (pageUrl == null || !NavigationPolicy.isWebUrl(pageUrl)) return VideoTapPlan.Reject("no web page loaded")
        val pageHost = hostOf(pageUrl)
        val cleaned = VideoBridge.cleanSrc(src)
        val facebook = isFacebookFamilyHost(pageHost) || isFacebookFamilyHost(hostOf(cleaned))
        val direct = VideoBridge.directMediaUrl(src)
        if (direct != null && !facebook) return VideoTapPlan.Direct(direct)
        val target = if (facebook) {
            // Only a URL that carries a video id works with yt-dlp; page-level /watch/<page>/ URLs do not.
            facebookVideoUrl(listOfNotNull(permalink) + candidates + listOf(pageUrl))
                ?: return VideoTapPlan.Unresolved("no facebook video id in ${1 + candidates.size + 1} candidates")
        } else pageUrl
        val reason = when {
            facebook -> "facebook page download"
            cleaned == null -> "no source, page download"
            cleaned.startsWith("blob:") -> "blob source, page download"
            else -> "not a media file, page download"
        }
        return VideoTapPlan.Page(
            target, reason, tryObserved = !facebook,
            declaredMedia = if (facebook) emptySet() else declaredMedia.mapNotNull(VideoBridge::directMediaUrl).toSet(),
            allowUnboundSingle = !facebook && cleaned?.startsWith("blob:") == true,
        )
    }

    /** Only use already-observed media. A declared source can narrow matches, never introduce a URL. */
    internal fun <T> observedChoicesForTap(
        plan: VideoTapPlan.Page,
        pageUrl: String,
        candidates: Iterable<T>,
        urlOf: (T) -> String,
        pageOf: (T) -> String,
    ): List<T> {
        if (!plan.tryObserved || plan.url != pageUrl) return emptyList()
        val matches = candidates.asSequence().filter {
            pageOf(it) == pageUrl && VideoBridge.directMediaUrl(urlOf(it)) != null &&
                !SniffFilter.isJunk(urlOf(it))
        }.distinctBy(urlOf).toList()
        val declared = matches.filter { urlOf(it) in plan.declaredMedia }
        return declared.ifEmpty { matches }
    }

    /** Desktop pages are laid out on a wide viewport and zoomed out to fit the phone; mobile pages are not. */
    fun usesWideViewport(mode: UserAgentMode): Boolean = mode == UserAgentMode.DESKTOP_CHROME

    /** Picks the user agent string for a mode. */
    fun userAgentFor(mode: UserAgentMode, default: String): String = when (mode) {
        UserAgentMode.AUTO, UserAgentMode.CHROME_MOBILE -> chromeMobileUserAgent(default)
        UserAgentMode.WEBVIEW_DEFAULT -> default
        UserAgentMode.DESKTOP_CHROME -> desktopChromeUserAgent(default)
    }
}

enum class UserAgentMode(val label: String) {
    DESKTOP_CHROME("Desktop Chrome"),
    CHROME_MOBILE("Chrome mobile"),
    WEBVIEW_DEFAULT("WebView default"),
    AUTO("Auto (desktop for Facebook)");

    fun next(): UserAgentMode = entries[(ordinal + 1) % entries.size]
}

/**
 * Session-wide browser A/B switches for tracking down rendering problems. In memory only; they
 * reset when the process dies. Not thread-safe by design: read and written on the main thread.
 */
object BrowserOptions {
    var userAgentMode: UserAgentMode = UserAgentMode.DESKTOP_CHROME
    var videoButtons: Boolean = true
    var darkPageTheme: Boolean = false

    /** false = the WebView is forced onto the software layer (LAYER_TYPE_SOFTWARE). */
    var hardwareAcceleration: Boolean = true

    /** false = shouldInterceptRequest does nothing, so no request is looked at for media. */
    var requestSniffer: Boolean = true

    /** true = WebSettings.mediaPlaybackRequiresUserGesture; the app default (false) lets media autoplay. */
    var autoplayNeedsTap: Boolean = false

    fun onOff(value: Boolean): String = if (value) "on" else "off"

    /** One line with every switch value, for the diagnostics header. */
    fun summary(): String =
        "UA=${userAgentMode.label} theme=${if (darkPageTheme) "dark" else "light"} " +
            "videoButtons=${onOff(videoButtons)} hwAccel=${onOff(hardwareAcceleration)} " +
            "requestSniffer=${onOff(requestSniffer)} autoplayNeedsTap=${onOff(autoplayNeedsTap)}"
}
