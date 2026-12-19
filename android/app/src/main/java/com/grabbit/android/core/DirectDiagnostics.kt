package com.grabbit.android.core

/**
 * The last failed direct downloads, for "Copy diagnostics": what was asked and what came back. Hosts and
 * paths only (no query, so no signed tokens); whether Referer / Cookie / User-Agent were sent is a yes/no,
 * their values never are kept.
 */
object DirectDiagnostics {
    private const val MAX = 10
    private val records = ArrayDeque<String>()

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

    fun clear() = synchronized(records) { records.clear() }

    fun render(): String = synchronized(records) {
        buildString {
            appendLine("== Downloads (last failed direct downloads) ==")
            if (records.isEmpty()) appendLine("none") else records.forEach { appendLine(it) }
        }
    }
}
