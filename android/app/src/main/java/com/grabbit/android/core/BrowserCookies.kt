package com.grabbit.android.core

/** A cookie as the built-in extension reports it. [expires] is in seconds, 0 for a session cookie. */
data class BrowserCookie(
    val name: String,
    val value: String,
    val domain: String,
    val path: String = "/",
    val secure: Boolean = false,
    val hostOnly: Boolean = false,
    val expires: Long = 0
)

/**
 * The browser's cookies, mirrored in memory (never written to disk) so a download started outside the
 * page can send them. Filled by the built-in extension; read from any thread.
 */
object BrowserCookies {
    private val jar = LinkedHashMap<Triple<String, String, String>, BrowserCookie>()

    private fun key(c: BrowserCookie) = Triple(c.domain.lowercase().removePrefix("."), c.path, c.name)

    @Synchronized
    fun replace(all: List<BrowserCookie>) {
        jar.clear()
        all.forEach { jar[key(it)] = it }
    }

    @Synchronized
    fun put(cookie: BrowserCookie) {
        jar[key(cookie)] = cookie
    }

    @Synchronized
    fun remove(cookie: BrowserCookie) {
        jar.remove(key(cookie))
    }

    @Synchronized
    fun clear() = jar.clear()

    /** The Cookie header the browser would send to [url], or null. Longer paths come first. */
    @Synchronized
    fun headerFor(url: String, nowSeconds: Long = System.currentTimeMillis() / 1000): String? {
        val host = BrowserCompat.hostOf(url)?.lowercase() ?: return null
        val https = url.startsWith("https://", ignoreCase = true)
        val path = "/" + url.substringAfter("://").substringBefore('?').substringBefore('#').substringAfter('/', "")
        return jar.values.filter { c ->
            val domain = c.domain.lowercase().removePrefix(".")
            (host == domain || (!c.hostOnly && host.endsWith(".$domain"))) &&
                (path == c.path || path.startsWith(c.path.trimEnd('/') + "/")) &&
                (!c.secure || https) &&
                (c.expires == 0L || c.expires > nowSeconds)
        }.sortedByDescending { it.path.length }
            .joinToString("; ") { if (it.name.isEmpty()) it.value else "${it.name}=${it.value}" }
            .ifEmpty { null }
    }
}
