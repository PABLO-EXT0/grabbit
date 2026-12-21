package com.grabbit.android.core

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.service.SiteQueueOps
import java.time.Instant
import java.time.ZoneId

enum class StatusFilter(val label: String) {
    ALL("All"), ACTIVE("Active"), DONE("Done"), FAILED("Failed");

    fun matches(status: JobStatus): Boolean = when (this) {
        ALL -> true
        ACTIVE -> status == JobStatus.RUNNING || status == JobStatus.QUEUED || status == JobStatus.PAUSED
        DONE -> status == JobStatus.DONE
        FAILED -> status == JobStatus.FAILED || status == JobStatus.CANCELLED
    }
}

enum class SortKey { DATE, NAME, SIZE }

data class ListPrefs(
    val status: StatusFilter = StatusFilter.ALL,
    val type: String? = null,
    val site: String? = null,
    val sort: SortKey = SortKey.DATE,
    val ascending: Boolean = false,
    val activeFirst: Boolean = true
)

object JobList {
    fun siteOf(job: DownloadJob): String {
        val link = job.pageUrl?.takeIf { it.startsWith("http") } ?: job.url
        // URI rejects characters that real links contain, so cut the host out by hand.
        return link.substringAfter("://", "").takeWhile { it != '/' && it != '?' && it != '#' }
            .substringAfterLast('@').substringBefore(':').lowercase().removePrefix("www.")
    }

    fun categoryOf(job: DownloadJob): String {
        val saved = job.filePath?.takeIf { job.status == JobStatus.DONE }
        return when {
            saved != null -> Categories.categoryForFile(saved.substringAfterLast('/'))
            job.maxHeight == Quality.AUDIO && job.kind != JobKind.FILE && job.kind != JobKind.WEBVIEW -> "Audio"
            job.kind != JobKind.FILE -> "Video"
            else -> Categories.categoryForFile(job.url.substringBefore('?').substringBefore('#').substringAfterLast('/'))
        }
    }

    fun visible(jobs: List<DownloadJob>, prefs: ListPrefs, query: String): List<DownloadJob> {
        val needle = query.trim()
        val key: Comparator<DownloadJob> = when (prefs.sort) {
            SortKey.DATE -> compareBy { it.createdAt }
            SortKey.NAME -> compareBy(String.CASE_INSENSITIVE_ORDER) { it.title }
            SortKey.SIZE -> compareBy { it.totalBytes }
        }
        val directed = if (prefs.ascending) key else key.reversed()
        val order = if (prefs.activeFirst) compareBy<DownloadJob> { activeRank(it.status) }.then(directed) else directed
        return jobs.filter {
            prefs.status.matches(it.status) &&
                (prefs.type == null || categoryOf(it) == prefs.type) &&
                (prefs.site == null || siteOf(it) == prefs.site) &&
                (needle.isEmpty() || it.title.contains(needle, true) || it.url.contains(needle, true) ||
                    it.pageUrl?.contains(needle, true) == true)
        }.sortedWith(order)
    }

    /** Splits an already sorted list under headings; a null heading means none is shown. */
    fun sections(
        jobs: List<DownloadJob>,
        prefs: ListPrefs,
        nowMs: Long = System.currentTimeMillis(),
        zone: ZoneId = ZoneId.systemDefault()
    ): List<Pair<String?, List<DownloadJob>>> {
        fun day(ms: Long) = Instant.ofEpochMilli(ms).atZone(zone).toLocalDate()
        val today = day(nowMs)
        val groups = mutableListOf<Pair<String?, MutableList<DownloadJob>>>()
        for (job in jobs) {
            val heading = when {
                prefs.activeFirst && activeRank(job.status) < INACTIVE -> "Active"
                prefs.sort != SortKey.DATE -> null
                day(job.createdAt) >= today -> "Today"
                day(job.createdAt) == today.minusDays(1) -> "Yesterday"
                else -> "Earlier"
            }
            if (groups.lastOrNull()?.first != heading || groups.isEmpty()) groups += heading to mutableListOf()
            groups.last().second += job
        }
        return groups
    }

    /**
     * Order for the Active tab. With [activeFirst], running, queued and paused rows lead,
     * and site priority breaks ties inside each group. Without it, site priority alone decides.
     */
    fun activeTabOrder(jobs: List<DownloadJob>, siteOrder: List<String>, activeFirst: Boolean): List<DownloadJob> {
        val bySite = compareBy<DownloadJob>({ SiteQueueOps.siteRank(SiteQueueOps.hostOf(it), siteOrder) }, { it.id })
        val order = if (activeFirst) compareBy<DownloadJob> { activeRank(it.status) }.then(bySite) else bySite
        return jobs.sortedWith(order)
    }

    private const val INACTIVE = 3

    private fun activeRank(status: JobStatus): Int = when (status) {
        JobStatus.RUNNING -> 0
        JobStatus.QUEUED -> 1
        JobStatus.PAUSED -> 2
        else -> INACTIVE
    }
}
