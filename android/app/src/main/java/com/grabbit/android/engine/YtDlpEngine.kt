package com.grabbit.android.engine

import com.grabbit.android.core.Pacing
import com.grabbit.android.core.HostPacer
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import android.content.Context
import android.webkit.WebSettings
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Cookies
import com.grabbit.android.core.FacebookResolver
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.Quality
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.service.DownloadManager
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import okhttp3.Call
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

object YtDlpEngine {

    const val SIGN_IN = "The site wants proof that you are not a robot. Open the video in Grabbit's " +
        "Browser tab, sign in there, and start the download from that page: Grabbit then uses " +
        "that sign-in for this site only (or import a cookies.txt in Settings > Sign-in cookies). " +
        "YouTube can restrict an account that is used for downloading."

    fun processId(jobId: Long): String = "grabbit_job_$jobId"

    /**
     * Runs the blocking [block] and, once this coroutine is cancelled, calls [kill] until it has returned: a kill
     * sent before the process or request exists does nothing, so one is not enough. [block] can ask whether it was
     * stopped, and its result is returned if it finished anyway.
     */
    internal suspend fun <T> stoppable(kill: () -> Unit, block: (stopped: () -> Boolean) -> T): T {
        val caller = currentCoroutineContext()
        val watcher = CoroutineScope(Dispatchers.Default).launch {
            while (true) {
                if (!caller.isActive) kill()
                delay(100)
            }
        }
        return try {
            block { !caller.isActive }
        } finally {
            watcher.cancel()
        }
    }

    private fun stopIf(stopped: () -> Boolean) {
        if (stopped()) throw CancellationException("Stopped")
    }

    /** Returns the saved path and its size in bytes. */
    fun download(
        context: Context,
        job: DownloadJob,
        stopped: () -> Boolean = { false },
        onProgress: (progress: Float, etaSeconds: Long, line: String) -> Unit
    ): Pair<String, Long> {
        StorageHelper.requireDownloadsAccess(context)
        val resolved = resolveShareLink(job)
        stopIf(stopped)
        var challenged = false
        var triedKvs = false
        try {
            triedKvs = KvsResolver.isPrefetchUrl(resolved.url) && resolved.maxHeight != Quality.AUDIO
            downloadKvs(context, resolved, stopped, onProgress)?.let { return it }
        } catch (e: KvsResolver.ChallengeException) {
            challenged = true  // not necessarily KVS: yt-dlp goes first
        }
        try {
            return downloadResolved(context, resolved, stopped, onProgress)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // The generic extractor or a 403 on a page whose address says nothing: read the page we have loaded
            // (cookies, user agent of the in-app browser) and look for a KVS player or a browser check.
            if (!triedKvs && KvsResolver.wantsContentCheck(e.message) && resolved.maxHeight != Quality.AUDIO) {
                downloadKvs(context, resolved, stopped, onProgress, byContent = true)?.let { return it }
            }
            // yt-dlp's own error stays unless it reads like being blocked
            if (challenged && KvsResolver.looksBlocked(e.message)) throw KvsResolver.ChallengeException()
            throw e
        }
    }

    private val directCalls = ConcurrentHashMap<Long, Call>()

    /**
     * A KVS video page: the MP4 link is read with the in-app browser's cookies and user agent and fetched
     * directly, with the page as Referer (hotlink protection). Null when the page is not a KVS video.
     */
    private fun downloadKvs(
        context: Context,
        job: DownloadJob,
        stopped: () -> Boolean,
        onProgress: (progress: Float, etaSeconds: Long, line: String) -> Unit,
        byContent: Boolean = false
    ): Pair<String, Long>? {
        if ((!byContent && !KvsResolver.isPrefetchUrl(job.url)) || job.maxHeight == Quality.AUDIO) return null
        val headers = parseHeaders(job.headersJson)
        val fromBrowser = BrowserSession.HEADER in headers
        val ua = headers["User-Agent"] ?: runCatching { WebSettings.getDefaultUserAgent(context) }.getOrNull()
        val pageCookie = Cookies.forUrl(job.url, useWebView = fromBrowser)
        val client = OkHttpClient.Builder().connectTimeout(15, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()
        val resolved = try {
            KvsResolver.resolveWithCookies(job.url, pageCookie, ua, client)
        } catch (e: KvsResolver.NoVideoException) {
            return null
        }
        val variant = KvsResolver.pick(resolved.variants, job.maxHeight) ?: return null

        val workDir = workDir(context, job.id)
        workDir.deleteRecursively()
        workDir.mkdirs()
        val file = File(workDir, "download.mp4")
        val request = Request.Builder().url(variant.url)
            .header("Referer", job.url)
            .header("Accept-Encoding", "identity")
            .header("Range", "bytes=0-")
            .get()
            .apply { ua?.let { header("User-Agent", it) } }
            .build()
        // Cookies of the page host and of the storage host (re-read per redirect hop), plus the page's Set-Cookie.
        val session = KvsResolver.withSession(client, resolved.pageUrl, resolved.setCookies) { u ->
            Cookies.forUrl(u, useWebView = fromBrowser)
        }
        stopIf(stopped)
        val call = session.newCall(request)
        directCalls[job.id] = call
        try {
            call.execute().use { resp ->
                // "HTTP Error 410" is what retryDeadLinks looks for: the next try signs a new link.
                if (!resp.isSuccessful) throw IllegalStateException("HTTP Error ${resp.code}")
                val body = resp.body ?: throw IllegalStateException("The server sent an empty file.")
                check(!(body.contentType()?.subtype == "html")) {
                    Cookies.withSignInHint("The server sent a web page instead of the video (expired link, or the site needs a sign-in).", job.url)
                }
                val total = body.contentLength()
                var done = 0L
                var lastReport = 0L
                val started = System.currentTimeMillis()
                file.outputStream().use { out ->
                    val buffer = ByteArray(64 * 1024)
                    body.byteStream().use { input ->
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            out.write(buffer, 0, n)
                            SpeedLimit.shared.acquireBlocking(n.toLong())
                            done += n
                            val now = System.currentTimeMillis()
                            if (total > 0 && now - lastReport >= 500) {
                                lastReport = now
                                val speed = done * 1000 / maxOf(1L, now - started)
                                val eta = (total - done) / maxOf(1L, speed)
                                onProgress(
                                    done * 100f / total, eta,
                                    "[download] %.1f%% of %.2fMiB at %.2fMiB/s".format(
                                        done * 100.0 / total, total / 1048576.0, speed / 1048576.0
                                    )
                                )
                            }
                        }
                    }
                }
                check(total < 0 || done == total) { "The download was cut off." }
            }
        } finally {
            directCalls.remove(job.id)
        }
        check(file.length() > 0) { "The server sent an empty file." }

        val slug = job.url.toHttpUrlOrNull()?.pathSegments?.lastOrNull { it.isNotEmpty() && !it.all(Char::isDigit) }
        val named = File(workDir, Categories.withExtension(chosenTitle(job) ?: slug ?: "video", "mp4"))
        val finished = if (file.renameTo(named)) named else file
        val size = finished.length()
        stopIf(stopped)
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exported = StorageHelper.exportToDownloads(
            context = context, sourceFile = finished, subFolder = subFolder, categorize = job.categorize
        )
        workDir.deleteRecursively()
        return exported to size
    }

    private fun downloadResolved(
        context: Context,
        job: DownloadJob,
        stopped: () -> Boolean,
        onProgress: (progress: Float, etaSeconds: Long, line: String) -> Unit
    ): Pair<String, Long> {
        val workDir = workDir(context, job.id)
        if (!workDir.exists()) workDir.mkdirs()

        // Outside workDir, so it can never be taken for the download; removed whatever happens.
        val cookieFile = browserCookies(job)?.let { text ->
            File(context.noBackupFilesDir, "cookies_${job.id}.txt").apply { writeText(text) }
        }
        try {
            val request = buildRequest(job, workDir, cookieFile)
            addJsRuntime(request, context.applicationInfo.nativeLibraryDir)

            stopIf(stopped)
            YoutubeDL.getInstance().execute(request, processId(job.id)) { progress, eta, line ->
                onProgress(progress.coerceIn(0f, 100f), eta, line)
            }
        } finally {
            cookieFile?.delete()
        }

        val downloadedFile = workDir.listFiles()
            ?.filter { it.isFile && !it.name.endsWith(".part") && !it.name.endsWith(".ytdl") }
            ?.maxByOrNull { it.lastModified() }
            ?: throw IllegalStateException("Download finished but no output file was found.")

        // If user specified a custom title (e.g. numbered playlist entry), preserve it
        val ext = downloadedFile.extension.ifBlank { "mp4" }
        val finalName = chosenTitle(job)?.let { Categories.withExtension(it, ext) } ?: downloadedFile.name

        val renamedFile = if (finalName != downloadedFile.name) {
            File(workDir, finalName).takeIf { downloadedFile.renameTo(it) } ?: downloadedFile
        } else {
            downloadedFile
        }

        val size = renamedFile.length()
        stopIf(stopped)
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exportedPath = StorageHelper.exportToDownloads(
            context = context,
            sourceFile = renamedFile,
            subFolder = subFolder,
            categorize = job.categorize
        )
        workDir.deleteRecursively()
        return exportedPath to size
    }

    /** A link that answers "410 Gone" or "403 Forbidden" (signed link spent); a sign-in or bot check is not one. */
    internal fun isDeadLink(message: String): Boolean {
        val text = message.lowercase()
        if ("not a bot" in text || "sign in" in text || "log in" in text) return false
        return "HTTP Error 410" in message || "HTTP Error 403" in message
    }

    /**
     * Some sites now and then hand out media links that already answer "410 Gone" or "403 Forbidden".
     * Running yt-dlp again reads the page again and gets new ones.
     */
    internal suspend fun <T> retryDeadLinks(
        pauseMs: Long = 5_000,
        beforeRetry: () -> Unit,
        host: String? = null,
        pacer: HostPacer = Pacing.shared,
        attempt: suspend () -> T
    ): T {
        // Each try reports to the host's pacer: a 403/429 widens its gap, a clean run counts toward shrinking it.
        suspend fun tracked(): T {
            try {
                return attempt().also { Pacing.succeeded(host, Pacing.PAGE_GAP_MS, pacer) }
            } catch (e: Exception) {
                currentCoroutineContext().ensureActive()
                Pacing.report(host, errorMessage(e.message), Pacing.PAGE_GAP_MS, pacer)
                throw e
            }
        }
        repeat(2) {
            try {
                return tracked()
            } catch (e: Exception) {
                // Pausing kills yt-dlp, which throws: that must not start another try.
                currentCoroutineContext().ensureActive()
                if (!isDeadLink(errorMessage(e.message))) throw e
            }
            delay(pauseMs)
            beforeRetry()
        }
        return tracked()
    }

    /** Drops what a failed try left behind: the next one may pick another format under the same name. */
    fun discardPartial(context: Context, jobId: Long) {
        workDir(context, jobId).deleteRecursively()
    }

    internal fun hasStagedDownload(context: Context, jobId: Long): Boolean = workDir(context, jobId).exists()

    private fun workDir(context: Context, jobId: Long) = File(StorageHelper.stagingDir(context), "job_$jobId")

    /** YouTube needs a JavaScript engine; the library version in use does not set one up itself. */
    internal fun addJsRuntime(request: YoutubeDLRequest, nativeLibDir: String) {
        request.addOption("--js-runtimes", "quickjs:$nativeLibDir/libqjs.so")
    }

    /** A Facebook share link becomes the page it leads to; a sign-in wall says so. Other links are untouched. */
    private fun resolveShareLink(job: DownloadJob): DownloadJob {
        if (!FacebookResolver.isShareLink(job.url)) return job
        val cookie = Cookies.forUrl(job.url, useWebView = BrowserSession.HEADER in parseHeaders(job.headersJson))
        val client = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(10, TimeUnit.SECONDS).build()
        val target = try {
            FacebookResolver.resolve(job.url, cookie, client)
        } catch (e: FacebookResolver.LoginRequiredException) {
            throw IllegalStateException(FacebookResolver.LOGIN_REQUIRED)
        }
        return if (target == job.url) job else job.copy(url = target)
    }

    /** The saved sign-in cookies for this link, plus the in-app browser's if the download was started there. */
    private fun browserCookies(job: DownloadJob): String? {
        val header = Cookies.forUrl(job.url, useWebView = BrowserSession.HEADER in parseHeaders(job.headersJson))
        return BrowserSession.cookieFile(job.url, header)
    }

    internal fun buildRequest(
        job: DownloadJob,
        workDir: File,
        cookieFile: File? = null,
        limitBytes: Long = SpeedLimit.shared.rate
    ): YoutubeDLRequest {
        return YoutubeDLRequest(job.url).apply {
            addOption("--no-playlist")
            addOption("--no-mtime")
            addOption("--newline")
            addOption("--windows-filenames")
            // .100B limits bytes, not characters: long non-Latin titles overflow the 255-byte file name limit.
            addOption("-o", "${workDir.absolutePath}/%(title).100B.%(ext)s")
            // Otherwise a refused fragment is skipped, leaving a holed video or "Unable to open fragment 0".
            addOption("--abort-on-unavailable-fragments")

            if (job.maxHeight == Quality.AUDIO) {
                addOption("-f", "bestaudio/best")
                addOption("-x")
                addOption("--audio-format", "m4a")
            } else {
                val formatSpec = when (val h = job.maxHeight) {
                    null -> "bestvideo+bestaudio/best"
                    else -> "bestvideo[height<=$h]+bestaudio/best[height<=$h]/best"
                }
                addOption("-f", formatSpec)
                // yt-dlp's own "mp4" sort order: H.264 and AAC first, since many players reject VP9/AV1/Opus.
                // shortcut: sites with H.264 only up to 1080p stop there; make it a setting if 4K is wanted.
                addOption("-S", "vcodec:h264,lang,quality,res,fps,hdr:12,acodec:aac")
                addOption("--merge-output-format", "mp4")
            }

            // Parallel HLS/DASH fragments using yt-dlp's native downloader
            // --limit-rate holds per connection, so a capped download uses one.
            // shortcut: the cap is set when yt-dlp starts and is not shared with other running downloads; put
            // yt-dlp behind a local throttling proxy if that is not close enough.
            val fragments = if (limitBytes > 0) 1 else job.segments.coerceIn(2, 8)
            addOption("--concurrent-fragments", fragments.toString())
            if (limitBytes > 0) addOption("--limit-rate", limitBytes.toString())

            // Pass any sniffed headers (cookies, User-Agent, Referer)
            cookieFile?.let { addOption("--cookies", it.absolutePath) }
            val headers = parseHeaders(job.headersJson) - BrowserSession.HEADER
            headers["User-Agent"]?.let { addOption("--user-agent", it) }
            headers["Referer"]?.let { addOption("--referer", it) }
            headers["Cookie"]?.let { addOption("--add-header", "Cookie:$it") }
            for ((k, v) in headers) {
                if (!k.equals("User-Agent", true) &&
                    !k.equals("Referer", true) &&
                    !k.equals("Cookie", true)
                ) {
                    addOption("--add-header", "$k:$v")
                }
            }
        }
    }

    /** The title someone chose, or null when it is only the placeholder taken from the URL. */
    internal fun chosenTitle(job: DownloadJob): String? = job.title.takeIf {
        it.isNotBlank() && !it.startsWith("http") && it != DownloadManager.inferTitleFromUrl(job.url)
    }

    /** yt-dlp prints warnings first; the line that says why it failed starts with "ERROR:". */
    fun errorMessage(raw: String?): String {
        val lines = raw.orEmpty().lines().map { it.trim() }.filter { it.isNotEmpty() }
        val line = lines.lastOrNull { it.startsWith("ERROR:") } ?: lines.lastOrNull() ?: return "Download failed"
        return when {
            "DRM" in line -> "Protected content (DRM): this video cannot be downloaded."
            "not a bot" in line -> SIGN_IN
            FacebookResolver.isLoginError(line) -> FacebookResolver.LOGIN_REQUIRED
            else -> line
        }
    }

    fun cancel(jobId: Long) {
        directCalls[jobId]?.cancel()
        runCatching {
            YoutubeDL.getInstance().destroyProcessById(processId(jobId))
        }
    }

    private fun parseHeaders(jsonStr: String): Map<String, String> {
        return runCatching {
            val obj = JSONObject(jsonStr)
            buildMap {
                for (key in obj.keys()) {
                    val v = obj.optString(key, "")
                    if (v.isNotBlank()) put(key, v)
                }
            }
        }.getOrDefault(emptyMap())
    }
}
