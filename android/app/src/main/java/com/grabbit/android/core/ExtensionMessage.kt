package com.grabbit.android.core

import org.json.JSONArray
import org.json.JSONObject

/** What the built-in extension (assets/extensions/grabbit) says. Everything in it is checked here. */
sealed class ExtensionMessage {
    /** A request the page made that may be a video, with the headers the browser sent with it. */
    data class Media(val url: String, val pageUrl: String, val pageTitle: String, val headers: Map<String, String>) :
        ExtensionMessage() {
        fun header(name: String): String? = headers.entries.firstOrNull { it.key.equals(name, ignoreCase = true) }?.value
    }

    data class AllCookies(val cookies: List<BrowserCookie>) : ExtensionMessage()
    data class CookieChange(val cookie: BrowserCookie, val removed: Boolean) : ExtensionMessage()

    /** The Download button over a video. Page-controlled strings: cleaned and capped. */
    data class Tap(val src: String?, val permalink: String?, val candidates: List<String>, val label: String) :
        ExtensionMessage()

    data class Report(val text: String) : ExtensionMessage()

    /** Videos kvs_page.js found on the page (JSON, checked by [KvsPage.parse]). */
    data class Kvs(val json: String) : ExtensionMessage()

    /** What kvs_page.js saw on the page, for the diagnostics. */
    data class KvsState(val json: String) : ExtensionMessage()

    /** A request's address alone: where a media request was redirected to. */
    data class Request(val url: String) : ExtensionMessage()

    /** The page's answer to a call ([PageCalls]). */
    data class Answer(val id: Int, val value: Any?) : ExtensionMessage()

    /** The page's download code reporting ([com.grabbit.android.engine.InBrowserDownloader.onPageMessage]). */
    data class Download(val body: JSONObject) : ExtensionMessage()

    /** How many of the old browser's cookies the engine took over. */
    data class CookiesImported(val count: Int, val failed: Int) : ExtensionMessage()

    /** A content script starting: it is answered with the page switches. */
    object Hello : ExtensionMessage()

    companion object {
        private const val MAX_URL = 8192

        fun parse(message: Any?): ExtensionMessage? {
            val json = message as? JSONObject ?: return null
            return when (json.optString("type")) {
                "media" -> {
                    val url = json.text("url")?.takeIf { it.length <= MAX_URL && NavigationPolicy.isWebUrl(it) }
                        ?: return null
                    val headers = json.optJSONObject("headers")
                    Media(
                        url,
                        json.text("pageUrl").orEmpty(),
                        json.text("pageTitle").orEmpty().take(300),
                        headers?.keys()?.asSequence()?.associateWith { headers.optString(it) }.orEmpty()
                    )
                }
                "cookies" -> AllCookies(json.optJSONArray("cookies").objects().mapNotNull(::cookie))
                "cookie" -> {
                    val cookie = json.optJSONObject("cookie")?.let(::cookie) ?: return null
                    CookieChange(cookie, json.optBoolean("removed"))
                }
                "tap" -> Tap(
                    VideoBridge.cleanSrc(json.text("src")),
                    json.text("permalink")?.takeIf { it.length <= 2048 },
                    candidates(json.text("candidates")),
                    json.text("label").orEmpty().trim().take(200)
                )
                "hello" -> Hello
                "cookiesImported" -> CookiesImported(json.optInt("count"), json.optInt("failed"))
                "kvs" -> json.text("json")?.takeIf { it.length <= KvsPage.MAX_JSON }?.let(::Kvs)
                "kvsState" -> json.text("json")?.let { KvsState(it.take(20_000)) }
                "request" -> json.text("url")?.takeIf { it.length <= MAX_URL && NavigationPolicy.isWebUrl(it) }?.let(::Request)
                "answer" -> Answer(json.optInt("id"), json.opt("value"))
                "dl" -> Download(json)
                "report" -> Report(json.text("text").orEmpty().take(120))
                else -> null
            }
        }

        private fun JSONObject.text(name: String): String? = opt(name) as? String

        private fun JSONArray?.objects(): List<JSONObject> =
            if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

        private fun cookie(json: JSONObject): BrowserCookie? {
            val domain = json.text("domain")?.takeIf { it.isNotEmpty() } ?: return null
            return BrowserCookie(
                name = json.optString("name"),
                value = json.optString("value"),
                domain = domain,
                path = json.optString("path").ifEmpty { "/" },
                secure = json.optBoolean("secure"),
                hostOnly = json.optBoolean("hostOnly"),
                expires = json.optLong("expires")
            )
        }

        /** At most 60 strings of at most 2048 characters; anything malformed gives an empty list. */
        private fun candidates(json: String?): List<String> {
            if (json.isNullOrBlank() || json.length > 100_000) return emptyList()
            return runCatching {
                val array = JSONArray(json)
                (0 until minOf(array.length(), 60)).mapNotNull { i -> (array.opt(i) as? String)?.takeIf { it.length <= 2048 } }
            }.getOrDefault(emptyList())
        }
    }
}
