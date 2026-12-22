package com.grabbit.android.ui

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.stage.PictureAddress
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PictureAddressTest {
    private val preview = "https://i.ytimg.com/vi/abcDEF12-_3/hqdefault.jpg"

    @Test
    fun youtubePreviewFollowsFromTheId() {
        listOf(
            "https://www.youtube.com/watch?v=abcDEF12-_3&t=4",
            "https://youtu.be/abcDEF12-_3",
            "https://m.youtube.com/shorts/abcDEF12-_3",
            "https://www.youtube-nocookie.com/embed/abcDEF12-_3",
        ).forEach { assertEquals(it, preview, PictureAddress.youtube(it)) }
        assertNull(PictureAddress.youtube("https://notyoutube.com/watch?v=abcDEF12-_3"))
        assertNull(PictureAddress.youtube("https://www.youtube.com/watch?v=short"))
        assertNull(PictureAddress.youtube("not a link"))
    }

    @Test
    fun pageNamesItsPicture() {
        val html = """<head><meta name="twitter:image" content="/t.jpg">
            <meta content='/img/p.jpg?a=1&amp;b=2' property=og:image></head>"""
        assertEquals("https://a.example/img/p.jpg?a=1&b=2", PictureAddress.page(html, "https://a.example/v/1"))
        assertNull(PictureAddress.page("<meta property=\"og:title\" content=\"x\">", "https://a.example/"))
        assertNull(PictureAddress.page("<meta property=\"og:image\" content=\"data:image/png;base64,AA\">", "https://a.example/"))
    }

    @Test
    fun aSiteIsAskedOnlyWhileTheJobRuns() {
        val job = DownloadJob(url = "https://a.example/watch/1", title = "v", destDir = "d",
            kind = JobKind.YTDLP, status = JobStatus.RUNNING)
        assertEquals(job.url, PictureAddress.askable(job))
        JobStatus.entries.filter { it != JobStatus.RUNNING }.forEach {
            assertNull(PictureAddress.askable(job.copy(status = it)))
        }
        // A bare file link has no page to ask.
        assertNull(PictureAddress.askable(job.copy(kind = JobKind.FILE)))
        assertEquals("https://a.example/p", PictureAddress.askable(job.copy(kind = JobKind.FILE, pageUrl = "https://a.example/p")))
    }
}
