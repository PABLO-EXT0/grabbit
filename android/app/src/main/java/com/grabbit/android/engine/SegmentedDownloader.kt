package com.grabbit.android.engine

import android.content.Context
import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Categories
import com.grabbit.android.core.KvsResolver
import com.grabbit.android.core.StorageHelper
import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.SegmentEntity
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.net.URLDecoder
import java.util.concurrent.atomic.AtomicLong

/**
 * Multi-connection segmented HTTP(S) downloader with Room-persisted segment offsets
 * so pause & resume survive app restarts.
 */
object SegmentedDownloader {

    suspend fun download(
        context: Context,
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): String {
        StorageHelper.requireDownloadsAccess(context)
        val workDir = File(StorageHelper.stagingDir(context), "job_${job.id}")
        val finished = fetch(httpClient, dao, job, workDir, onProgress)
        val subFolder = job.destDir.takeIf { it.isNotBlank() && it != "Downloads/Grabbit" }
        val exported = StorageHelper.exportToDownloads(
            context = context,
            sourceFile = finished,
            subFolder = subFolder,
            categorize = job.categorize
        )
        workDir.deleteRecursively()
        return exported
    }

    /** Downloads job.url into workDir and returns the file only if every byte arrived. */
    internal suspend fun fetch(
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        workDir: File,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ): File {
        // identity: transparent gzip would make Content-Length and byte offsets meaningless.
        val headers = parseHeaders(job.headersJson)
            .filterKeys { !it.equals("Range", true) && it != BrowserSession.HEADER } +
            ("Accept-Encoding" to "identity")
        val probe = probeUrl(httpClient, job.url, headers)
        val urlName = job.url.substringBefore('#').substringBefore('?').substringAfterLast('/')
        val expectsFile = urlName.substringAfterLast('.', "").lowercase() !in setOf("html", "htm", "php")
        check(!(expectsFile && probe.contentType == "text/html" && probe.fileName == null)) {
            "The server sent a web page instead of the file (expired link, or the site needs a sign-in)."
        }

        workDir.mkdirs()
        // A fixed temp name, so a resume finds it even if the server names the file differently now.
        val tempFile = File(workDir, "download.part")
        var ranged = probe.supportsRanges && probe.totalBytes > 0

        var segments = dao.getSegments(job.id)
        val usable = ranged && tempFile.length() == probe.totalBytes &&
            segments.lastOrNull()?.stopByte == probe.totalBytes
        if (!usable) {
            dao.deleteSegments(job.id)
            tempFile.delete()
            val count = if (ranged && probe.totalBytes > 256 * 1024) job.segments.coerceIn(1, 16) else 1
            segments = buildSegments(job.id, probe.totalBytes, count)
            dao.insertSegments(segments)
        }

        try {
            transfer(httpClient, dao, job, headers, tempFile, segments, probe.totalBytes, ranged, onProgress)
        } catch (_: RangeIgnored) {
            // The server advertised ranges but answered with the whole file: start over on one connection.
            ranged = false
            dao.deleteSegments(job.id)
            tempFile.delete()
            segments = buildSegments(job.id, probe.totalBytes, 1)
            dao.insertSegments(segments)
            transfer(httpClient, dao, job, headers, tempFile, segments, probe.totalBytes, ranged, onProgress)
        }
        check(tempFile.length() > 0) { "The server sent an empty file." }

        val finalFile = File(workDir, fileName(job, probe, urlName))
        finalFile.delete()
        check(tempFile.renameTo(finalFile)) { "Could not rename the downloaded file." }
        return finalFile
    }

    private fun fileName(job: DownloadJob, probe: ProbeResult, urlName: String): String {
        probe.fileName?.let { return Categories.safeFileName(it) }
        val urlExt = urlName.substringAfterLast('.', "").lowercase()
            .takeIf { Categories.categoryForFile("x.$it") != "Other" || it == "apk" }
        val ext = urlExt ?: TYPE_EXTS[probe.contentType]
        val title = YtDlpEngine.chosenTitle(job)
        return when {
            title != null && ext != null -> Categories.withExtension(title, ext)
            ext != null -> Categories.withExtension(urlName.ifBlank { "download" }, ext)
            else -> Categories.safeFileName(title ?: urlName)
        }
    }

    private suspend fun transfer(
        httpClient: OkHttpClient,
        dao: JobDao,
        job: DownloadJob,
        headers: Map<String, String>,
        tempFile: File,
        segments: List<SegmentEntity>,
        totalBytes: Long,
        ranged: Boolean,
        onProgress: suspend (downloaded: Long, total: Long, percent: Float, speedBps: Long) -> Unit
    ) {
        if (totalBytes > 0) RandomAccessFile(tempFile, "rw").use { it.setLength(totalBytes) }
        val totalDone = AtomicLong(segments.sumOf { it.doneBytes })
        val startTimeMs = System.currentTimeMillis()
        val initialBytes = totalDone.get()

        coroutineScope {
            segments.map { seg ->
                async(Dispatchers.IO) {
                    var done = seg.doneBytes
                    var attempt = 0
                    while (seg.stopByte == null || done < seg.stopByte - seg.startByte) {
                        try {
                            downloadSegment(httpClient, job.url, headers, tempFile, seg.copy(doneBytes = done), ranged) { delta, segDone ->
                                done = segDone
                                val nowDone = totalDone.addAndGet(delta)
                                dao.updateSegmentDone(job.id, seg.idx, segDone)
                                val elapsedSec = ((System.currentTimeMillis() - startTimeMs) / 1000.0).coerceAtLeast(0.25)
                                val speed = ((nowDone - initialBytes) / elapsedSec).toLong().coerceAtLeast(0L)
                                val pct = if (totalBytes > 0) nowDone * 100f / totalBytes else 0f
                                onProgress(nowDone, totalBytes, pct.coerceIn(0f, 100f), speed)
                            }
                            if (seg.stopByte == null) break
                            if (done < seg.stopByte - seg.startByte) {
                                throw IOException("Connection closed early ($done of ${seg.stopByte - seg.startByte} bytes)")
                            }
                        } catch (e: IOException) {
                            if (!ranged || ++attempt >= MAX_ATTEMPTS) throw e
                            delay(500L * attempt)
                        }
                    }
                }
            }.awaitAll()
        }
    }

    private suspend fun downloadSegment(
        httpClient: OkHttpClient,
        url: String,
        headers: Map<String, String>,
        tempFile: File,
        segment: SegmentEntity,
        ranged: Boolean,
        onBytes: suspend (delta: Long, segTotalDone: Long) -> Unit
    ) {
        val reqBuilder = Request.Builder().url(url)
        for ((k, v) in headers) reqBuilder.header(k, v)
        val offset = if (ranged) segment.startByte + segment.doneBytes else 0L
        if (ranged) reqBuilder.header("Range", "bytes=$offset-${segment.stopByte!! - 1}")

        httpClient.newCall(reqBuilder.build()).execute().use { response ->
            if (!response.isSuccessful) {
                val reason = "HTTP ${response.code} ${response.message}".trim()
                // Overload answers are worth another try; a refusal is not.
                if (response.code == 429 || response.code >= 500) throw IOException(reason)
                // Signed media links (playlist-site style) run out; the video page is the Referer. Only a new tap signs a new one.
                if ((response.code == 403 || response.code == 410) && headers.keys.any { it.equals("Referer", true) }) {
                    error(KvsResolver.LINK_EXPIRED)
                }
                error(reason)
            }
            if (ranged) {
                val wholeFile = segment.startByte == 0L && offset == 0L &&
                    response.body?.contentLength() == segment.stopByte
                if (response.code != 206 && !wholeFile) throw RangeIgnored()
                if (response.code == 206 && response.header("Content-Range")?.startsWith("bytes $offset-") != true) {
                    throw RangeIgnored()
                }
            }
            val stream = (response.body ?: throw IOException("Empty HTTP response body")).byteStream()
            val buffer = ByteArray(128 * 1024)
            var segDone = if (ranged) segment.doneBytes else 0L
            var pendingDelta = 0L
            var lastReportMs = System.currentTimeMillis()
            // Never write past the segment, whatever the server sends.
            var left = segment.stopByte?.let { it - segment.startByte - segDone } ?: Long.MAX_VALUE

            RandomAccessFile(tempFile, "rw").use { raf ->
                raf.seek(offset)
                try {
                    while (left > 0) {
                        currentCoroutineContext().ensureActive()
                        val read = stream.read(buffer, 0, minOf(buffer.size.toLong(), left).toInt())
                        if (read == -1) break
                        raf.write(buffer, 0, read)
                        left -= read
                        segDone += read
                        pendingDelta += read

                        val now = System.currentTimeMillis()
                        if (now - lastReportMs >= 250L) {
                            onBytes(pendingDelta, segDone)
                            pendingDelta = 0L
                            lastReportMs = now
                        }
                    }
                } finally {
                    // Record what reached disk even when the connection drops, so the retry resumes there.
                    if (pendingDelta > 0L) withContext(NonCancellable) { onBytes(pendingDelta, segDone) }
                }
            }
        }
    }

    private class RangeIgnored : Exception("The server ignored the byte range request.")

    private const val MAX_ATTEMPTS = 4

    private val TYPE_EXTS = mapOf(
        "video/mp4" to "mp4", "video/webm" to "webm", "video/x-matroska" to "mkv", "video/quicktime" to "mov",
        "video/mp2t" to "ts", "audio/mpeg" to "mp3", "audio/mp4" to "m4a", "audio/aac" to "aac",
        "audio/ogg" to "ogg", "application/pdf" to "pdf", "application/zip" to "zip"
    )

    private fun buildSegments(jobId: Long, totalBytes: Long, count: Int): List<SegmentEntity> {
        if (totalBytes <= 0 || count <= 1) {
            return listOf(
                SegmentEntity(
                    jobId = jobId,
                    idx = 0,
                    startByte = 0L,
                    stopByte = if (totalBytes > 0) totalBytes else null,
                    doneBytes = 0L
                )
            )
        }
        val chunk = totalBytes / count
        return (0 until count).map { i ->
            val start = i * chunk
            val stop = if (i == count - 1) totalBytes else (i + 1) * chunk
            SegmentEntity(jobId = jobId, idx = i, startByte = start, stopByte = stop, doneBytes = 0L)
        }
    }

    private data class ProbeResult(
        val totalBytes: Long,
        val supportsRanges: Boolean,
        val fileName: String?,
        val contentType: String? = null
    )

    private fun probeUrl(
        httpClient: OkHttpClient,
        url: String,
        headers: Map<String, String>
    ): ProbeResult {
        val headReq = Request.Builder().url(url).head().apply {
            for ((k, v) in headers) header(k, v)
        }.build()

        runCatching {
            httpClient.newCall(headReq).execute().use { resp ->
                if (resp.isSuccessful) {
                    val len = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                    val ranges = resp.header("Accept-Ranges")?.equals("bytes", true) == true
                    val dispName = parseContentDisposition(resp.header("Content-Disposition"))
                    if (len > 0 && ranges) {
                        return ProbeResult(len, true, dispName, mediaType(resp))
                    }
                }
            }
        }

        // Fallback: some CDNs block HEAD or omit Accept-Ranges; probe with a 1-byte Range GET
        val rangeReq = Request.Builder().url(url).get()
            .header("Range", "bytes=0-0")
            .apply {
                for ((k, v) in headers) header(k, v)
            }.build()

        runCatching {
            httpClient.newCall(rangeReq).execute().use { resp ->
                val dispName = parseContentDisposition(resp.header("Content-Disposition"))
                if (resp.code == 206) {
                    val contentRange = resp.header("Content-Range")
                    val total = contentRange?.substringAfterLast('/')?.toLongOrNull() ?: -1L
                    return ProbeResult(total, true, dispName, mediaType(resp))
                }
                if (resp.isSuccessful) {
                    val len = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                    return ProbeResult(len, false, dispName, mediaType(resp))
                }
            }
        }

        return ProbeResult(-1L, false, null)
    }

    private fun mediaType(resp: Response): String? =
        resp.header("Content-Type")?.substringBefore(';')?.trim()?.lowercase()

    private fun parseContentDisposition(header: String?): String? {
        if (header.isNullOrBlank()) return null
        val match = Regex("filename\\*?=(?:UTF-8''|\"?)([^\";]+)\"?", RegexOption.IGNORE_CASE)
            .find(header)
        val name = match?.groupValues?.getOrNull(1)?.trim() ?: return null
        return if ("filename*" in header.lowercase()) runCatching { URLDecoder.decode(name.replace("+", "%2B"), "UTF-8") }.getOrDefault(name) else name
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
