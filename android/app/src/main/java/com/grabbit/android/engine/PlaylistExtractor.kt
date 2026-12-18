package com.grabbit.android.engine

import com.grabbit.android.GrabbitApp
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Categories
import com.grabbit.android.data.model.JobKind
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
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

    private val VIDEO_PATH_REGEX = Regex(
        "^(/[a-z]{2})?/(videos?|watch|v|view_video(\\.php)?|hd-porn|clips?|movies?)(?=[-/_.?]).*(\\d|[a-z][A-Z])",
        RegexOption.IGNORE_CASE
    )
    private val MEDIA_SUFFIXES = setOf("mp4", "m4v", "webm", "mkv", "mov", "ogv", "mp3", "m4a", "aac", "ogg", "opus", "flac", "wav")
    private val MANIFEST_SUFFIXES = setOf("m3u8", "mpd")

    suspend fun extract(
        url: String,
        limit: Int,
        existingUrls: Set<String>,
        httpClient: OkHttpClient,
        cookies: String? = null
    ): PlaylistResult = withContext(Dispatchers.IO) {
        val ytResult = runCatching {
            GrabbitApp.instance.awaitEngine()
            extractWithYtDlp(url, limit, existingUrls, BrowserSession.cookieFile(url, cookies))
        }
        if (ytResult.isSuccess) {
            return@withContext ytResult.getOrThrow()
        }
        // Fallback to page-link scanning when yt-dlp cannot list the page
        val fallback = extractPageLinks(url, limit, existingUrls, withCookies(httpClient, url, cookies))
        if (fallback.entries.isNotEmpty()) {
            return@withContext fallback
        }
        throw ytResult.exceptionOrNull()
            ?: IllegalStateException("No playlist or videos found on this page.")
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

        if (isSingle) {
            val entryUrl = root.optString("webpage_url").ifBlank { url }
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
            for (item in flatten(root)) {
                if (num >= limit) break
                if (item.optBoolean("_has_drm", false)) continue
                val entryUrl = entryAddress(item) ?: continue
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
    private fun flatten(data: JSONObject): List<JSONObject> {
        val arr = data.optJSONArray("entries") ?: return emptyList()
        val out = mutableListOf<JSONObject>()
        for (i in 0 until arr.length()) {
            val item = arr.optJSONObject(i) ?: continue
            if (item.optString("_type") == "playlist") out += flatten(item) else out += item
        }
        return out
    }

    /** The address to download for one flat entry, or null when it has none. */
    private fun entryAddress(item: JSONObject): String? {
        val type = item.optString("_type")
        val candidate = if (type == "url" || type == "url_transparent") {
            item.optString("url")
        } else {
            item.optString("webpage_url").ifBlank { item.optString("url") }
        }
        return candidate.takeIf { it.startsWith("http") }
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

            for (a in doc.select("a[href]")) {
                if (found.size >= limit) break
                val absUrl = a.absUrl("href").substringBefore('#')
                if (!absUrl.startsWith("http") || absUrl == nextUrl) continue
                val uri = runCatching { URI(absUrl) }.getOrNull() ?: continue
                if (baseHost != null && uri.host?.lowercase(Locale.ROOT) != baseHost) continue

                val hasImg = a.selectFirst("img") != null
                val pathAndQuery = (uri.rawPath ?: "") + (uri.rawQuery?.let { "?$it" } ?: "")
                val ext = (uri.rawPath ?: "").substringAfterLast('.', "").lowercase(Locale.ROOT)
                val isVideoLink = (hasImg && VIDEO_PATH_REGEX.containsMatchIn(pathAndQuery)) ||
                    ext in MEDIA_SUFFIXES ||
                    ext in MANIFEST_SUFFIXES

                if (isVideoLink) {
                    val label = a.attr("title").ifBlank { a.text() }
                        .ifBlank { a.selectFirst("img")?.attr("alt").orEmpty() }
                        .ifBlank { uri.rawPath?.substringAfterLast('/') ?: "Video" }
                    found.putIfAbsent(absUrl, Categories.safeFileName(label))
                }
            }

            val nextLink = doc.selectFirst("a[rel~=next], link[rel~=next]")?.absUrl("href")
            nextUrl = nextLink?.takeIf { it.startsWith("http") }
        }

        val entries = found.entries.mapIndexed { idx, (videoUrl, title) ->
            PlaylistEntry(
                number = idx + 1,
                url = videoUrl,
                title = title,
                durationSec = null,
                ext = "mp4",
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

    private fun inferKind(url: String): JobKind {
        val ext = url.substringBefore('?').substringBefore('#').substringAfterLast('.', "").lowercase()
        return when {
            ext in MANIFEST_SUFFIXES -> JobKind.STREAM
            ext in MEDIA_SUFFIXES -> JobKind.FILE
            else -> JobKind.YTDLP
        }
    }
}
