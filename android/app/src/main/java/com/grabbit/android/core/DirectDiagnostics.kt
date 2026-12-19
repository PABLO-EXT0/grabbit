package com.grabbit.android.core

/**
 * The last failed direct downloads, for "Copy diagnostics": what was asked and what came back. Hosts and
 * paths only (no query, so no signed tokens); whether Referer / Cookie / User-Agent were sent is a yes/no,
 * their values never are kept.
 */
object DirectDiagnostics {
    private const val MAX = 10
    private val records = ArrayDeque<String>()
    private val inBrowser = ArrayDeque<String>()
    private val URL = Regex("""https?://[^\s"'<>]+""")
    private val QUERYISH = Regex("""[?&]?[\w.\-\[\]]+=[^&\s"']*""")

    /** Strips query strings from anything URL-shaped (signed tokens), control chars, and long text. */
    fun redact(text: String?): String =
        URL.replace(text.orEmpty()) { BrowserDiagnostics.hostPath(it.value) }.replace(QUERYISH, "")
            .filterNot { it.isISOControl() }.take(160)

    /** One line per in-browser download event: start/end, fresh host+path (no query), status, bytes, chunks, error. */
    fun recordInBrowser(jobId: Long, event: String, freshUrl: String? = null, status: Int = 0, bytes: Long = 0, chunks: Int = 0, error: String? = null) =
        synchronized(inBrowser) {
            val fresh = freshUrl?.let { BrowserDiagnostics.hostPath(it) } ?: "none"
            inBrowser.addFirst("webview-fetch job=$jobId $event fresh=$fresh status=$status bytes=$bytes chunks=$chunks error=${error?.let { redact(it) }?.ifBlank { null } ?: "none"}")
            while (inBrowser.size > MAX * 2) inBrowser.removeLast()
        }

    fun inBrowserLines(): List<String> = synchronized(inBrowser) { inBrowser.toList() }

    data class Sent(val referer: Boolean, val cookie: Boolean, val userAgent: Boolean)

    fun recordFailure(
        method: String, status: Int, finalUrl: String, sent: Sent,
        contentType: String?, server: String?, redirectHosts: List<String>
    ) = synchronized(records) {
        val line = "$method $status ${BrowserDiagnostics.hostPath(finalUrl)} referer=${sent.referer} cookie=${sent.cookie} " +
            "ua=${sent.userAgent} type=${clip(contentType)} server=${clip(server)} hops=${redirectHosts.joinToString(">").ifEmpty { "none" }}"
        records.addFirst(line)
        while (records.size > MAX) records.removeLast()
    }

    private fun clip(v: String?) = v?.filterNot { it.isISOControl() }?.take(60)?.ifBlank { null } ?: "none"

    fun clear() {
        synchronized(records) { records.clear() }
        synchronized(inBrowser) { inBrowser.clear() }
    }

    fun render(): String = synchronized(records) {
        buildString {
            appendLine("== Downloads (last failed direct downloads) ==")
            if (records.isEmpty()) appendLine("none") else records.forEach { appendLine(it) }
            appendLine("== In-browser downloads ==")
            val lines = inBrowserLines()
            if (lines.isEmpty()) appendLine("none") else lines.forEach { appendLine(it) }
        }
    }
}
