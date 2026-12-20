package com.grabbit.android.core

import okhttp3.OkHttpClient
import okhttp3.Request
import java.net.URI

/** Facebook share links (`/share/v/ID`, `fb.watch/ID`) only redirect to the video page; mirrors core/streams/facebook.py. */
object FacebookResolver {
    const val HOPS = 8
    const val LOGIN_REQUIRED = "Facebook needs you to be logged in: open the Browser tab, sign in to " +
        "Facebook there, open the video, and start the download from that page. " +
        "Or import a cookies.txt in Settings > Sign-in cookies."
    const val USER_AGENT = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) " +
        "Chrome/131.0.0.0 Mobile Safari/537.36"

    private val HOSTS = Regex("^((www|m|web)\\.)?facebook\\.com$")
    private val SHARE = Regex("^/share/(v|r|p)/", RegexOption.IGNORE_CASE)
    private val LOGIN_PATH = Regex("^/(login|checkpoint)(/|\\.php|$)", RegexOption.IGNORE_CASE)

    /** What yt-dlp's Facebook extractor says when the page wants a sign-in. */
    private val LOGIN_ERRORS = listOf(
        "you must log in",
        "registered users",
        "log in to continue",
        "login required",
        "requires authentication",
        "no video found",
        "check if this post is accessible"
    )

    class LoginRequiredException : Exception(LOGIN_REQUIRED)

    private fun parse(url: String): URI? = runCatching { URI(url.trim()) }.getOrNull()

    private fun hostOf(uri: URI): String = uri.host.orEmpty().lowercase()

    fun isShareLink(url: String): Boolean {
        val uri = parse(url) ?: return false
        if (uri.scheme?.lowercase() !in listOf("http", "https")) return false
        val host = hostOf(uri)
        return host == "fb.watch" || (HOSTS.matches(host) && SHARE.containsMatchIn(uri.path.orEmpty()))
    }

    fun isFacebookHost(host: String): Boolean =
        host == "fb.watch" || host == "mbasic.facebook.com" || HOSTS.matches(host) || host.endsWith(".facebook.com")

    /** Whether `url` may be requested, and may carry cookies: https to a Facebook host only. */
    fun isAllowed(url: String): Boolean {
        val uri = parse(url) ?: return false
        return uri.scheme?.lowercase() == "https" && isFacebookHost(hostOf(uri))
    }

    /** Whether `url` is Facebook's sign-in page. */
    fun isLoginPage(url: String): Boolean {
        val uri = parse(url) ?: return false
        return isFacebookHost(hostOf(uri)) && LOGIN_PATH.containsMatchIn(uri.path.orEmpty())
    }

    /** Whether a yt-dlp error is Facebook asking for a sign-in. */
    fun isLoginError(raw: String?): Boolean {
        val low = raw.orEmpty().lowercase()
        return "facebook" in low && LOGIN_ERRORS.any { it in low }
    }

    /**
     * The page a share link leads to: redirects are followed by hand so every hop is checked first.
     * Any failure leaves the original `url`; a login page throws [LoginRequiredException].
     * The cookie header goes to Facebook hosts over https only, and is never logged.
     */
    fun resolve(url: String, cookie: String?, client: OkHttpClient, hops: Int = HOPS): String {
        if (!isShareLink(url)) return url
        val noFollow = client.newBuilder().followRedirects(false).followSslRedirects(false).build()
        var current = url
        repeat(hops) {
            if (!isAllowed(current)) return url
            val next = try {
                val request = Request.Builder().url(current).header("User-Agent", USER_AGENT)
                    .header("Accept-Language", "en-US,en;q=0.9")
                    .apply { if (!cookie.isNullOrBlank()) header("Cookie", cookie) }
                    .build()
                noFollow.newCall(request).execute().use { response ->
                    val location = response.header("Location")
                    if (!response.isRedirect || location == null) return current
                    response.request.url.resolve(location)?.toString()
                }
            } catch (e: Exception) {
                return url
            } ?: return url
            current = next
            if (isLoginPage(current)) throw LoginRequiredException()
        }
        return url
    }
}
