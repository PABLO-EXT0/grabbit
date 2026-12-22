package com.grabbit.android.ui.stage

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.ConnectivityManager
import android.os.Build
import android.util.LruCache
import android.util.Size
import androidx.compose.runtime.mutableStateMapOf
import com.grabbit.android.core.Files
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONObject
import org.jsoup.Jsoup
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/** Where a preview picture can be found, from a link or a page's markup. Nothing here touches the network. */
object PictureAddress {
    private val YOUTUBE = Regex("(?:^|\\.)(?:youtube\\.com|youtube-nocookie\\.com)$")
    private val ID = Regex("[A-Za-z0-9_-]{11}")
    private val WANTED = listOf("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")

    /** YouTube's own preview picture: its address follows from the video's id. */
    fun youtube(url: String): String? {
        val link = url.toHttpUrlOrNull() ?: return null
        val path = link.pathSegments
        val video = when {
            link.host == "youtu.be" -> path.firstOrNull()
            !YOUTUBE.containsMatchIn(link.host) -> null
            path.size > 1 && path[0] in listOf("shorts", "embed", "live") -> path[1]
            else -> link.queryParameter("v")
        } ?: return null
        return if (ID.matches(video)) "https://i.ytimg.com/vi/$video/hqdefault.jpg" else null
    }

    /** The preview picture a web page names for itself, for when its link is shared. */
    fun page(html: String, base: String): String? {
        val tags = Jsoup.parse(html).select("meta[content]")
        for (name in WANTED) {
            val content = tags.firstOrNull {
                it.attr("property").ifEmpty { it.attr("name") }.equals(name, ignoreCase = true)
            }?.attr("content")?.trim()
            if (content.isNullOrEmpty()) continue
            val address = base.toHttpUrlOrNull()?.resolve(content) ?: content.toHttpUrlOrNull()
            if (address != null) return address.toString()
        }
        return null
    }

    /** The page to ask about a job, or null when it may not be asked: only while the job runs. */
    fun askable(job: DownloadJob): String? {
        if (job.status != JobStatus.RUNNING) return null
        val page = job.pageUrl?.takeIf { it.isNotBlank() } ?: job.url.takeIf { job.kind == JobKind.YTDLP }
        return page?.takeIf { it.startsWith("http://") || it.startsWith("https://") }
    }
}

/**
 * The picture of each download: the site's own preview while it runs, else a frame of the finished
 * file, else none (the screens then draw the film leader). Pictures are a decoration: nothing here may
 * disturb a download, so every failure is quiet. Reads jobs, never changes them.
 */
class Pictures private constructor(private val context: Context) {
    private val folder = File(context.cacheDir, "pictures")
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val gate = Mutex() // one request at a time
    private val tried: MutableSet<String> = ConcurrentHashMap.newKeySet()
    private val memory = object : LruCache<String, Bitmap>(24 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }

    /** Bumped when a job's picture arrives, so whatever shows it looks again. */
    val arrived = mutableStateMapOf<String, Int>()

    // No cookie jar: a page that needs cookies has no picture for us.
    private val client by lazy {
        OkHttpClient.Builder().callTimeout(15, TimeUnit.SECONDS).connectTimeout(10, TimeUnit.SECONDS).build()
    }

    fun cached(job: DownloadJob, small: Boolean): Bitmap? = memory.get(key(job) + if (small) "s" else "")

    /** From memory, the cache folder or the finished file; null means draw the stand-in. */
    suspend fun find(job: DownloadJob, small: Boolean): Bitmap? = withContext(Dispatchers.IO) {
        val key = key(job)
        cached(job, small) ?: runCatching {
            val file = File(folder, "$key.jpg")
            if (!file.exists()) frame(job)?.let { write(key, it) }
            if (!file.exists()) null else decode(file.readBytes(), if (small) SMALL_W else MAX_W)
                ?.also { memory.put(key + if (small) "s" else "", it) }
        }.getOrNull()
    }

    /** Downloads whose preview may be asked for right now. */
    @Volatile private var wanted: Set<String> = emptySet()

    /**
     * Asks each running job's site for its preview, once per job and app start. An empty list, as when
     * the Now page is hidden, stops whatever has not been asked yet.
     */
    fun watch(jobs: List<DownloadJob>, heldForWifi: Boolean, wifiOnly: Boolean) {
        val askable = if (heldForWifi) emptyList() else jobs.filter { PictureAddress.askable(it) != null }
        wanted = askable.mapTo(HashSet()) { key(it) }
        askable.forEach { want(it, wifiOnly) }
    }

    private fun onHold(wifiOnly: Boolean) =
        wifiOnly && context.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered == true

    private fun want(job: DownloadJob, wifiOnly: Boolean) {
        val page = PictureAddress.askable(job) ?: return
        val key = key(job)
        if (key in tried || onHold(wifiOnly) || !tried.add(key)) return
        scope.launch {
            try {
                gate.withLock {
                    // It waited its turn: the job, the page shown or the network may have changed.
                    if (key !in wanted || onHold(wifiOnly)) tried.remove(key)
                    else if (!File(folder, "$key.jpg").exists()) ask(job, page)?.let { write(key, it) }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) { // out of memory on a huge picture included
                android.util.Log.d("Pictures", "no picture for job ${job.id}: ${e.javaClass.simpleName}")
            }
        }
    }

    /** Deletes the pictures of downloads that are no longer listed. */
    fun forgetExcept(jobs: List<DownloadJob>) {
        val keep = jobs.mapTo(HashSet()) { "${key(it)}.jpg" }
        scope.launch { folder.listFiles()?.filter { it.name !in keep }?.forEach { it.delete() } }
    }

    private fun ask(job: DownloadJob, page: String): Bitmap? {
        val agent = runCatching {
            val headers = JSONObject(job.headersJson)
            headers.keys().asSequence().firstOrNull { it.equals("user-agent", true) }?.let(headers::getString)
        }.getOrNull()
        fun request(url: String, referer: String? = null) = Request.Builder().url(url).apply {
            agent?.let { header("User-Agent", it) }
            referer?.let { header("Referer", it) }
        }.build()

        val address = PictureAddress.youtube(page) ?: client.newCall(request(page)).execute().use { response ->
            if (!response.isSuccessful || "html" !in response.type()) return null
            val body = response.read(PAGE_BYTES, whole = false) ?: return null
            PictureAddress.page(String(body, Charsets.UTF_8), response.request.url.toString())
        } ?: return null
        return client.newCall(request(address, referer = page)).execute().use { response ->
            if (!response.isSuccessful || !response.type().startsWith("image/")) null
            else response.read(PICTURE_BYTES, whole = true)?.let { decode(it, MAX_W) }
        }
    }

    private fun Response.type() = header("Content-Type").orEmpty().lowercase()

    /** Up to [most] bytes of the body; with [whole], a longer one is refused. */
    private fun Response.read(most: Int, whole: Boolean): ByteArray? {
        val input = body?.byteStream() ?: return null
        val out = ByteArrayOutputStream()
        val chunk = ByteArray(16 * 1024)
        while (out.size() <= most) {
            val n = input.read(chunk)
            if (n < 0) return out.toByteArray()
            out.write(chunk, 0, n)
        }
        return if (whole) null else out.toByteArray()
    }

    private fun frame(job: DownloadJob): Bitmap? {
        val path = job.filePath?.takeIf { job.status == JobStatus.DONE && it.isNotBlank() } ?: return null
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q || !tried.add("frame:${key(job)}")) return null
        val uri = Files.find(context, path) ?: return null
        return runCatching { context.contentResolver.loadThumbnail(uri, Size(MAX_W, MAX_H), null) }.getOrNull()
    }

    private fun decode(bytes: ByteArray, width: Int): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        if (bounds.outWidth < 32 || bounds.outHeight < 32 || bounds.outWidth.toLong() * bounds.outHeight > 50_000_000L) {
            return null
        }
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= width) sample *= 2
        val options = BitmapFactory.Options().apply { inSampleSize = sample }
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
    }

    private fun write(key: String, picture: Bitmap) {
        folder.mkdirs()
        val part = File(folder, "$key.part")
        part.outputStream().use { picture.compress(Bitmap.CompressFormat.JPEG, 86, it) }
        if (part.renameTo(File(folder, "$key.jpg"))) arrived[key] = (arrived[key] ?: 0) + 1
    }

    companion object {
        private const val MAX_W = 1280
        private const val MAX_H = 720
        private const val SMALL_W = 320
        private const val PAGE_BYTES = 600_000
        private const val PICTURE_BYTES = 8_000_000

        /** Ids restart when a database is recreated; the creation time tells the two apart. */
        fun key(job: DownloadJob): String = MessageDigest.getInstance("SHA-1")
            .digest("${job.id}|${job.createdAt}|${job.url}".toByteArray())
            .take(12).joinToString("") { "%02x".format(it) }

        @Volatile private var shared: Pictures? = null
        fun of(context: Context): Pictures {
            val app = context.applicationContext
            return shared?.takeIf { it.context === app }
                ?: synchronized(this) { Pictures(app).also { shared = it } }
        }
    }
}
