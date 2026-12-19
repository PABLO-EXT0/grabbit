package com.grabbit.android.core

import org.json.JSONArray
import org.json.JSONObject

/**
 * The "KVS" section of the browser diagnostics: what kvs_page.js saw on the page (reported through the
 * bridge, so untrusted and redacted here), the media requests the WebView made, and the last tap decision.
 * Never holds cookies, tokens or query values.
 */
class KvsDiagnostics {
    private var pageState: String? = null
    private var lastTap: String? = null
    private var kvsPage = false
    private var jsError: String? = null

    private companion object {
        const val MAX_JSON = 20_000
        const val MAX_STR = 200
        val URL = Regex("""https?://[^\s"'<>]+""")
        val QUERYISH = Regex("""[?&][\w.\-\[\]]+=[^&\s"']*""")
        val SECRET_KEY = Regex("cookie|token|auth|session|signature|secret|password", RegexOption.IGNORE_CASE)
    }

    /** Strips query strings and fragments from anything URL-shaped, and any `k=v` pair left over. */
    fun redact(text: String): String =
        URL.replace(text) { BrowserDiagnostics.hostPath(it.value) }.replace(QUERYISH, "").take(MAX_STR)

    private fun clean(value: Any?, depth: Int = 0): Any? = when {
        depth > 4 -> null
        value is String -> redact(value)
        value is JSONObject -> JSONObject().also { out ->
            value.keys().asSequence().filterNot { SECRET_KEY.containsMatchIn(it) }.take(40).forEach { k ->
                clean(value.opt(k), depth + 1)?.let { out.put(redact(k), it) }
            }
        }
        value is JSONArray -> JSONArray().also { out ->
            for (i in 0 until minOf(value.length(), 20)) clean(value.opt(i), depth + 1)?.let { out.put(it) }
        }
        value is Number || value is Boolean -> value
        else -> null
    }

    /** [json] is the page's state object; anything malformed is ignored. */
    fun updatePage(json: String?) {
        if (json.isNullOrBlank() || json.length > MAX_JSON) return
        val obj = runCatching { JSONObject(json) }.getOrNull() ?: return
        val cleaned = clean(obj) as? JSONObject ?: return
        synchronized(this) {
            pageState = cleaned.toString()
            kvsPage = cleaned.optString("pills").contains("video") || ((cleaned.optJSONObject("openPlayer")?.optInt("count") ?: 0) > 0)
            cleaned.optString("error").takeIf { it.isNotEmpty() }?.let { jsError = it }
        }
    }

    /** kvs_page.js reported a KVS/OpenPlayer video page. */
    fun isKvsPage(): Boolean = synchronized(this) { kvsPage }

    fun recordTap(step: Char, why: String) = synchronized(this) { lastTap = "$step: ${redact(why)}" }

    fun reset() = synchronized(this) {
        pageState = null
        kvsPage = false
        lastTap = null
        jsError = null
    }

    /** Text block for the diagnostics dump; [recorded] are the page's media request URLs, newest first. */
    fun render(pageUrl: String?, recorded: List<String>): String = synchronized(this) {
        buildString {
            appendLine("== KVS ==")
            appendLine("page: ${pageUrl?.let { BrowserDiagnostics.hostPath(it) } ?: "none"}")
            appendLine("page state (kvs_page.js): ${pageState ?: "not reported yet"}")
            appendLine("js error: ${jsError ?: "none"}")
            appendLine("recorded media requests: ${recorded.size}")
            recorded.take(5).forEach { appendLine("  ${BrowserDiagnostics.hostPath(it)}") }
            appendLine("last tap: ${lastTap ?: "none"}")
        }
    }
}
