package com.grabbit.android.engine

import com.grabbit.android.data.db.JobDao
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emptyFlow
import java.util.concurrent.ConcurrentHashMap

/** Only the segment table matters to the downloader. */
class FakeJobDao : JobDao {
    val segments = ConcurrentHashMap<Pair<Long, Int>, SegmentEntity>()

    override suspend fun getSegments(jobId: Long) = segments.values.filter { it.jobId == jobId }.sortedBy { it.idx }
    override suspend fun insertSegments(segments: List<SegmentEntity>) =
        segments.forEach { this.segments[it.jobId to it.idx] = it }
    override suspend fun updateSegmentDone(jobId: Long, idx: Int, doneBytes: Long) {
        segments.computeIfPresent(jobId to idx) { _, s -> s.copy(doneBytes = doneBytes) }
    }
    val resumeTags = ConcurrentHashMap<Long, String>()
    override suspend fun getResumeTag(id: Long): String? = resumeTags[id]
    override suspend fun setResumeTag(id: Long, tag: String?) {
        if (tag == null) resumeTags.remove(id) else resumeTags[id] = tag
    }
    override suspend fun deleteSegments(jobId: Long) {
        segments.keys.removeIf { it.first == jobId }
    }

    override fun observeAll(): Flow<List<DownloadJob>> = emptyFlow()
    override suspend fun getById(id: Long): DownloadJob? = null
    override suspend fun getPendingJobs() = emptyList<DownloadJob>()
    override suspend fun getAllUrls() = emptyList<String>()
    override suspend fun getAll() = emptyList<DownloadJob>()
    override suspend fun insert(job: DownloadJob) = job.id
    override suspend fun updateStatus(id: Long, status: JobStatus, error: String?) {}

    override suspend fun updateQueuedQuality(id: Long, height: Int?): Int = 0
    override suspend fun updateQueuedSegments(id: Long, segments: Int): Int = 0
    override suspend fun updateProgress(id: Long, downloaded: Long, total: Long, progress: Float, speed: Long) {}
    override suspend fun updateFileInfo(id: Long, filePath: String, title: String) {}
    override suspend fun setCompressPreset(id: Long, preset: String?) {}
    override suspend fun deleteById(id: Long) {}
    override suspend fun clearCompleted() {}
    override suspend fun pauseAllRunningOnStartup() {}
    override suspend fun pauseAllActive() {}
    override suspend fun resumeAllPaused() {}
}
