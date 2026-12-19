package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.prefs.CompressMode

/** Pure rules for "don't download twice" and "compress only when asked". */
object DownloadRules {
    /** Separator between a remembered link and the file it produced. */
    const val SEP = '\u0001'

    /** Compression after a download runs only when the setting names a preset; "Off" means compress later only. */
    fun shouldCompressAfterDownload(mode: CompressMode): Boolean = mode != CompressMode.OFF

    /**
     * Links not to add again: every job in the list (queued, running, paused, failed...) except finished ones whose
     * file is gone, plus links remembered from finished jobs that were since removed from the list (only while
     * their file still exists). [remembered] holds "link SEP path" entries.
     */
    fun skipUrls(jobs: List<DownloadJob>, remembered: Collection<String>, exists: (String) -> Boolean): Set<String> {
        val out = HashSet<String>()
        for (job in jobs) {
            val path = job.filePath
            if (job.status == JobStatus.DONE && !path.isNullOrBlank() && !exists(path)) continue
            out += job.url
        }
        for (entry in remembered) {
            val url = entry.substringBefore(SEP)
            val path = entry.substringAfter(SEP, "")
            if (url.isNotBlank() && (path.isBlank() || exists(path))) out += url
        }
        return out
    }

    fun rememberEntry(url: String, path: String?): String = url + SEP + path.orEmpty()

    private val VIDEO_EXT = setOf("mp4", "mkv", "webm", "mov")

    /** Finished video jobs whose file exists and has not been compressed yet. */
    fun compressCandidates(jobs: List<DownloadJob>, compressed: Set<String>, exists: (String) -> Boolean): List<DownloadJob> =
        jobs.filter { job ->
            val path = job.filePath
            job.status == JobStatus.DONE && !path.isNullOrBlank() &&
                path.substringAfterLast('.', "").lowercase() in VIDEO_EXT &&
                path !in compressed && exists(path)
        }
}
