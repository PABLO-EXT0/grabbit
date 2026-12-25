package com.grabbit.android.core

import android.content.Context
import android.content.Intent
import android.net.Uri
import com.grabbit.android.data.model.DownloadJob

/**
 * Handing finished downloads to PABLO's other apps: VidSize, Boxcar and Cueform. Standard sharing,
 * aimed at the one app. Each package here is also listed in the manifest's `queries`.
 */
object Handoff {
    enum class App(
        val label: String,
        /** What it takes, for the person. */
        val takes: String,
        /** The type it is told; it only shows up for types its own filter lists. */
        val mime: String,
        val get: String,
        val packages: List<String>,
    ) {
        VIDSIZE("VidSize", "videos", "video/*", "https://github.com/PABLO-EXT0/VidSize/releases", listOf("com.vidsize.app")),
        BOXCAR("Boxcar", "any file", "*/*", "https://github.com/PABLO-EXT0/Boxcar/releases", listOf("com.boxcar.app")),
        CUEFORM(
            "Cueform", "music", "audio/*", "https://github.com/PABLO-EXT0/Cueform/releases",
            // The second is the name installs from before the app was called Cueform keep.
            listOf("com.cueform", "com.agmusic.app"),
        ),
        ;

        fun accepts(category: String, name: String): Boolean = when (this) {
            VIDSIZE -> category == "Video"
            BOXCAR -> true
            CUEFORM -> name.substringAfterLast('.', "").lowercase() in SONGS
        }

        /** The finished ones among [jobs] that this app can use. */
        fun fitting(jobs: List<DownloadJob>): List<DownloadJob> = jobs.filter { job ->
            val path = job.filePath ?: return@filter false
            accepts(JobList.categoryOf(job), path.substringAfterLast('/'))
        }
    }

    private val SONGS = setOf("aac", "flac", "m4a", "mp3", "ogg", "opus", "wav")

    fun installed(context: Context, app: App): String? = app.packages.firstOrNull { name ->
        runCatching { context.packageManager.getPackageInfo(name, 0) }.isSuccess
    }

    /** Returns what went wrong, or null. */
    fun send(context: Context, app: App, packageName: String, paths: List<String>): String? {
        val send = Files.sendIntent(context, paths) ?: return Files.NOT_FOUND
        send.setPackage(packageName).setType(app.mime).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(send) }.exceptionOrNull()
            ?.let { "${app.label} did not take it. Update ${app.label} and try again." }
    }

    fun get(context: Context, app: App): String? {
        val page = Intent(Intent.ACTION_VIEW, Uri.parse(app.get)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(page) }.exceptionOrNull()?.let { "No browser could open ${app.get}" }
    }
}
