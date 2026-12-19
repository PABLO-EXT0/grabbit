package com.grabbit.android.core

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.jsoup.Jsoup
import java.math.BigInteger
import java.util.Locale

/**
 * Kernel Video Sharing (KVS) sites: reads the player's `flashvars`, undoes the scrambled `function/0/` links
 * (yt-dlp's `_kvs_get_real_url`) and lists video pages of profiles, playlists and categories.
 * It only uses the session the user's own browser already has; a bot check is reported, never solved.
 */
object KvsResolver {
    const val CHALLENGE = "This site checks your browser first. Open the page in GrabBit's Browser tab " +
        "and use the Download button there."
    const val PLAYLIST_CHALLENGE = "This site checks your browser first. Open this page in GrabBit's Browser tab " +
        "and tap \u201cDownload all videos\u201d."
    const val LINK_EXPIRED = "Link expired \u2014 open the video in the Browser tab and tap Download again."
    const val USER_AGENT = FacebookResolver.USER_AGENT
    const val DEFAULT_LIMIT = 200
    const val MAX_PAGES = 100
    private const val MAX_BYTES = 5_000_000L
    private const val PREFIX = "function/0/"
    private const val SHUFFLE = 32

    data class Variant(val height: Int?, val url: String)
    data class Entry(val url: String, val title: String)
    data class Page(val url: String, val status: Int, val html: String, val setCookies: List<String> = emptyList())
    data class Resolved(val variants: List<Variant>, val pageUrl: String, val setCookies: List<String>)

    /** A listing pager: [page] is the number the link asks for, when it says so. */
    data class Pager(val url: String, val page: Int?)

    class ChallengeException : Exception(CHALLENGE)

    /** Not a KVS video page (or not readable): the caller may try another route. */
    class NoVideoException(message: String) : IllegalStateException(message)

    private val VIDEO_PATH = Regex("^(/[a-z]{2})?/videos?/(\\d+)(/|$)", RegexOption.IGNORE_CASE)
    // /videos/<slug>/ without an id (sites like the playlist site): not a sort or paging page of a listing
    private val SLUG_VIDEO_PATH = Regex("^(/[a-z]{2})?/videos?/([^/]+)(/|$)", RegexOption.IGNORE_CASE)
    private val LISTING_WORDS = setOf(
        "page", "latest", "new", "newest", "top", "top-rated", "most-popular", "popular", "most-viewed", "random",
        "categories", "tags", "models", "search", "all", "best", "trending", "hd", "longest", "featured"
    )
    private val LISTING_PATH = Regex(
        "^(/[a-z]{2})?/(creators|models|pornstars|channels|members|playlists|categories|tags|sites|search)(/|$)",
        RegexOption.IGNORE_CASE
    )
    // /playlists/<id>/<slug>/ : its videos are the same path with ?video=<slug>
    private val PLAYLIST_PATH = Regex("^((/[a-z]{2})?/playlists/[^/]+/[^/]+)/?$", RegexOption.IGNORE_CASE)
    private val PAIR = Regex("([A-Za-z_]\\w*)\\s*:\\s*(['\"])((?:\\\\.|(?!\\2).)*)\\2", RegexOption.DOT_MATCHES_ALL)
    private val URL_KEY = Regex("^video_(alt_)?url\\d*$")
    private val HEIGHT = Regex("(\\d{3,4})\\s*p?", RegexOption.IGNORE_CASE)
    private val URL_HEIGHT = Regex("[_/.-](\\d{3,4})p?[_.]", RegexOption.IGNORE_CASE)
    // well-known browser checks: enough on their own
    private val STRONG_MARKERS = listOf(
        "bunny-shield", "bunny shield", "bunnyshield", "shield-templates", "cf-chl", "cf_chl",
        "challenge-platform", "just a moment", "checking your browser", "ddos-guard"
    )
    // generic words: only a blocked answer with a small body makes them a check
    private val WEAK_MARKERS = listOf("challenge", "captcha", "shield")
    private const val SMALL_BODY = 50_000
    private const val SCAN_CHARS = 100_000
    private val BLOCK_ERROR = Regex(
        "\\b(403|429|503)\\b|forbidden|too many requests|unable to download|blocked|cloudflare|challenge",
        RegexOption.IGNORE_CASE
    )
    private val BACK_LINK = Regex("\\b(prev|previous|first)\\b", RegexOption.IGNORE_CASE)
    const val PREVIEW_ONLY = "Only a preview clip found (no full video on this page)."
    private val GENERIC_ALT = setOf("", "image", "thumb", "thumbnail", "img", "preview", "photo", "picture")
    private val SKIP_PATH = Regex("/(login-required|members|signup|login)(/|$)", RegexOption.IGNORE_CASE)
    private val VIDEO_HREF = Regex("href=[\"'][^\"']*/videos?/\\d+", RegexOption.IGNORE_CASE)

    // ---- decoding ---------------------------------------------------------------------------------------

    private fun licenseToken(license: String): List<Int> {
        val digits = license.replace("$", "")
        val values = digits.map { it - '0' }
        val mod = digits.replace('0', '1')
        val center = mod.length / 2
        val front = BigInteger(mod.substring(0, center + 1))
        val back = BigInteger(mod.substring(center))
        val seed = front.subtract(back).abs().multiply(BigInteger.valueOf(4)).toString().take(center + 1)
        val token = ArrayList<Int>()
        for ((i, c) in seed.withIndex()) {
            for (off in 0 until 4) token += (values[i + off] + (c - '0')) % 10
        }
        return token
    }

    /** A plain link comes back unchanged; a `function/0/` link is unscrambled with the page's license code. */
    fun decodeUrl(videoUrl: String, licenseCode: String): String {
        if (!videoUrl.startsWith(PREFIX)) return videoUrl
        val rest = videoUrl.substring(PREFIX.length)
        val match = Regex("^([a-zA-Z][\\w+.-]*://[^/?#]*)([^?#]*)(.*)$", RegexOption.DOT_MATCHES_ALL).find(rest)
            ?: throw IllegalArgumentException("Unreadable video link.")
        val (head, path, tail) = match.destructured
        val token = licenseToken(licenseCode)
        val parts = path.split('/').toMutableList()
        require(parts.size > 3 && parts[3].length >= SHUFFLE && token.size >= SHUFFLE) { "Unreadable video link." }
        val h = parts[3].take(SHUFFLE)
        val idx = IntArray(SHUFFLE) { it }
        var acc = 0
        for (src in SHUFFLE - 1 downTo 0) {
            acc += token[src]
            val dest = (src + acc) % SHUFFLE
            val t = idx[src]; idx[src] = idx[dest]; idx[dest] = t
        }
        parts[3] = idx.joinToString("") { h[it].toString() } + parts[3].substring(SHUFFLE)
        return head + parts.joinToString("/") + tail
    }

    // ---- video pages ------------------------------------------------------------------------------------

    /** A page with flashvars (the player's `video_url`) is a video page, whatever the variable is called. */
    fun isVideoPage(html: String): Boolean = parseFlashvars(html).containsKey("video_url")

    private val PLAYER_CALL = Regex("kt_player\\s*\\(([^)]*)\\)")

    /** The player's settings object: named by the last `kt_player(...)` argument, else `flashvars`, else any object with `video_url`. */
    fun parseFlashvars(html: String): Map<String, String> {
        val names = ArrayList<String>()
        for (m in PLAYER_CALL.findAll(html)) {
            val last = m.groupValues[1].split(',').lastOrNull()?.trim().orEmpty()
            if (Regex("^[A-Za-z_$][\\w$]*$").matches(last)) names += last
        }
        names += "flashvars"
        for (name in names.distinct()) {
            val start = Regex("(?<![\\w$])" + Regex.escape(name) + "\\s*=\\s*\\{").find(html) ?: continue
            val found = parseObject(html, start.range.last + 1)
            if (found.containsKey("video_url")) return found
        }
        for (m in Regex("video_url\\s*:").findAll(html)) {
            val open = html.lastIndexOf('{', m.range.first)
            if (open < 0) continue
            val found = parseObject(html, open + 1)
            if (found.containsKey("video_url")) return found
        }
        return emptyMap()
    }

    private fun parseObject(html: String, begin: Int): Map<String, String> {
        var i = begin
        var quote: Char? = null
        while (i < html.length) {
            val c = html[i]
            if (quote != null) {
                if (c == '\\') i++ else if (c == quote) quote = null
            } else if (c == '\'' || c == '"') quote = c
            else if (c == '}') break
            i++
        }
        val body = html.substring(begin, minOf(i, html.length))
        return buildMap {
            for (m in PAIR.findAll(body)) {
                val value = m.groupValues[3].replace("\\/", "/").replace("\\'", "'").replace("\\\"", "\"")
                putIfAbsent(m.groupValues[1], value)
            }
        }
    }

    // ---- Astro "OpenPlayer" pages (the playlist site) -----------------------------------------------------------

    private val PLAYER_COMPONENT = Regex("OpenPlayer|VideoPlayer", RegexOption.IGNORE_CASE)

    /** Astro's serialized props: [0, v] is a value (objects hold tuples), [1, [...]] an array. */
    private fun astroValue(v: Any?): Any? = when {
        v == null || v === JSONObject.NULL -> null
        v is JSONArray -> {
            val t = v.opt(0)
            if (v.length() == 2 && t is Int) {
                val x = v.opt(1)
                when {
                    t == 1 && x is JSONArray -> List(x.length()) { astroValue(x.opt(it)) }
                    t == 0 && x is JSONObject -> astroValue(x)
                    x === JSONObject.NULL -> null
                    else -> x
                }
            } else List(v.length()) { astroValue(v.opt(it)) }
        }
        v is JSONObject -> v.keys().asSequence().associateWith { astroValue(v.opt(it)) }
        else -> v
    }

    /** The decoded props of every OpenPlayer/VideoPlayer astro-island (Jsoup has already unescaped the attribute). */
    fun openPlayerProps(html: String): List<Map<*, *>> {
        if (!html.contains("astro-island", ignoreCase = true)) return emptyList()
        return Jsoup.parse(html).select("astro-island[props]").mapNotNull { el ->
            if (!PLAYER_COMPONENT.containsMatchIn(el.attr("component-url") + " " + el.attr("opts"))) return@mapNotNull null
            runCatching { astroValue(JSONObject(el.attr("props"))) as? Map<*, *> }.getOrNull()
        }
    }

    private fun mediaUrl(raw: Any?, baseUrl: String?): String? {
        val text = (raw as? String)?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val abs = (baseUrl?.toHttpUrlOrNull()?.resolve(text)?.toString()) ?: text.takeIf { it.startsWith("http", true) } ?: return null
        return abs.takeIf { it.toHttpUrlOrNull() != null && !SniffFilter.isAdHost(it) }
    }

    private fun heightOf(label: String, url: String): Int? =
        HEIGHT.find(label)?.groupValues?.get(1)?.toIntOrNull()
            ?: URL_HEIGHT.find(url.substringBefore('?'))?.groupValues?.get(1)?.toIntOrNull()

    private fun sameSiteFirst(list: List<Variant>, baseUrl: String?): List<Variant> {
        if (baseUrl == null) return list
        val same = list.filter { SniffFilter.siteOf(it.url) == SniffFilter.siteOf(baseUrl) }
        return same.ifEmpty { list }
    }

    /** The qualities of an OpenPlayer page: props.sources, else props.initialSource. Never the ad (vast) link. Best first. */
    fun openPlayerSources(html: String, baseUrl: String? = null, withPreview: Boolean = false): List<Variant> {
        val found = LinkedHashMap<String, Int?>()
        for (props in openPlayerProps(html)) {
            fun add(src: Any?, label: Any?) {
                val url = mediaUrl(src, baseUrl) ?: return
                found.putIfAbsent(url, heightOf(label?.toString().orEmpty(), url))
            }
            fun addEntry(e: Any?) {
                when (e) {
                    is String -> add(e, "")
                    is Map<*, *> -> add(e["src"] ?: e["url"], e["name"] ?: e["label"] ?: e["quality"])
                }
            }
            (props["sources"] as? List<*>)?.forEach { addEntry(it) }
            if (found.isEmpty()) addEntry(props["initialSource"])
        }
        return sameSiteFirst(found.map { Variant(it.value, it.key) }.fullOnly(withPreview), baseUrl).sortedByDescending { it.height ?: 0 }
    }

    /** The title an OpenPlayer island carries, if any. */
    fun openPlayerTitle(html: String): String? =
        openPlayerProps(html).firstNotNullOfOrNull { p -> listOf("title", "videoTitle", "name").firstNotNullOfOrNull { (p[it] as? String)?.trim()?.takeIf(String::isNotEmpty) } }

    /** The page's live `<video id=videoplayer>` / `<source>` files from the page's own site. */
    fun videoTagSources(html: String, baseUrl: String?, withPreview: Boolean = false): List<Variant> {
        val doc = Jsoup.parse(html, baseUrl.orEmpty())
        val tags = doc.select("video[src], video source[src], source[src]").sortedByDescending { it.id() == "videoplayer" }
        val found = LinkedHashMap<String, Int?>()
        for (el in tags) {
            val url = (if (baseUrl != null) el.absUrl("src") else el.attr("src")).takeIf { it.isNotBlank() } ?: continue
            if (url.toHttpUrlOrNull() == null || SniffFilter.isAdHost(url)) continue
            if (baseUrl != null && SniffFilter.siteOf(url) != SniffFilter.siteOf(baseUrl)) continue
            if (!SniffFilter.isMediaUrl(url)) continue
            found.putIfAbsent(url, heightOf(el.attr("title").ifBlank { el.attr("label") }, url))
        }
        return found.map { Variant(it.value, it.key) }.fullOnly(withPreview).sortedByDescending { it.height ?: 0 }
    }

    /** Previews, trailers and thumbnails (judged by file name) are never a video to save; dropped unless [withPreview]. */
    private fun List<Variant>.fullOnly(withPreview: Boolean): List<Variant> =
        if (withPreview) this else filterNot { SniffFilter.isTeaser(it.url) }

    /** True when the page offers a preview clip but no full video. */
    fun onlyPreview(html: String, baseUrl: String?): Boolean =
        pageVariants(html, baseUrl).isEmpty() &&
            (variants(parseFlashvars(html), baseUrl, true).isNotEmpty() || openPlayerSources(html, baseUrl, true).isNotEmpty() ||
                videoTagSources(html, baseUrl, true).isNotEmpty())

    /** What a video page offers: flashvars first, then OpenPlayer props, then the `<video>` tag. */
    fun pageVariants(html: String, baseUrl: String?): List<Variant> {
        val flash = parseFlashvars(html)
        if (flash.isNotEmpty()) variants(flash, baseUrl).takeIf { it.isNotEmpty() }?.let { return it }
        openPlayerSources(html, baseUrl).takeIf { it.isNotEmpty() }?.let { return it }
        return videoTagSources(html, baseUrl)
    }

    /** Every quality the player offers, best first. Links are made absolute against [baseUrl]. */
    fun variants(flashvars: Map<String, String>, baseUrl: String? = null, withPreview: Boolean = false): List<Variant> {
        val license = flashvars["license_code"].orEmpty()
        val base = baseUrl?.toHttpUrlOrNull()
        val found = LinkedHashMap<String, Int?>()
        for ((key, raw) in flashvars) {
            if (!URL_KEY.matches(key) || raw.isBlank()) continue
            var url = runCatching { decodeUrl(raw.trim(), license) }.getOrNull() ?: continue
            if (url.startsWith("//")) url = "${base?.scheme ?: "https"}:$url"
            else if (!url.startsWith("http", ignoreCase = true)) url = base?.resolve(url)?.toString() ?: continue
            val text = flashvars["${key}_text"].orEmpty()
            val height = HEIGHT.find(text)?.groupValues?.get(1)?.toIntOrNull()
                ?: URL_HEIGHT.find(url.substringBefore('?'))?.groupValues?.get(1)?.toIntOrNull()
            found.putIfAbsent(url, height)
        }
        return found.map { Variant(it.value, it.key) }.fullOnly(withPreview).sortedByDescending { it.height ?: 0 }
    }

    /** The best variant not above [maxHeight] (null, or 0 and below, means no limit); else the smallest above. */
    fun pick(variants: List<Variant>, maxHeight: Int?): Variant? {
        if (variants.isEmpty()) return null
        if (maxHeight == null || maxHeight <= 0) return variants.first()
        val known = variants.filter { it.height != null }
        return known.filter { it.height!! <= maxHeight }.maxByOrNull { it.height!! }
            ?: known.minByOrNull { it.height!! }
            ?: variants.first()
    }

    // ---- listings ---------------------------------------------------------------------------------------

    /** /playlists/<id>/<slug> without the optional /xx locale, lower case; null for other paths. */
    private fun playlistKey(encodedPath: String): String? =
        PLAYLIST_PATH.find(encodedPath)?.groupValues?.get(1)?.lowercase(Locale.ROOT)?.replace(Regex("^/[a-z]{2}(?=/playlists/)"), "")

    /** The `video=<slug>` of a /playlists/<id>/<slug>/ address, else null. */
    fun playlistVideo(url: String): String? {
        val parsed = url.toHttpUrlOrNull() ?: return null
        if (!PLAYLIST_PATH.matches(parsed.encodedPath)) return null
        return parsed.queryParameter("video")?.trim()?.takeIf { it.isNotEmpty() }
    }

    /** Addresses certain enough to read before yt-dlp: /videos/<id>/ and playlist ?video= links. Slug-only paths wait for a yt-dlp failure. */
    fun isPrefetchUrl(url: String): Boolean {
        val path = url.toHttpUrlOrNull()?.encodedPath ?: return false
        return playlistVideo(url) != null || VIDEO_PATH.containsMatchIn(path)
    }

    fun isVideoUrl(url: String): Boolean {
        val path = url.toHttpUrlOrNull()?.encodedPath ?: return false
        if (playlistVideo(url) != null) return true
        if (VIDEO_PATH.containsMatchIn(path)) return true
        val slug = SLUG_VIDEO_PATH.find(path)?.groupValues?.get(2)?.lowercase() ?: return false
        return slug !in LISTING_WORDS && !slug.all(Char::isDigit) && !path.trimEnd('/').substringAfter("/$slug").startsWith("/page")
    }

    fun isListingUrl(url: String): Boolean {
        val path = url.toHttpUrlOrNull()?.encodedPath ?: return false
        return LISTING_PATH.containsMatchIn(path)
    }

    /** Video page links of a listing, in page order, once per video id. */
    fun videoLinks(html: String, baseUrl: String): List<Entry> {
        val base = baseUrl.toHttpUrlOrNull()
        val host = base?.host
        val listKey = base?.let { playlistKey(it.encodedPath) }
        val doc = Jsoup.parse(html, baseUrl)
        val seen = HashSet<String>()
        val out = ArrayList<Entry>()
        for (a in doc.select("a[href]")) {
            val link = a.absUrl("href").substringBefore('#').toHttpUrlOrNull() ?: continue
            if (link.host != host) continue
            val m = VIDEO_PATH.find(link.encodedPath)
            if (m == null) {
                val chosen = playlistVideo(link.toString())
                val samePlaylist = listKey != null && playlistKey(link.encodedPath) == listKey
                if (chosen == null || !samePlaylist || !seen.add("pl:$chosen")) continue
                val target = link.newBuilder().query(null).addQueryParameter("video", chosen).build()
                val slugTitle = chosen.replace(Regex("[-_]+"), " ").trim()
                val name = a.attr("title").trim()
                    .ifBlank { a.selectFirst(".card-title, .title, strong.title, [class*=_title_]")?.text().orEmpty().trim() }
                    .ifBlank { a.text().trim() }
                    .ifBlank { a.selectFirst("img")?.attr("alt").orEmpty().trim().takeUnless { it.lowercase(Locale.ROOT) in GENERIC_ALT }.orEmpty() }
                    .ifBlank { slugTitle }
                out += Entry(target.toString(), Categories.safeFileName(name.trim()))
                continue
            }
            if (!seen.add(m.groupValues[2])) continue
            val slug = link.pathSegments.filter { it.isNotEmpty() && !it.all(Char::isDigit) && it != "videos" && it != "video" }
                .lastOrNull()?.replace('-', ' ').orEmpty()
            val title = a.attr("title").trim()
                .ifBlank { a.selectFirst(".card-title, .title, strong.title, [class*=_title_]")?.text().orEmpty().trim() }
                .ifBlank { a.text().trim() }
                .ifBlank { a.selectFirst("img")?.attr("alt").orEmpty().trim().takeUnless { it.lowercase(Locale.ROOT) in GENERIC_ALT } .orEmpty() }
                .ifBlank { slug }.ifBlank { "Video ${m.groupValues[2]}" }
            out += Entry(link.toString(), Categories.safeFileName(title.trim()))
        }
        return out
    }

    /**
     * Next-page links: `rel=next` and `.next` links first, then KVS ajax blocks (`data-block-id`).
     * Ajax links asking for a page not after [current] (default: the page marked `.page-current`, else 1) are dropped.
     */
    fun pagers(html: String, baseUrl: String, current: Int? = null): List<Pager> {
        val doc = Jsoup.parse(html, baseUrl)
        val listing = baseUrl.toHttpUrlOrNull() ?: return emptyList()
        val out = ArrayList<Pager>()
        val plain = doc.select("a[rel~=next], link[rel~=next], .pagination a.next, .pagination .next a, li.next a, a.next")
        for (el in plain) {
            if (BACK_LINK.containsMatchIn(el.attr("rel") + " " + el.className())) continue  // forward only
            if (el.attr("data-block-id").isNotBlank()) continue
            val href = el.absUrl("href").substringBefore('#')
            val url = href.toHttpUrlOrNull() ?: continue
            if (url.host != listing.host || SKIP_PATH.containsMatchIn(url.encodedPath)) continue
            if (url.queryParameter("video") != null) continue  // a video of the playlist, not another page
            if (href.trim().lowercase(Locale.ROOT).startsWith("javascript:")) continue
            out += Pager(href, null)
        }
        val here = current ?: doc.selectFirst(".page-current, .pagination .active, .pagination .current")
            ?.text()?.trim()?.toIntOrNull() ?: 1
        val base = listing.newBuilder().apply {
            for (name in listing.queryParameterNames.toList()) {
                if (name == "mode" || name == "function" || name == "block_id" || name == "video" || name == "from" || name.startsWith("from_")) {
                    removeAllQueryParameters(name)
                }
            }
        }.build()
        for (el in doc.select("[data-action=ajax][data-block-id], [data-block-id][data-parameters]")) {
            val params = el.attr("data-parameters").split(';', '+').mapNotNull { part ->
                val at = part.indexOf(':')
                if (at <= 0) null else {
                    val v = part.substring(at + 1).trim()
                    part.substring(0, at).trim() to (v.takeIf { it.all(Char::isDigit) && it.isNotEmpty() }?.toBigIntegerOrNull()?.toString() ?: v)
                }
            }
            val page = params.firstOrNull { it.first == "from" || it.first.startsWith("from_") }?.second?.toIntOrNull()
            if (page == null || page <= here) continue
            val builder = base.newBuilder().apply {
                setQueryParameter("mode", "async")
                setQueryParameter("function", "get_block")
                setQueryParameter("block_id", el.attr("data-block-id"))
                for ((k, v) in params) setQueryParameter(k, v)
            }
            out += Pager(builder.build().toString(), page)
        }
        // "Go to page N" links (Astro/React pagers): forward only, other query parameters kept, the ?video= dropped
        val numbered = ArrayList<Pager>()
        for (el in doc.select("a[aria-label]")) {
            val n = Regex("^\\s*go to page\\s+(\\d+)\\s*$", RegexOption.IGNORE_CASE).find(el.attr("aria-label"))?.groupValues?.get(1)?.toIntOrNull() ?: continue
            if (n <= here) continue
            val url = el.absUrl("href").substringBefore('#').toHttpUrlOrNull() ?: continue
            if (url.host != listing.host || SKIP_PATH.containsMatchIn(url.encodedPath)) continue
            val fixed = url.newBuilder().removeAllQueryParameters("video").apply {
                if (url.queryParameter("page") != n.toString()) setQueryParameter("page", n.toString())
            }.build()
            numbered += Pager(fixed.toString(), n)
        }
        out += numbered.sortedBy { it.page }
        return out.distinctBy { it.url }
    }

    fun isChallenge(status: Int, html: String): Boolean {
        if ("flashvars" in html || "kt_player(" in html || VIDEO_HREF.containsMatchIn(html)) return false
        val head = html.take(SCAN_CHARS).lowercase(Locale.ROOT)
        if (STRONG_MARKERS.any { it in head }) return true
        // a bare 403/429 or the word "challenge" alone is not a browser check
        if (status !in setOf(403, 429, 503) || html.length >= SMALL_BODY) return false
        val tiny = html.replace(Regex("<[^>]+>"), "").trim().length < 400
        return WEAK_MARKERS.any { it in head } || ("<noscript" in head && tiny)
    }

    private val GENERIC_FAIL = Regex("\\[generic]|\\b403\\b", RegexOption.IGNORE_CASE)

    /** A yt-dlp failure of the generic extractor or a 403: worth reading the page itself for KVS flashvars. */
    fun wantsContentCheck(error: String?): Boolean = error != null && GENERIC_FAIL.containsMatchIn(error)

    /** Whether a yt-dlp failure reads like the site refusing us (so a seen browser check explains it). */
    fun looksBlocked(error: String?): Boolean = error != null && BLOCK_ERROR.containsMatchIn(error)

    // ---- network ----------------------------------------------------------------------------------------

    /** The cookie goes to the page's own host only, also across redirects. */
    internal fun scoped(client: OkHttpClient, start: String, cookie: String?): OkHttpClient {
        val first = start.toHttpUrlOrNull()
        if (cookie.isNullOrBlank() || first == null) return client
        return client.newBuilder().addNetworkInterceptor { chain ->
            val request = chain.request()
            val same = request.url.host == first.host && (request.url.isHttps || !first.isHttps)
            chain.proceed(if (same) request.newBuilder().header("Cookie", cookie).build() else request)
        }.build()
    }

    /** One page, with the browser's cookie and user agent; null when the request fails. */
    fun fetch(
        url: String,
        cookie: String?,
        userAgent: String?,
        client: OkHttpClient,
        referer: String? = null,
        maxBytes: Long = MAX_BYTES
    ): Page? {
        if (url.toHttpUrlOrNull() == null) return null
        val request = Request.Builder().url(url)
            .header("User-Agent", userAgent?.takeIf { it.isNotBlank() } ?: USER_AGENT)
            .header("Accept", "text/html,application/xhtml+xml,*/*;q=0.8")
            .apply { referer?.let { header("Referer", it) } }
            .build()
        return runCatching {
            scoped(client, url, cookie).newCall(request).execute().use { resp ->
                Page(resp.request.url.toString(), resp.code, resp.peekBody(maxBytes).string(), resp.headers("Set-Cookie"))
            }
        }.getOrNull()
    }

    /** The qualities of a video page. Throws [ChallengeException] on a bot check, else an error message. */
    fun resolve(pageUrl: String, cookie: String?, userAgent: String?, client: OkHttpClient): List<Variant> =
        resolveWithCookies(pageUrl, cookie, userAgent, client).variants

    /** Like [resolve], also returning the Set-Cookie headers the page fetch received (the MP4 request needs them). */
    fun resolveWithCookies(pageUrl: String, cookie: String?, userAgent: String?, client: OkHttpClient): Resolved {
        val page = fetch(pageUrl, cookie, userAgent, client) ?: throw NoVideoException("Could not load the page.")
        val list = pageVariants(page.html, page.url)
        if (list.isEmpty()) {
            if (isChallenge(page.status, page.html)) throw ChallengeException()
            if (onlyPreview(page.html, page.url)) throw NoVideoException(PREVIEW_ONLY)
            throw NoVideoException("No video found on this page.")
        }
        return Resolved(list, page.url, page.setCookies)
    }

    private fun cookiePairs(header: String?): List<Pair<String, String>> =
        header.orEmpty().split(';').mapNotNull { part ->
            val at = part.indexOf('=')
            if (at <= 0) null else part.substring(0, at).trim() to part.substring(at + 1).trim()
        }

    /**
     * The MP4 request's client: every request (also after a redirect to the storage host) gets the cookies the
     * browser holds for that very URL ([cookieFor]) plus the page fetch's Set-Cookie headers that apply to it.
     */
    fun withSession(client: OkHttpClient, pageUrl: String, setCookies: List<String>, cookieFor: (String) -> String?): OkHttpClient {
        val page = pageUrl.toHttpUrlOrNull()
        val received = if (page == null) emptyList() else setCookies.mapNotNull { okhttp3.Cookie.parse(page, it) }
        return client.newBuilder().addNetworkInterceptor { chain ->
            val request = chain.request()
            val merged = LinkedHashMap<String, String>()
            for ((k, v) in cookiePairs(runCatching { cookieFor(request.url.toString()) }.getOrNull())) merged[k] = v
            for (c in received) if (c.matches(request.url)) merged[c.name] = c.value
            chain.proceed(
                if (merged.isEmpty()) request
                else request.newBuilder().header("Cookie", merged.entries.joinToString("; ") { "${it.key}=${it.value}" }).build()
            )
        }.build()
    }

    /**
     * Video pages of a listing, following the pager (at most [MAX_PAGES] pages and [limit] videos).
     * [first] is the already fetched first page. A failure after the first page keeps what was found.
     */
    fun listListing(
        url: String, limit: Int, cookie: String?, userAgent: String?, client: OkHttpClient,
        first: Page? = null, pause: () -> Unit = { Thread.sleep(300) }
    ): List<Entry> {
        val found = LinkedHashMap<String, Entry>()
        val visited = HashSet<String>()
        var page = first ?: fetch(url, cookie, userAgent, client) ?: return emptyList()
        visited += url
        visited += page.url
        var number = 1
        for (round in 1..MAX_PAGES) {
            val before = found.size
            for (e in videoLinks(page.html, url)) {
                if (found.size >= limit) break
                found.putIfAbsent(e.url, e)
            }
            if (found.size >= limit || found.size == before) break
            val next = pagers(page.html, url, number).filter { it.url !in visited }.let { all ->
                all.firstOrNull { it.page == null } ?: all.filter { (it.page ?: 0) > number }.minByOrNull { it.page!! }
            } ?: break
            visited += next.url
            number = next.page ?: (number + 1)
            pause()
            page = fetch(next.url, cookie, userAgent, client, referer = url) ?: break
        }
        return found.values.toList()
    }
}
