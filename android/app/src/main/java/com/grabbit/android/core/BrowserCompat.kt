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
}
