package com.grabbit.android.core

import kotlinx.coroutines.CompletableDeferred

/**
 * The storage link behind a player-signed /get_video/ URL. The origin refuses every client but the browser and
 * 302s the browser's own <video> request to a storage host (`st43.site.com/remote_control.php?file=…`). The
 * Browser tab triggers that request, this class picks the redirect target out of the requests the WebView
 * reports, and the app then downloads it itself.
 */
object StorageCapture {
    /** How long after the trigger a storage request still counts. */
    const val WINDOW_MS = 15_000L
    /** Without a capture by then, the page also tries `fetch(url, {redirect:'manual'})`. */
    const val FETCH_NUDGE_MS = 6_000L

    private val STORAGE_HOST = Regex("""^st\d+\.""", RegexOption.IGNORE_CASE)

    private fun hostOf(url: String): String =
        url.substringAfter("://", "").substringBefore('/').substringBefore('?').substringBefore('#')
            .substringAfterLast('@').substringBefore(':').lowercase()

    private fun pathOf(url: String): String =
        url.substringAfter("://", "").substringAfter('/', "").substringBefore('?').substringBefore('#').lowercase()

    /** A request to a storage host (st<digits>.<site>) of the video page's own site, or a remote_control.php one. */
    fun isStorageUrl(url: String?, pageUrl: String?): Boolean {
        if (url.isNullOrBlank() || pageUrl.isNullOrBlank() || !NavigationPolicy.isWebUrl(url)) return false
        if (!KvsPage.sharesSite(url, pageUrl)) return false
        if (InBrowser.routes(url, pageUrl)) return false // the signed link itself is not the storage link
        val host = hostOf(url)
        return STORAGE_HOST.containsMatchIn(host) || "remote_control.php" in pathOf(url)
    }

    /** One capture: armed at the trigger, takes the first storage URL seen within the window. */
    class Capture(
        val jobId: Long,
        val pageUrl: String,
        private val triggeredAt: Long,
        private val now: () -> Long = System::currentTimeMillis
    ) {
        val result = CompletableDeferred<String>()
        @Volatile var seen = 0; private set

        /** Offers a request URL seen right now; true when it became the capture. */
        @Synchronized
        fun offer(url: String?, atMs: Long = now()): Boolean {
            if (result.isCompleted || url == null || !isStorageUrl(url, pageUrl)) return false
            if (atMs < triggeredAt || atMs - triggeredAt > WINDOW_MS) return false
            seen++
            return result.complete(url)
        }
    }

    @Volatile private var active: Capture? = null

    fun arm(capture: Capture) { active = capture }
    fun disarm(capture: Capture) { if (active === capture) active = null }

    /** Called for every request the WebView reports (intercepted, failed or HTTP error); cheap when nothing is armed. */
    fun onRequest(url: String?): Boolean = active?.offer(url) ?: false
}
