package com.grabbit.android.data.model

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

enum class JobKind {
    FILE,   // Direct HTTP(S) file via multi-segment OkHttp downloader
    STREAM, // HLS (.m3u8) / DASH (.mpd) via yt-dlp + FFmpeg
    YTDLP,  // Page URL / playlist entry extracted & downloaded via yt-dlp
    WEBVIEW, // Player-signed file fetched by the Browser tab's own WebView (pageUrl = the video page)
    TORRENT // A magnet link, fetched only through Underpass
}

enum class JobStatus {
    QUEUED,
    RUNNING,
    PAUSED,
    DONE,
    FAILED,
    CANCELLED
}

@Entity(tableName = "jobs")
data class DownloadJob(
    @PrimaryKey(autoGenerate = true)
    val id: Long = 0,
    val url: String,
    val title: String,
    val headersJson: String = "{}",
    val destDir: String,
    val filePath: String? = null,
    val kind: JobKind = JobKind.YTDLP,
    val status: JobStatus = JobStatus.QUEUED,
    val segments: Int = 8,
    val totalBytes: Long = -1L,
    val downloadedBytes: Long = 0L,
    val progressPercent: Float = 0f,
    val speedBytesPerSec: Long = 0L,
    val maxHeight: Int? = null,
    val pageUrl: String? = null,
    val categorize: Boolean = true,
    val error: String? = null,
    val createdAt: Long = System.currentTimeMillis(),
    /** CompressMode name chosen for this job's Compress-tab run; null means use the Compress tab preset. */
    val compressPreset: String? = null,
    /** "validator\nlink" of the file the saved ranges came from (ETag or Last-Modified), so a resume can tell. */
    val resumeTag: String? = null
)

@Entity(
    tableName = "segments",
    primaryKeys = ["jobId", "idx"],
    foreignKeys = [
        ForeignKey(
            entity = DownloadJob::class,
            parentColumns = ["id"],
            childColumns = ["jobId"],
            onDelete = ForeignKey.CASCADE
        )
    ],
    indices = [Index("jobId")]
)
data class SegmentEntity(
    val jobId: Long,
    val idx: Int,
    val startByte: Long,
    val stopByte: Long?, // exclusive; null if total size unknown
    val doneBytes: Long = 0L
)
