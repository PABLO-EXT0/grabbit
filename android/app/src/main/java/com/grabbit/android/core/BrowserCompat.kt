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

    /** Picks the user agent string for a mode. */
    fun userAgentFor(mode: UserAgentMode, default: String): String = when (mode) {
        UserAgentMode.CHROME_MOBILE -> chromeMobileUserAgent(default)
        UserAgentMode.WEBVIEW_DEFAULT -> default
        UserAgentMode.DESKTOP_CHROME -> desktopChromeUserAgent(default)
    }
}

enum class UserAgentMode(val label: String) {
    CHROME_MOBILE("Chrome mobile"),
    WEBVIEW_DEFAULT("WebView default"),
    DESKTOP_CHROME("Desktop Chrome");

    fun next(): UserAgentMode = entries[(ordinal + 1) % entries.size]
}

/**
 * Session-wide browser A/B switches for tracking down rendering problems. In memory only; they
 * reset when the process dies. Not thread-safe by design: read and written on the main thread.
 */
object BrowserOptions {
    var userAgentMode: UserAgentMode = UserAgentMode.CHROME_MOBILE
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
