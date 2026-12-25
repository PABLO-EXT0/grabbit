package com.grabbit.android.ui.stage

import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.core.Progress
import com.grabbit.android.core.Quality
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus

/** The short, plain lines the screens show about a download. */
object Words {
    /** The short word on a stand-in: the file's extension, or VIDEO or AUDIO for a page. */
    fun label(job: DownloadJob): String {
        val path = job.filePath?.takeIf { it.isNotBlank() }
        if (job.kind == JobKind.TORRENT && path == null) return "TORRENT"
        if (job.kind != JobKind.FILE && path == null) return if (job.maxHeight == Quality.AUDIO) "AUDIO" else "VIDEO"
        val name = (path ?: job.url.substringBefore('?').substringBefore('#').trimEnd('/')).substringAfterLast('/')
        val ext = name.substringAfterLast('.', "").uppercase()
        return if (ext.length in 2..4 && ext.all { it.isLetterOrDigit() }) ext else "FILE"
    }

    fun quality(job: DownloadJob): String = when {
        job.maxHeight != null && job.maxHeight > 0 -> "${job.maxHeight}p"
        else -> label(job).let { if (it == "AUDIO") "Audio" else if (it == "VIDEO") "Video" else if (it == "FILE") "File" else it }
    }

    fun state(job: DownloadJob, heldForWifi: Boolean = false): String = when (job.status) {
        JobStatus.RUNNING -> when {
            job.kind == JobKind.WEBVIEW && !job.error.isNullOrBlank() -> job.error
            job.speedBytesPerSec > 0 -> listOfNotNull(
                "${Categories.formatBytes(job.speedBytesPerSec)}/s",
                Progress.timeLeft(job.downloadedBytes, job.totalBytes, job.speedBytesPerSec),
            ).joinToString(", ")
            job.progressPercent > 0f -> "Downloading"
            else -> "Starting"
        }
        JobStatus.QUEUED -> if (heldForWifi) "Waiting for Wi-Fi" else job.error?.takeIf { it.isNotBlank() } ?: "Waiting"
        JobStatus.PAUSED -> "Paused"
        JobStatus.FAILED -> job.error?.takeIf { it.isNotBlank() } ?: "Failed"
        JobStatus.CANCELLED -> "Cancelled"
        JobStatus.DONE -> "Saved"
    }

    /** "1080p, 794.0 MB of 1.3 GB, 8 connections". */
    fun facts(job: DownloadJob, connections: Int = 0): String {
        val total = job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
        val sofar = job.downloadedBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
        val size = when {
            job.status == JobStatus.DONE -> total
            sofar != null && total != null -> "$sofar of $total"
            else -> total ?: sofar
        }
        val parts = if (job.status == JobStatus.DONE || connections < 1) null
        else "$connections ${if (connections == 1) "connection" else "connections"}"
        return listOfNotNull(quality(job), size, parts).joinToString(", ")
    }

    /** Keeps each short fact of a "a, b, c" line whole, so it wraps at the commas only. */
    fun unbroken(line: String): String = line.split(", ").joinToString(", ") {
        if (it.length > 24) it else it.replace(' ', '\u00A0').replace("/", "/\u2060")
    }

    fun percent(job: DownloadJob): Int =
        if (job.status == JobStatus.DONE) 100 else job.progressPercent.toInt().coerceIn(0, 100)

    /** The word under a small picture. */
    fun tag(job: DownloadJob): String = when (job.status) {
        JobStatus.RUNNING -> "${percent(job)}%"
        JobStatus.QUEUED -> "Waiting"
        JobStatus.PAUSED -> "Paused"
        JobStatus.FAILED -> "Failed"
        JobStatus.CANCELLED -> "Stopped"
        JobStatus.DONE -> "Saved"
    }

    /** A row in the list: state first, then how far, then where from. */
    fun row(job: DownloadJob, heldForWifi: Boolean = false, priority: Int? = null): String {
        val size = job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes)
        val site = JobList.siteOf(job).takeIf { it.isNotEmpty() }
        val parts = when (job.status) {
            JobStatus.RUNNING -> listOf("${percent(job)}%", size, state(job))
            JobStatus.DONE -> listOf(quality(job), size, site)
            JobStatus.FAILED -> listOf("Failed", job.progressPercent.takeIf { it > 0 }?.let { "${percent(job)}%" }, site)
            else -> listOf(
                if (job.status == JobStatus.QUEUED) state(job, heldForWifi) else tag(job),
                job.progressPercent.takeIf { it > 0 }?.let { "${percent(job)}%" }, size, site,
            )
        }
        return (parts + priority?.let { "number $it in line" }).filterNotNull().joinToString(", ")
    }

    /** What the Now strip holds, in order: running, waiting, paused, failed. */
    fun live(jobs: List<DownloadJob>, siteOrder: List<String>): List<DownloadJob> =
        JobList.activeTabOrder(jobs.filter { it.status != JobStatus.DONE }, siteOrder, activeFirst = true)

    /** The job Now is about: the chosen one, else the first live one, else the newest finished one. */
    fun focus(jobs: List<DownloadJob>, live: List<DownloadJob>, chosen: Long?): DownloadJob? =
        jobs.firstOrNull { it.id == chosen } ?: live.firstOrNull()
            ?: jobs.filter { it.status == JobStatus.DONE }.maxByOrNull { it.createdAt }
}
