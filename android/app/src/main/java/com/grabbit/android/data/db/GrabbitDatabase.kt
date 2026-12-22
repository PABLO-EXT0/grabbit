package com.grabbit.android.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.RoomDatabase
import androidx.room.TypeConverter
import androidx.room.TypeConverters
import androidx.room.Database
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.data.model.SegmentEntity
import kotlinx.coroutines.flow.Flow

class Converters {
    @TypeConverter
    fun fromJobKind(value: JobKind): String = value.name

    @TypeConverter
    fun toJobKind(value: String): JobKind = JobKind.valueOf(value)

    @TypeConverter
    fun fromJobStatus(value: JobStatus): String = value.name

    @TypeConverter
    fun toJobStatus(value: String): JobStatus = JobStatus.valueOf(value)
}

internal const val REQUEUE_INTERRUPTED = "UPDATE jobs SET status = 'QUEUED', error = NULL WHERE status = 'RUNNING'"

@Dao
interface JobDao {
    @Query("SELECT * FROM jobs ORDER BY createdAt DESC")
    fun observeAll(): Flow<List<DownloadJob>>

    @Query("SELECT * FROM jobs WHERE id = :id")
    suspend fun getById(id: Long): DownloadJob?

    @Query("SELECT * FROM jobs WHERE status IN ('QUEUED', 'RUNNING') ORDER BY createdAt ASC")
    suspend fun getPendingJobs(): List<DownloadJob>

    @Query("SELECT url FROM jobs")
    suspend fun getAllUrls(): List<String>

    @Query("SELECT * FROM jobs")
    suspend fun getAll(): List<DownloadJob>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(job: DownloadJob): Long

    @Query("UPDATE jobs SET status = :status, error = :error WHERE id = :id")
    suspend fun updateStatus(id: Long, status: JobStatus, error: String? = null)

    @Query(
        "UPDATE jobs SET maxHeight = :height WHERE id = :id AND status IN ('QUEUED', 'PAUSED') " +
            "AND downloadedBytes = 0 AND progressPercent = 0 AND filePath IS NULL"
    )
    suspend fun updateQueuedQuality(id: Long, height: Int?): Int

    /** Connections per file, only while the job has not started (no bytes, no progress, no segment rows). */
    @Query(
        "UPDATE jobs SET segments = :segments WHERE id = :id AND status IN ('QUEUED', 'PAUSED') " +
            "AND downloadedBytes = 0 AND progressPercent = 0 AND filePath IS NULL " +
            "AND NOT EXISTS (SELECT 1 FROM segments WHERE segments.jobId = jobs.id)"
    )
    suspend fun updateQueuedSegments(id: Long, segments: Int): Int

    @Query(
        "UPDATE jobs SET downloadedBytes = :downloaded, totalBytes = :total, " +
            // A report that arrives after a pause or the finish must not overwrite what is stored.
        "progressPercent = :progress, speedBytesPerSec = :speed WHERE id = :id AND status = 'RUNNING'"
    )
    suspend fun updateProgress(
        id: Long,
        downloaded: Long,
        total: Long,
        progress: Float,
        speed: Long
    )

    @Query("UPDATE jobs SET filePath = :filePath, title = :title WHERE id = :id")
    suspend fun updateFileInfo(id: Long, filePath: String, title: String)

    @Query("UPDATE jobs SET compressPreset = :preset WHERE id = :id")
    suspend fun setCompressPreset(id: Long, preset: String?)

    @Query("SELECT resumeTag FROM jobs WHERE id = :id")
    suspend fun getResumeTag(id: Long): String?

    @Query("UPDATE jobs SET resumeTag = :tag WHERE id = :id")
    suspend fun setResumeTag(id: Long, tag: String?)

    @Query("DELETE FROM jobs WHERE id = :id")
    suspend fun deleteById(id: Long)

    @Query("DELETE FROM jobs WHERE status IN ('DONE', 'CANCELLED')")
    suspend fun clearCompleted()

    /** A job still marked running when the process starts was cut off, not paused: it goes back in the queue. */
    @Query(REQUEUE_INTERRUPTED)
    suspend fun requeueInterrupted()

    @Query("UPDATE jobs SET status = 'PAUSED', error = NULL WHERE status IN ('QUEUED', 'RUNNING')")
    suspend fun pauseAllActive()

    @Query("UPDATE jobs SET status = 'QUEUED', error = NULL WHERE status = 'PAUSED'")
    suspend fun resumeAllPaused()

    @Query("DELETE FROM segments WHERE jobId = :jobId")
    suspend fun deleteSegments(jobId: Long)

    // Segment persistence for resumable multi-connection HTTP downloads
    @Query("SELECT * FROM segments WHERE jobId = :jobId ORDER BY idx ASC")
    suspend fun getSegments(jobId: Long): List<SegmentEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSegments(segments: List<SegmentEntity>)

    @Query("UPDATE segments SET doneBytes = :doneBytes WHERE jobId = :jobId AND idx = :idx")
    suspend fun updateSegmentDone(jobId: Long, idx: Int, doneBytes: Long)
}

@Database(
    entities = [DownloadJob::class, SegmentEntity::class],
    version = 3,
    exportSchema = false
)
@TypeConverters(Converters::class)
abstract class GrabbitDatabase : RoomDatabase() {
    abstract fun jobDao(): JobDao
}

/** v1 -> v2: a per-job compress preset. Existing rows keep every value and get NULL (use the tab preset). */
val MIGRATION_1_2 = object : Migration(1, 2) {
    override fun migrate(db: SupportSQLiteDatabase) {
        db.execSQL("ALTER TABLE jobs ADD COLUMN compressPreset TEXT")
    }
}

/** v2 -> v3: which version of the server's file a partial download holds. Existing rows get NULL (size only). */
val MIGRATION_2_3 = object : Migration(2, 3) {
    override fun migrate(db: SupportSQLiteDatabase) {
        db.execSQL("ALTER TABLE jobs ADD COLUMN resumeTag TEXT")
    }
}
