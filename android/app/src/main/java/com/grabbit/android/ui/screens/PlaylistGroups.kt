package com.grabbit.android.ui.screens

import com.grabbit.android.service.SiteQueueOps
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus

/** Where downloads go when they belong to no playlist. */
private const val DEFAULT_FOLDER = "Downloads/Grabbit"

internal data class PlaylistGroup(
    val key: String,
    val title: String,
    val subtitle: String,
    val jobs: List<DownloadJob>
) {
    val activeCount: Int get() = jobs.count { it.status == JobStatus.RUNNING || it.status == JobStatus.QUEUED }
    val doneCount: Int get() = jobs.count { it.status == JobStatus.DONE }
    val failedJobs: List<DownloadJob> get() = jobs.filter { it.status == JobStatus.FAILED }
    val progress: Float
        get() = if (jobs.isEmpty()) 0f else jobs.sumOf {
            when (it.status) {
                JobStatus.DONE -> 100.0
                JobStatus.RUNNING, JobStatus.PAUSED -> it.progressPercent.coerceIn(0f, 100f).toDouble()
                else -> 0.0
            }
        }.toFloat() / (jobs.size * 100f)
}

internal fun buildPlaylistGroups(jobs: List<DownloadJob>): List<PlaylistGroup> {
    if (jobs.isEmpty()) return emptyList()
    val byPageOrHost = jobs.groupBy { job ->
        val page = job.pageUrl?.trim().orEmpty()
        val host = SiteQueueOps.hostOf(job)
        // A playlist download is saved into a folder carrying the playlist's name.
        val folder = job.destDir.takeIf { it.isNotBlank() && it != DEFAULT_FOLDER }
        when {
            folder != null -> "folder:$folder"
            page.isNotBlank() && (page.contains("list=") || page.contains("playlist", ignoreCase = true) || page.contains("album", ignoreCase = true)) ->
                "pl:$page"
            host.isNotBlank() -> "host:$host"
            else -> "other"
        }
    }
    return byPageOrHost.entries
        .filter { (key, list) -> key.startsWith("pl:") || key.startsWith("folder:") || list.size >= 2 }
        .map { (key, list) ->
            val host = SiteQueueOps.hostOf(list.first()).ifBlank { "batch" }
            val title = when {
                key.startsWith("folder:") -> key.removePrefix("folder:")
                key.startsWith("pl:") -> list.first().title.substringBefore(" - ").substringBefore(" | ").ifBlank { host }
                key.startsWith("host:") -> host
                else -> "Other downloads"
            }
            val subtitle = when {
                key.startsWith("folder:") -> "${plural(list.size, "video")} from $host"
                key.startsWith("pl:") -> "Playlist from $host"
                key.startsWith("host:") -> "${list.size} items from $host"
                else -> "${list.size} items"
            }
            PlaylistGroup(key = key, title = title, subtitle = subtitle, jobs = list)
        }
        .sortedWith(compareByDescending<PlaylistGroup> { it.activeCount }.thenByDescending { it.failedJobs.size }.thenByDescending { it.jobs.size })
}
