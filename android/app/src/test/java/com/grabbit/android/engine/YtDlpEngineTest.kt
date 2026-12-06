package com.grabbit.android.engine

import com.grabbit.android.core.BrowserSession
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Quality
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import com.grabbit.android.service.DownloadManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class YtDlpEngineTest {
    private fun job(url: String, title: String) = DownloadJob(url = url, title = title, destDir = "")

    @Test fun errorLineWinsOverEarlierWarnings() {
        val raw = "WARNING: [x] Failed to download m3u8 information: HTTP Error 412\nERROR: [x] 1: No video formats\n"
        assertEquals("ERROR: [x] 1: No video formats", YtDlpEngine.errorMessage(raw))
        assertEquals("boom", YtDlpEngine.errorMessage("boom"))
        assertEquals(YtDlpEngine.SIGN_IN, YtDlpEngine.errorMessage("ERROR: [youtube] x: Sign in to confirm you’re not a bot."))
        assertEquals("Download failed", YtDlpEngine.errorMessage(null))
        assertTrue(YtDlpEngine.errorMessage("ERROR: This video is DRM protected").startsWith("Protected content"))
    }

    @Test fun placeholderTitlesDoNotRenameTheVideo() {
        assertNull(YtDlpEngine.chosenTitle(job("https://example.test/watch?v=1", "watch")))
        assertNull(YtDlpEngine.chosenTitle(job("https://example.test/a", "https://example.test/a")))
        assertEquals("01 - First", YtDlpEngine.chosenTitle(job("https://example.test/watch?v=1", "01 - First")))
    }

    @Test fun missingFragmentsAbortAndNamesAreByteLimited() {
        val command = YtDlpEngine.buildRequest(job("https://example.test/a", "a"), File("/w")).buildCommand()
        assertTrue("--abort-on-unavailable-fragments" in command)
        assertTrue("/w/%(title).100B.%(ext)s" in command)
    }

    @Test fun longNamesKeepTheirExtensionAndFitTheFileSystem() {
        for (title in listOf("a".repeat(400), "ビ".repeat(200), "😀".repeat(100))) {
            val name = Categories.safeFileName("$title.mp4")
            assertTrue(name.endsWith(".mp4"))
            assertTrue(name.toByteArray().size <= 180)
            assertEquals(name, String(name.toByteArray()))
        }
    }

    @Test
    fun javaScriptRuntimeIsPassedToYtDlp() {
        val request = com.yausername.youtubedl_android.YoutubeDLRequest("http://127.0.0.1/v")
        YtDlpEngine.addJsRuntime(request, "/lib")
        assertTrue(request.buildCommand().containsAll(listOf("--js-runtimes", "quickjs:/lib/libqjs.so")))
    }

    @Test fun audioOnlyExtractsAndSkipsTheVideoChoices() {
        val job = job("https://example.test/a", "a").copy(maxHeight = Quality.AUDIO)
        val command = YtDlpEngine.buildRequest(job, File("/w")).buildCommand()
        assertTrue(command.containsAll(listOf("-x", "--audio-format", "m4a", "bestaudio/best")))
        assertTrue("-S" !in command && "--merge-output-format" !in command)
    }

    @Test fun theBrowserSessionMarkerIsNeverSent() {
        val job = job("https://example.test/a", "a").copy(headersJson = """{"${BrowserSession.HEADER}":"1"}""")
        val command = YtDlpEngine.buildRequest(job, File("/w"), File("/c/cookies.txt")).buildCommand()
        assertTrue(command.none { BrowserSession.HEADER in it })
        assertTrue(command.containsAll(listOf("--cookies", "/c/cookies.txt")))
    }

    @Test fun audioFromAPlainVideoFileGoesThroughYtDlp() {
        val url = "https://example.test/clip.mp4?x=1"
        assertEquals(JobKind.STREAM, DownloadManager.kindFor(url, JobKind.FILE, Quality.AUDIO))
        assertEquals(JobKind.FILE, DownloadManager.kindFor(url, JobKind.FILE, null))
        assertEquals(JobKind.FILE, DownloadManager.kindFor("https://example.test/a.mp3", JobKind.FILE, Quality.AUDIO))
    }
}
