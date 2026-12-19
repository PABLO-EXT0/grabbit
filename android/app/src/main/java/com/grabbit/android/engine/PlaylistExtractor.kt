package com.grabbit.android.engine

import com.grabbit.android.GrabbitApp
import com.grabbit.android.core.BrowserSession
import android.webkit.WebSettings
import com.grabbit.android.core.Categories
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.data.model.JobKind
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import org.jsoup.Jsoup
import java.io.File
import java.net.URI
import java.util.Locale

data class PlaylistEntry(
    val number: Int,
    val url: String,
    val title: String,
    val durationSec: Long?,
    val ext: String,
    val kind: JobKind,
    val alreadyDownloaded: Boolean
)

data class PlaylistResult(
    val title: String,
    val entries: List<PlaylistEntry>,
    val single: Boolean,
    val guessed: Boolean,
    val note: String = ""
)

/**
 * Port of grabbit/core/playlist.py + grabbit/core/pagelinks.py:
 * 1) Uses yt-dlp --flat-playlist -J for playlists, channels, profiles, and single videos.
 * 2) Falls back to HTML thumbnail+anchor link scanning (pagelinks) when yt-dlp cannot list a page.
 */
object PlaylistExtractor {
    private const val PREFETCH_BYTES = 2_000_000L


    private val VIDEO_PATH_REGEX = Regex(
        "^(/[a-z]{2})?/(videos?|watch|v|view_video(\\.php)?|hd-porn|clips?|movies?)(?=[-/_.?]).*(\\d|[a-z][A-Z])",
        RegexOption.IGNORE_CASE
    )
    private val MEDIA_SUFFIXES = setOf("mp4", "m4v", "webm", "mkv", "mov", "ogv", "mp3", "m4a", "aac", "ogg", "opus", "flac", "wav")
    private val MANIFEST_SUFFIXES = setOf("m3u8", "mpd")
    private class ProtectedPlaylist : IllegalStateException("Protected (DRM) content can't be downloaded.")

    suspend fun extract(
        url: String,
        limit: Int,
        existingUrls: Set<String>,
        httpClient: OkHttpClient,
        cookies: String? = null,
        userAgent: String? = null
    ): PlaylistResult = withContext(Dispatchers.IO) {
        var blocked = false
        try {
            extractKvs(url, limit, existingUrls, httpClient, cookies, userAgent)?.let { return@withContext it }
        } catch (e: KvsResolver.ChallengeException) {
            blocked = true  // yt-dlp may still get through; if not, say why
        }
        val ytResult = runCatching {
            GrabbitApp.instance.awaitEngine()
            extractWithYtDlp(url, limit, existingUrls, BrowserSession.cookieFile(url, cookies))
        }
        if (ytResult.isSuccess) {
            return@withContext ytResult.getOrThrow()
        }
        val failure = ytResult.exceptionOrNull()
        if (failure is CancellationException || failure is ProtectedPlaylist) throw failure
        // Don't try another route for protected media.
        if (failure?.message?.contains("DRM", ignoreCase = true) == true) throw failure
        // The generic extractor or a 403: the page itself may be a KVS video, or a browser check we should name.
        if (KvsResolver.wantsContentCheck(failure?.message)) {
            kvsByContent(url, existingUrls, httpClient, cookies, userAgent)?.let { return@withContext it }
        }
        val fallback = extractPageLinks(url, limit, existingUrls, withCookies(httpClient, url, cookies))
        if (fallback.entries.isNotEmpty()) {
            return@withContext fallback
        }
        // yt-dlp's own message (sign-in, DRM, unsupported) stays unless it reads like being blocked
        sheetBlockMessage(url, blocked, failure?.message)?.let { throw IllegalStateException(it) }
        throw ytResult.exceptionOrNull()
            ?: IllegalStateException("No playlist or videos found on this page.")
    }

    /**
     * The sheet's own message instead of yt-dlp's, or null to keep yt-dlp's. [blocked]: the pre-fetch met a browser
     * check. A KVS-shaped address that was blocked, or that yt-dlp calls "Unsupported URL" (what it says when a
     * check hides the page), points the user to the Browser tab, where "Download all videos" runs in the loaded page.
     */
    internal fun sheetBlockMessage(url: String, blocked: Boolean, ytError: String?): String? {
        val shaped = KvsResolver.isListingUrl(url) || KvsResolver.isVideoUrl(url)
        val unsupported = ytError?.contains("Unsupported URL", ignoreCase = true) == true
        if (shaped && (blocked || (unsupported && KvsResolver.isListingUrl(url)))) return KvsResolver.PLAYLIST_CHALLENGE
        if (blocked && KvsResolver.looksBlocked(ytError)) return KvsResolver.CHALLENGE
        return null
    }

    /**
     * Kernel Video Sharing sites: the page is read with the in-app browser's cookies and user agent, since a
     * bot check there is already passed. Null means "not KVS" (or the page could not be read): yt-dlp goes next.
     */
    internal fun extractKvs(
        url: String,
        limit: Int,
        existingUrls: Set<String>,
        httpClient: OkHttpClient,
        cookies: String?,
        userAgent: String?,
        pause: () -> Unit = { Thread.sleep(300) }
    ): PlaylistResult? {
        if (url.toHttpUrlOrNull() == null) return null
        val ua = userAgent ?: runCatching { WebSettings.getDefaultUserAgent(GrabbitApp.instance) }.getOrNull()
        // only addresses shaped like a KVS video or list are read ahead, and cheaply
        if (!KvsResolver.isVideoUrl(url) && !KvsResolver.isListingUrl(url)) return null
        val page = KvsResolver.fetch(url, cookies, ua, httpClient, maxBytes = PREFETCH_BYTES) ?: return null
        val title = Jsoup.parse(page.html).title()
        val flashvars = KvsResolver.parseFlashvars(page.html)
        if (flashvars.isNotEmpty() && KvsResolver.isVideoPage(page.html)) return singleKvs(url, page.html, title, existingUrls)
        // OpenPlayer (Astro) page of one video: /videos/<slug>/ or a playlist ?video=<slug> address
        if (KvsResolver.isVideoUrl(url) && KvsResolver.openPlayerSources(page.html, page.url).isNotEmpty()) {
            return singleKvs(url, page.html, title, existingUrls)
        }
        val links = KvsResolver.videoLinks(page.html, page.url)
        val looksLikeKvs = links.isNotEmpty() && !KvsResolver.isVideoUrl(url) && (
            KvsResolver.isListingUrl(url) || KvsResolver.pagers(page.html, page.url).any { it.page != null } ||
                Jsoup.parse(page.html).select("meta[name=generator]").attr("content").contains("KVS", true)
            )
        if (looksLikeKvs) {
            val listed = KvsResolver.listListing(url, limit, cookies, ua, httpClient, first = page, pause = pause)
            return PlaylistResult(
                title = Categories.safeFileName(title.ifBlank { URI(url).host ?: "Playlist" }, "Playlist"),
                entries = listed.mapIndexed { i, e ->
                    PlaylistEntry(i + 1, e.url, e.title, null, "mp4", JobKind.YTDLP, e.url in existingUrls)
                },
                single = false,
                guessed = false
            )
        }
        if (links.isEmpty() && flashvars.isEmpty() && KvsResolver.isVideoUrl(url) &&
            KvsResolver.isChallenge(page.status, page.html)
        ) throw KvsResolver.ChallengeException()
        if (links.isEmpty() && KvsResolver.isListingUrl(url) && KvsResolver.isChallenge(page.status, page.html)) {
            throw KvsResolver.ChallengeException()
        }
        return null
    }

    private fun singleKvs(url: String, html: String, title: String, existingUrls: Set<String>): PlaylistResult {
        val name = KvsResolver.parseFlashvars(html)["video_title"]?.takeIf { it.isNotBlank() }
            ?: KvsResolver.openPlayerTitle(html) ?: title.ifBlank { "Video" }
        val safe = Categories.safeFileName(name, "Video")
        return PlaylistResult(
            title = safe,
            entries = listOf(PlaylistEntry(1, url, safe, null, "mp4", JobKind.YTDLP, url in existingUrls)),
            single = true,
            guessed = false
        )
    }

    /** After yt-dlp failed: a page with KVS flashvars is a video (the engine reads it the same way); a browser check is named. */
    internal fun kvsByContent(
        url: String,
        existingUrls: Set<String>,
        httpClient: OkHttpClient,
        cookies: String?,
        userAgent: String?
    ): PlaylistResult? {
        if (url.toHttpUrlOrNull() == null) return null
        val ua = userAgent ?: runCatching { WebSettings.getDefaultUserAgent(GrabbitApp.instance) }.getOrNull()
        val page = KvsResolver.fetch(url, cookies, ua, httpClient, maxBytes = PREFETCH_BYTES) ?: return null
        if (KvsResolver.isVideoPage(page.html)) return singleKvs(url, page.html, Jsoup.parse(page.html).title(), existingUrls)
        if (KvsResolver.isChallenge(page.status, page.html)) throw IllegalStateException(KvsResolver.CHALLENGE)
        return null
    }

    private fun extractWithYtDlp(
        url: String,
        limit: Int,
        existingUrls: Set<String>,
        cookieText: String?
    ): PlaylistResult {
        val cookieFile = cookieText?.let { text ->
            File.createTempFile("cookies_list", ".txt", GrabbitApp.instance.noBackupFilesDir).apply { writeText(text) }
        }
        val request = YoutubeDLRequest(url).apply {
            addOption("--flat-playlist")
            addOption("--dump-single-json")
            addOption("--no-warnings")
            addOption("--playlist-end", limit.toString())
            if (cookieFile != null) addOption("--cookies", cookieFile.absolutePath)
        }
        YtDlpEngine.addJsRuntime(request, GrabbitApp.instance.applicationInfo.nativeLibraryDir)
        val response = try {
            YoutubeDL.getInstance().execute(request)
        } finally {
            cookieFile?.delete()
        }
        return parseMetadata(response.out, url, limit, existingUrls)
    }

    /**
     * Reads `yt-dlp --flat-playlist -J` output. Mirrors grabbit/core/playlist.py: playlists nested
     * in a playlist are flattened, `url`/`url_transparent` entries use their own address, and
     * DRM-only entries are skipped.
     */
    internal fun parseMetadata(
        out: String,
        url: String,
        limit: Int,
        existingUrls: Set<String>
    ): PlaylistResult {
        val text = out.trim()
        if (text.isBlank()) {
            throw IllegalStateException("yt-dlp returned empty metadata.")
        }
        val root = JSONObject(text)
        val isSingle = root.optString("_type") != "playlist"
        val entries = mutableListOf<PlaylistEntry>()
        var protected = false

        if (isSingle) {
            if (isProtected(root)) throw ProtectedPlaylist()
            val entryUrl = webAddress(root.optString("webpage_url")) ?: url
            val title = root.optString("title").ifBlank { "Video" }
            val duration = root.optLong("duration", -1L).takeIf { it >= 0 }
            val ext = root.optString("ext").ifBlank { "mp4" }
            entries += PlaylistEntry(
                number = 1,
                url = entryUrl,
                title = Categories.safeFileName(title),
                durationSec = duration,
                ext = ext,
                kind = inferKind(entryUrl),
                alreadyDownloaded = entryUrl in existingUrls
            )
        } else {
            var num = 0
            for ((item, pages) in flatten(root, setOf(url))) {
                if (num >= limit) break
                if (isProtected(item)) {
                    protected = true
                    continue
                }
                val entryUrl = entryAddress(item, pages) ?: continue
                num++
                val title = item.optString("title").ifBlank { "Video $num" }
                val duration = item.optLong("duration", -1L).takeIf { it >= 0 }
                val ext = item.optString("ext").ifBlank { "mp4" }
                entries += PlaylistEntry(
                    number = num,
                    url = entryUrl,
                    title = Categories.safeFileName(title),
                    durationSec = duration,
                    ext = ext,
                    kind = inferKind(entryUrl),
                    alreadyDownloaded = entryUrl in existingUrls
                )
            }
        }

        if (entries.isEmpty()) {
            if (protected) throw ProtectedPlaylist()
            throw IllegalStateException("No downloadable videos found on this page.")
        }

        val playlistTitle = root.optString("title")
            .ifBlank { URI(url).host ?: "Playlist" }
        return PlaylistResult(
            title = Categories.safeFileName(playlistTitle, "Playlist"),
            entries = entries,
            single = isSingle,
            guessed = false
        )
    }

    /** Every entry of a playlist, and of the playlists inside it (channels list tabs as playlists). */
    private fun flatten(
        data: JSONObject, parents: Set<String>
    ): Sequence<Pair<JSONObject, Set<String>>> = sequence {
        val pages = parents + listOfNotNull(webAddress(data.optString("webpage_url")))
        val arr = data.optJSONArray("entries") ?: return@sequence
        for (i in 0 until arr.length()) {
            val item = arr.optJSONObject(i) ?: continue
            if (item.optString("_type") == "playlist") yieldAll(flatten(item, pages))
            else yield(item to pages)
        }
    }

    private fun isProtected(item: JSONObject): Boolean {
        if (item.optBoolean("_has_drm", false) || item.optBoolean("has_drm", false)) return true
        val formats = item.optJSONArray("formats") ?: return false
        val known = (0 until formats.length()).mapNotNull { formats.optJSONObject(it) }
        return known.isNotEmpty() && known.all { it.optBoolean("has_drm", false) }
    }

    private fun webAddress(value: String): String? =
        value.takeIf { it.toHttpUrlOrNull() != null }

    /** Do not queue the listing URL as if it were the address of each video. */
    private fun entryAddress(item: JSONObject, pages: Set<String>): String? {
        val type = item.optString("_type")
        val page = webAddress(item.optString("webpage_url"))?.takeUnless { it in pages }
        val url = webAddress(item.optString("url"))?.takeUnless { it in pages }
        if (type == "url" || type == "url_transparent") return url ?: page
        if (page != null) return page
        // A selected URL can be just the video or audio half of a split format.
        if (item.optJSONArray("requested_formats")?.length()?.let { it > 1 } == true) return null
        val formats = item.optJSONArray("formats") ?: return url
        for (i in formats.length() - 1 downTo 0) {
            val format = formats.optJSONObject(i) ?: continue
            if (format.optBoolean("has_drm", false)) continue
            val manifest = webAddress(format.optString("manifest_url"))
            if (manifest != null && mediaSuffix(manifest) in MANIFEST_SUFFIXES) return manifest
            val address = webAddress(format.optString("url"))?.takeUnless { it in pages } ?: continue
            val suffix = mediaSuffix(address)
            if (suffix in MANIFEST_SUFFIXES ||
                (suffix in MEDIA_SUFFIXES && format.optString("vcodec") != "none" &&
                    format.optString("acodec") != "none")) return address
        }
        return null
    }

    /** A network interceptor sees every redirect hop, so the cookies never travel to another host. */
    internal fun withCookies(client: OkHttpClient, url: String, cookies: String?): OkHttpClient {
        val start = url.toHttpUrlOrNull()
        if (cookies.isNullOrBlank() || start == null) return client
        return client.newBuilder().addNetworkInterceptor { chain ->
            val request = chain.request()
            val same = request.url.host == start.host && (request.url.isHttps || !start.isHttps)
            chain.proceed(if (same) request.newBuilder().header("Cookie", cookies).build() else request)
        }.build()
    }

    private fun extractPageLinks(
        startUrl: String,
        limit: Int,
        existingUrls: Set<String>,
        httpClient: OkHttpClient
    ): PlaylistResult {
        val baseHost = runCatching { URI(startUrl).host?.lowercase(Locale.ROOT) }.getOrNull()
        val found = linkedMapOf<String, String>() // url -> title
        var pageTitle = ""
        var nextUrl: String? = startUrl
        val visited = mutableSetOf<String>()
        var pagesRead = 0

        while (nextUrl != null && pagesRead < 25 && found.size < limit) {
            if (!visited.add(nextUrl)) break
            pagesRead++
            val req = Request.Builder()
                .url(nextUrl)
                .header("User-Agent", "Mozilla/5.0 (Linux; Android 14) Grabbit/0.2")
                .build()
            val html = runCatching {
                httpClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) return@use null
                    resp.body?.string()
                }
            }.getOrNull() ?: break

            val doc = Jsoup.parse(html, nextUrl)
            if (pageTitle.isBlank()) pageTitle = doc.title()

            for (a in doc.select("a[href], video, audio")) {
                if (found.size >= limit) break
                val anchor = a.normalName() == "a"
                val absUrl = (if (anchor) a.absUrl("href") else {
                    sequenceOf(a.absUrl("src")).plus(a.select("source[src]").asSequence().map { it.absUrl("src") })
                        .firstOrNull { isDirect(it) }.orEmpty()
                }).substringBefore('#')
                if (webAddress(absUrl) == null || absUrl == nextUrl) continue
                val uri = runCatching { URI(absUrl) }.getOrNull() ?: continue
                if (baseHost != null && uri.host?.lowercase(Locale.ROOT) != baseHost) continue

                val hasImg = a.selectFirst("img") != null
                val pathAndQuery = (uri.rawPath ?: "") + (uri.rawQuery?.let { "?$it" } ?: "")
                val isVideoLink = isDirect(absUrl) ||
                    (anchor && hasImg && VIDEO_PATH_REGEX.containsMatchIn(pathAndQuery))

                if (isVideoLink) {
                    val label = a.attr("title").ifBlank { a.text() }
                        .ifBlank { a.selectFirst("img")?.attr("alt").orEmpty() }
                        .ifBlank { uri.rawPath?.substringAfterLast('/') ?: "Video" }
                    found.putIfAbsent(absUrl, Categories.safeFileName(label))
                }
            }

            val nextLink = doc.selectFirst("a[rel~=next], link[rel~=next]")?.absUrl("href")
            nextUrl = nextLink?.takeIf { webAddress(it) != null && it.toHttpUrlOrNull()?.host == baseHost }
        }

        val entries = found.entries.mapIndexed { idx, (videoUrl, title) ->
            PlaylistEntry(
                number = idx + 1,
                url = videoUrl,
                title = title,
                durationSec = null,
                ext = mediaSuffix(videoUrl).takeIf { it in MEDIA_SUFFIXES } ?: "mp4",
                kind = inferKind(videoUrl),
                alreadyDownloaded = videoUrl in existingUrls
            )
        }

        return PlaylistResult(
            title = Categories.safeFileName(pageTitle.ifBlank { baseHost ?: "Playlist" }, "Playlist"),
            entries = entries,
            single = false,
            guessed = true,
            note = "Read from page links (yt-dlp could not list this page). Check your selection."
        )
    }

    private fun mediaSuffix(url: String): String =
        url.toHttpUrlOrNull()?.encodedPath.orEmpty().substringAfterLast('.', "").lowercase(Locale.ROOT)

    private fun isDirect(url: String): Boolean {
        val suffix = mediaSuffix(url)
        return suffix in MEDIA_SUFFIXES || suffix in MANIFEST_SUFFIXES
    }

    private fun inferKind(url: String): JobKind {
        val ext = mediaSuffix(url)
        return when {
            ext in MANIFEST_SUFFIXES -> JobKind.STREAM
            ext in MEDIA_SUFFIXES -> JobKind.FILE
            else -> JobKind.YTDLP
        }
    }
}
