package com.grabbit.android.core

import java.io.File
import java.net.URI

/**
 * Sign-in cookies imported from a cookies.txt (Netscape format), kept in app-private storage and
 * merged with the in-app browser's cookies. Mirrors grabbit/core/cookiefile.py: a cookie goes only to
 * the host (and, for domain cookies, subdomains) it names, over https when it is marked secure.
 * Cookie names and values are never logged.
 */
data class SavedCookie(
    val domain: String, // lower case, no leading dot
    val subdomains: Boolean,
    val path: String,
    val secure: Boolean,
    val expires: Long, // seconds since the epoch; 0 is a session cookie
    val name: String,
    val value: String,
)

object CookieFile {
    private const val HTTPONLY = "#HttpOnly_"

    /** The cookies in a cookies.txt; comments, blank and malformed lines are skipped. */
    fun parse(text: String): List<SavedCookie> {
        val out = ArrayList<SavedCookie>()
        for (raw in text.lines()) {
            var line = raw.trimEnd('\r', '\n')
            if (line.startsWith(HTTPONLY)) line = line.removePrefix(HTTPONLY)
            else if (line.isBlank() || line.startsWith("#")) continue
            val f = line.split('\t')
            if (f.size != 7) continue
            val stamp = f[4].trim().let { if (it.isEmpty()) 0L else it.toDoubleOrNull()?.toLong() } ?: continue
            val domain = f[0].trim().trimStart('.').lowercase()
            val name = f[5]
            val value = f[6]
            if (domain.isEmpty() || name.isEmpty() || (name + value).any { it == ';' || it == '\r' || it == '\n' || it == '\u0000' }) continue
            out.add(
                SavedCookie(
                    domain, f[1].equals("TRUE", true) || f[0].startsWith("."),
                    f[2].ifEmpty { "/" }, f[3].equals("TRUE", true), stamp, name, value
                )
            )
        }
        return out
    }

    /** The cookies as a Netscape file, for storing. */
    fun serialize(cookies: List<SavedCookie>): String = cookies.joinToString("\n", prefix = "# Netscape HTTP Cookie File\n", postfix = "\n") {
        "${it.domain}\t${if (it.subdomains) "TRUE" else "FALSE"}\t${it.path}\t${if (it.secure) "TRUE" else "FALSE"}\t${it.expires}\t${it.name}\t${it.value}"
    }

    private fun matches(c: SavedCookie, host: String, path: String, https: Boolean, nowSec: Long): Boolean {
        if (c.secure && !https) return false
        if (c.expires != 0L && c.expires <= nowSec) return false
        if (host != c.domain && !(c.subdomains && host.endsWith("." + c.domain))) return false
        val prefix = c.path.trimEnd('/')
        return path == c.path || path.startsWith("$prefix/") || c.path == "/"
    }

    /** The `Cookie` header value for [url], or null when no cookie applies. */
    fun headerFor(cookies: List<SavedCookie>, url: String, nowSec: Long = System.currentTimeMillis() / 1000): String? {
        val uri = runCatching { URI(url.trim()) }.getOrNull() ?: return null
        val scheme = uri.scheme?.lowercase()
        val host = uri.host?.lowercase()?.takeIf { it.isNotEmpty() } ?: return null
        if (scheme != "http" && scheme != "https") return null
        val path = uri.rawPath?.takeIf { it.isNotEmpty() } ?: "/"
        return cookies.filter { matches(it, host, path, scheme == "https", nowSec) }
            .sortedByDescending { it.path.length } // most specific path first
            .joinToString("; ") { "${it.name}=${it.value}" }
            .ifEmpty { null }
    }

    /** What the Settings screen shows: how many cookies, for how many sites. */
    fun sites(cookies: List<SavedCookie>): Int = cookies.map { it.domain }.toSet().size

    /** Two Cookie headers as one; a name in [web] replaces the same name in [saved]. */
    fun merge(saved: String?, web: String?): String? {
        val merged = LinkedHashMap<String, String>()
        for (header in listOf(saved, web)) {
            for (pair in header.orEmpty().split(';')) {
                val name = pair.substringBefore('=', "").trim()
                if (name.isEmpty() || !pair.contains('=')) continue
                merged[name] = pair.substringAfter('=').trim()
            }
        }
        return merged.entries.joinToString("; ") { "${it.key}=${it.value}" }.ifEmpty { null }
    }
}

/** The one place that answers "which cookies go to this URL": saved cookies merged with the WebView's. */
object Cookies {
    const val FILE_NAME = "saved_cookies.txt"
    const val SIGN_IN_HINT = "Sign in on the Browser tab, or import a cookies.txt in Settings > Sign-in cookies."

    @Volatile private var file: File? = null
    @Volatile private var cache: List<SavedCookie>? = null

    /** Called once at startup with an app-private directory. */
    fun init(dir: File) {
        file = File(dir, FILE_NAME)
        cache = null
    }

    @Synchronized
    fun all(): List<SavedCookie> {
        cache?.let { return it }
        val f = file ?: return emptyList()
        val loaded = runCatching { if (f.exists()) CookieFile.parse(f.readText()) else emptyList() }.getOrDefault(emptyList())
        cache = loaded
        return loaded
    }

    /** Replaces the saved cookies with those in [text]; returns how many were read. */
    @Synchronized
    fun importText(text: String): Int {
        val parsed = CookieFile.parse(text)
        if (parsed.isEmpty()) return 0
        val f = file ?: return 0
        f.writeText(CookieFile.serialize(parsed))
        cache = parsed
        return parsed.size
    }

    @Synchronized
    fun clear() {
        file?.let { runCatching { it.delete() } }
        cache = emptyList()
    }

    fun count(): Int = all().size
    fun siteCount(): Int = CookieFile.sites(all())

    private fun webView(url: String): String? =
        runCatching { android.webkit.CookieManager.getInstance().getCookie(url) }.getOrNull()

    /** Only the saved cookies that apply to [url]. */
    fun saved(url: String): String? = CookieFile.headerFor(all(), url)

    /**
     * The Cookie header for [url]: saved cookies merged with the in-app browser's, which win on a
     * name clash. [useWebView] false leaves the browser's cookies out (a download not started there).
     */
    fun forUrl(url: String, useWebView: Boolean = true): String? =
        CookieFile.merge(saved(url), if (useWebView) webView(url) else null)

    /** Whether any cookie, saved or in the browser, would be sent to [url]. */
    fun hasFor(url: String): Boolean = !forUrl(url).isNullOrBlank()

    /** [message], plus how to sign in when nothing is stored for [url]'s site. */
    fun withSignInHint(message: String, url: String?): String {
        if (url.isNullOrBlank() || hasFor(url)) return message
        val host = BrowserCompat.hostOf(url) ?: return message
        return "$message No sign-in is saved for $host. $SIGN_IN_HINT"
    }
}
