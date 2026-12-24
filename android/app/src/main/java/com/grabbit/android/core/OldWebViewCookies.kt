package com.grabbit.android.core

import org.json.JSONObject

/**
 * Up to 1.6 the Browser tab was a WebView, which kept its sign-ins in its own cookie database. They are
 * handed to the new engine once, so sites stay signed in across the update. Values are never logged.
 */
object OldWebViewCookies {
    const val QUERY = "SELECT * FROM cookies"

    /** Seconds from 1601-01-01, where Chromium counts from, to 1970-01-01. */
    private const val EPOCH_GAP = 11_644_473_600L

    /**
     * One database row (column name to text) as the built-in extension sets it, or null for a row that
     * cannot be carried over: expired, partitioned, encrypted or without a site.
     */
    fun convert(row: Map<String, String?>, nowSeconds: Long): JSONObject? {
        val host = row["host_key"].orEmpty()
        val name = row["name"].orEmpty()
        val value = row["value"].orEmpty()
        if (host.trimStart('.').isEmpty() || !row["top_frame_site_key"].isNullOrEmpty()) return null
        if (name.isEmpty() && value.isEmpty()) return null
        val micros = row["expires_utc"]?.toLongOrNull() ?: 0L
        val expires = if (row["has_expires"] == "0" || micros <= 0L) 0L else micros / 1_000_000 - EPOCH_GAP
        if (expires != 0L && expires <= nowSeconds) return null
        // An empty value beside encrypted bytes: there is nothing readable to carry.
        if (value.isEmpty() && row["has_encrypted_value"] == "1") return null
        val secure = row["is_secure"] == "1"
        val path = row["path"].orEmpty().ifEmpty { "/" }
        return JSONObject().apply {
            put("url", (if (secure) "https://" else "http://") + host.trimStart('.') + path)
            put("name", name)
            put("value", value)
            put("path", path)
            // Without a domain the cookie stays host-only, as it was.
            if (host.startsWith(".")) put("domain", host)
            put("secure", secure)
            put("httpOnly", row["is_httponly"] == "1")
            if (expires != 0L) put("expirationDate", expires)
            when (row["samesite"]) {
                "0" -> if (secure) put("sameSite", "no_restriction")
                "1" -> put("sameSite", "lax")
                "2" -> put("sameSite", "strict")
            }
        }
    }
}
