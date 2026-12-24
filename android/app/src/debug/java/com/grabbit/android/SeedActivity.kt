package com.grabbit.android

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Shader
import android.os.Bundle
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.stage.Pictures
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import java.io.File
import kotlin.math.sin

/** Fills the list with sample downloads from a server on the computer the emulator runs on. */
class SeedActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val set = intent.getStringExtra("set") ?: "three"
        val app = application as GrabbitApp
        runBlocking(Dispatchers.IO) {
            val dao = app.database.jobDao()
            app.downloadManager.pauseAll()
            delay(400)
            app.downloadManager.removeAll(dao.getAll().map { it.id })
            delay(400)
            app.settingsRepository.setMaxConcurrent(if (set == "many") 5 else 3)
            app.settingsRepository.setSpeedPreset("full")
            fun job(title: String, site: String, mb: Int, rate: Int, status: JobStatus = JobStatus.QUEUED, percent: Float = 0f, error: String? = null, ext: String = "mp4", refuse: Boolean = false) = DownloadJob(
                url = "http://10.0.2.2:8000/${title.filter { it.isLetterOrDigit() }}.$ext?size=${mb * 1_000_000L}&rate=$rate" + if (refuse) "&refuse=1" else "",
                title = title, destDir = "Downloads/Grabbit", kind = JobKind.FILE, status = status, segments = 6,
                totalBytes = mb * 1_000_000L, downloadedBytes = (mb * 10_000L * percent).toLong(), progressPercent = percent,
                pageUrl = "https://$site/watch", error = error,
                filePath = if (status == JobStatus.DONE) "Downloads/Grabbit/Video/$title.$ext" else null,
            )
            val film = listOf(
                job("Night drive through Tokyo", "vimeo.com", 900, 1_300_000),
                job("How volcanoes wake up", "youtube.com", 380, 900_000),
                job("Rain on the window, two hours", "youtube.com", 1400, 700_000),
                job("Halden live at the Dome, the whole evening with the encore, the interviews and the long walk home", "soundcloud.com", 700, 260_000),
                job("ubuntu-26.10-desktop-amd64.iso", "releases.ubuntu.com", 6100, 1_600_000, ext = "iso"),
            )
            val list = when (set) {
                "one" -> film.take(1)
                "three" -> film.take(3) + listOf(
                    job("Street food marathon: Osaka", "twitch.tv", 700, 1, JobStatus.PAUSED, 41f),
                    job("Glacier from above", "vimeo.com", 700, 1, JobStatus.FAILED, 12f, "The site refused the download (403)", refuse = true),
                )
                else -> film + job("Street food marathon: Osaka", "twitch.tv", 700, 1, JobStatus.PAUSED, 41f) +
                    job("Glacier from above", "vimeo.com", 700, 1, JobStatus.FAILED, 12f, "The site refused the download (403)", refuse = true) +
                    (1..1500).map { job("Episode $it of a very long series", listOf("vimeo.com", "archive.org", "youtube.com")[it % 3], 100 + it, 500_000) }
            } + listOf("Ocean swell at golden hour", "Pottery wheel basics", "Above the clouds", "Slow tide").mapIndexed { i, t ->
                job(t, listOf("youtube.com", "vimeo.com", "archive.org", "soundcloud.com")[i], 120 * (i + 1), 1, JobStatus.DONE, 100f, ext = if (i == 3) "mp3" else "mp4")
            }
            val folder = File(cacheDir, "pictures").apply { mkdirs() }
            for ((i, one) in list.withIndex()) {
                val id = dao.insert(one)
                if (i < 12 && !one.url.contains(".iso") && !one.url.contains(".mp3")) {
                    File(folder, Pictures.key(one.copy(id = id)) + ".jpg").outputStream().use { picture(i).compress(Bitmap.CompressFormat.JPEG, 90, it) }
                }
            }
            app.downloadManager.pumpQueue()
        }
        finish()
    }

    /** Hills under a sky, a different one each time. */
    private fun picture(seed: Int): Bitmap {
        val w = 960
        val h = 540
        val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val hue = seed * 67f % 360
        fun tone(turn: Float, s: Float, v: Float) = Color.HSVToColor(floatArrayOf((hue + turn) % 360, s, v))
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        paint.shader = LinearGradient(0f, 0f, 0f, h * 0.8f, tone(0f, 0.75f, 0.35f), tone(50f, 0.6f, 1f), Shader.TileMode.CLAMP)
        canvas.drawPaint(paint)
        paint.shader = null
        paint.color = tone(80f, 0.25f, 1f)
        canvas.drawCircle(w * (0.25f + 0.13f * (seed % 5)), h * 0.38f, 62f, paint)
        for (layer in 0..4) {
            paint.color = tone(170f + layer * 14, 0.55f, 0.62f - layer * 0.12f)
            val hill = Path().apply {
                moveTo(0f, h.toFloat())
                for (x in 0..w step 8) lineTo(x.toFloat(), h * (0.5f + layer * 0.1f) + 34f * sin(x * (0.006f + layer * 0.002f) + seed * 2f + layer) + 13f * sin(x * 0.021f + layer * 3))
                lineTo(w.toFloat(), h.toFloat())
            }
            canvas.drawPath(hill, paint)
        }
        return bitmap
    }
}
