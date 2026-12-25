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
        data class Page(val url: String, val reason: String, val tryObserved: Boolean = false) : VideoTapPlan()

        /** Enqueue the plain media file with the browser's cookies. */
        data class Direct(val url: String) : VideoTapPlan()

        data class Reject(val reason: String) : VideoTapPlan()

        /** A Facebook page where no video id could be found; nothing is enqueued. */
        data class Unresolved(val detail: String) : VideoTapPlan()
    }

    /** What a tap decided: [step] a = in-page flashvars (JS, before this), b = the video's own src, c = a recorded media request, d = page plan. */
    data class TapDecision(val step: Char, val plan: VideoTapPlan, val why: String)

    fun planVideoTap(
        src: String?,
        pageUrl: String?,
        permalink: String? = null,
        candidates: List<String> = emptyList(),
        recorded: List<String> = emptyList(),
        kvsPage: Boolean = false
    ): VideoTapPlan = decideTap(src, pageUrl, permalink, candidates, recorded, kvsPage).plan

    /**
     * Like the desktop extension, download what the browser actually plays, whether or not the player is
     * recognised: (b) the tapped video's own http(s) src, (c) the best media request the page made (a preview
     * never beats a full video), (d) hand the page to the resolver. Step (a), flashvars read in the page,
     * runs in JS before this is called. Facebook keeps its page-based logic. A card for another KVS video
     * (permalink) skips b and c: those belong to the player of the current page. Steps b and c apply only on
     * KVS/OpenPlayer pages ([kvsPage] = kvs_page.js reported one, or the page URL is KVS-shaped); any other
     * site keeps the earlier behaviour (a src is downloaded directly only with a media extension).
     * [recorded] is newest first.
     */
    fun decideTap(
        src: String?,
        pageUrl: String?,
        permalink: String? = null,
        candidates: List<String> = emptyList(),
        recorded: List<String> = emptyList(),
        kvsPage: Boolean = false,
        sizes: Map<String, Long> = emptyMap()
    ): TapDecision {
        if (pageUrl == null || !NavigationPolicy.isWebUrl(pageUrl)) {
            return TapDecision('d', VideoTapPlan.Reject("no web page loaded"), "no web page loaded")
        }
        val pageHost = hostOf(pageUrl)
        val cleaned = VideoBridge.cleanSrc(src)
        val facebook = isFacebookFamilyHost(pageHost) || isFacebookFamilyHost(hostOf(cleaned))
        val kvsMode = kvsPage || isKvsVideoPage(pageUrl)
        // The element the button is on: its own http(s) src wins on any page, unless it is ad media or a preview.
        if (!facebook && cleaned != null && NavigationPolicy.isWebUrl(cleaned) &&
            !SniffFilter.isAdHost(cleaned) && !SniffFilter.isTeaser(cleaned) && !SniffFilter.isPiece(cleaned) &&
            (!kvsMode || permalink?.takeIf { isKvsVideoPage(it) && it.substringBefore('#') != pageUrl.substringBefore('#') } == null)
        ) {
            return TapDecision('b', VideoTapPlan.Direct(cleaned), "video src ${BrowserDiagnostics.hostPath(cleaned)}")
        }
        if (!facebook && !kvsMode) {
            val kvs = listOfNotNull(permalink, pageUrl).firstOrNull { isKvsVideoPage(it) }
            if (kvs != null) return TapDecision('d', VideoTapPlan.Page(kvs, "kvs video page download"), "kvs video page download")
            val direct = VideoBridge.directMediaUrl(src)
            if (direct != null && !SniffFilter.isAdHost(direct)) return TapDecision('b', VideoTapPlan.Direct(direct), "video src ${BrowserDiagnostics.hostPath(direct)}")
        }
        if (!facebook && kvsMode) {
            val otherCard = permalink?.takeIf { isKvsVideoPage(it) && it.substringBefore('#') != pageUrl.substringBefore('#') }
            if (otherCard == null) {
                if (cleaned != null && NavigationPolicy.isWebUrl(cleaned) && !SniffFilter.isTeaser(cleaned) && !SniffFilter.isPiece(cleaned) && !SniffFilter.isAdHost(cleaned)) {
                    return TapDecision('b', VideoTapPlan.Direct(cleaned), "video src ${BrowserDiagnostics.hostPath(cleaned)}")
                }
                val rec = chooseRecorded(recorded, cleaned, pageUrl, sizes)
                if (rec != null) {
                    return TapDecision('c', VideoTapPlan.Direct(rec), "recorded request ${BrowserDiagnostics.hostPath(rec)} of ${recorded.size}")
                }
            }
            val kvs = listOfNotNull(permalink, pageUrl).firstOrNull { isKvsVideoPage(it) }
            if (kvs != null) {
                return TapDecision('d', VideoTapPlan.Page(kvs, "kvs video page download"), "no src or recorded media (src=${srcKind(cleaned)}, recorded=${recorded.size}), page plan")
            }
        }
        val target = if (facebook) {
            // Only a URL that carries a video id works with yt-dlp; page-level /watch/<page>/ URLs do not.
            facebookVideoUrl(listOfNotNull(permalink) + candidates + listOf(pageUrl))
                ?: return TapDecision('d', VideoTapPlan.Unresolved("no facebook video id in ${1 + candidates.size + 1} candidates"), "facebook: no video id")
        } else pageUrl
        val reason = when {
            facebook -> "facebook page download"
            cleaned == null -> "no source, page download"
            cleaned.startsWith("blob:") -> "blob source, page download"
            else -> "not a media file, page download"
        }
        val plan = VideoTapPlan.Page(target, reason, tryObserved = !facebook && cleaned?.startsWith("blob:") == true)
        return TapDecision('d', plan, "$reason (src=${srcKind(cleaned)}, recorded=${recorded.size})")
    }

    private fun srcKind(cleaned: String?): String = when {
        cleaned == null -> "none"
        cleaned.startsWith("blob:") -> "blob"
        NavigationPolicy.isWebUrl(cleaned) -> if (SniffFilter.isTeaser(cleaned)) "preview" else "http"
        else -> "other"
    }

    /**
     * Best recorded media request (newest first in [recorded]): never a preview/trailer or stream piece; the
     * exact tapped [src] first, else a progressive file over a manifest, higher quality first, then newest.
     */
    fun chooseRecorded(recorded: List<String>, src: String? = null, pageUrl: String? = null, sizes: Map<String, Long> = emptyMap()): String? {
        val usable = SniffFilter.mainCandidates(
            recorded.asSequence().filter { SniffFilter.isMediaUrl(it) && !SniffFilter.isTeaser(it) && !SniffFilter.isPiece(it) }
                .distinct().toList(),
            pageUrl
        )
        if (usable.isEmpty()) return null
        if (src != null) usable.firstOrNull { it == src }?.let { return it }
        fun score(url: String): Int {
            val quality = Regex("(\\d{3,4})p").find(url.substringBefore('?').lowercase())?.groupValues?.get(1)?.toIntOrNull() ?: 0
            return when (SniffFilter.extOf(url)) {
                "mp4", "webm", "m4v", "mov", "mkv" -> 2_000_000 + quality
                "m3u8", "mpd" -> 1_000_000 + quality
                "" -> 1_500_000 + quality // KVS /get_file/ without an extension
                else -> quality
            }
        }
        // Largest known progressive file first (a short ad is small); manifests and unknown sizes skip this rule.
        fun progressive(url: String) = SniffFilter.extOf(url) !in setOf("m3u8", "mpd")
        val bySize = usable.filter { progressive(it) && (sizes[it] ?: 0L) > 0L }
        if (bySize.isNotEmpty()) {
            val top = bySize.maxOf { sizes.getValue(it) }
            val tied = usable.filter { it in bySize && sizes.getValue(it) == top }
            return tied.maxByOrNull { score(it) }
        }
        // maxByOrNull keeps the first of equal scores, which is the newest.
        return usable.maxByOrNull { score(it) }
    }

    private val kvsPlaylistPath = Regex("^/(?:[a-z]{2}/)?playlists/[^/]+/[^/]+/?$", RegexOption.IGNORE_CASE)
    private val kvsVideoPath = Regex("^/(?:[a-z]{2}/)?videos?/\\d+(?:/.*)?$", RegexOption.IGNORE_CASE)

    /** True for http(s) URLs shaped like /videos/<id>/<slug>/ or /video/<id>/..., optionally under a locale like /en/. */
    fun isKvsVideoPage(url: String?): Boolean {
        if (url.isNullOrBlank()) return false
        val uri = runCatching { java.net.URI(url.trim()) }.getOrNull() ?: return false
        if (uri.scheme?.lowercase() !in setOf("http", "https") || uri.host.isNullOrBlank()) return false
        return kvsVideoPath.matches(uri.rawPath.orEmpty()) ||
            (kvsPlaylistPath.matches(uri.rawPath.orEmpty()) && Regex("(^|&)video=[^&]+").containsMatchIn(uri.rawQuery.orEmpty()))
    }

    /**
     * Reuse one recent, non-fragment media request from this exact page. When several match, pick like the
     * desktop extension: exact tapped src, else the best progressive file, else a manifest, else the first.
     */
    internal fun <T> observedForTap(
        plan: VideoTapPlan.Page,
        pageUrl: String,
        candidates: Iterable<T>,
        urlOf: (T) -> String,
        pageOf: (T) -> String,
        src: String? = null,
    ): T? {
        if (!plan.tryObserved || plan.url != pageUrl) return null
        val matches = candidates.asSequence().filter {
            pageOf(it) == pageUrl && VideoBridge.directMediaUrl(urlOf(it)) != null &&
                !SniffFilter.isJunk(urlOf(it))
        }.distinctBy(urlOf).toList()
        if (matches.size <= 1) return matches.firstOrNull()
        val cleanedSrc = VideoBridge.cleanSrc(src)
        if (cleanedSrc != null) matches.firstOrNull { urlOf(it) == cleanedSrc }?.let { return it }
        fun score(url: String): Int {
            val path = url.substringBefore('?').substringBefore('#').lowercase()
            val quality = Regex("(\\d{3,4})p").find(path)?.groupValues?.get(1)?.toIntOrNull() ?: 0
            return when {
                path.endsWith(".mp4") || path.endsWith(".webm") -> 2_000_000 + quality
                path.endsWith(".m3u8") || path.endsWith(".mpd") -> 1_000_000 + quality
                else -> quality
            }
        }
        // maxByOrNull keeps the first of equal scores, so the choice is deterministic.
        return matches.maxByOrNull { score(urlOf(it)) }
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

    /** True asks sites for their desktop layout, the default. */
    var desktopSite: Boolean = true
    /** Pages are asked for their dark look; there is no switch. */
    val darkPageTheme: Boolean = true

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
