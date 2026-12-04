package com.grabbit.android.engine

import com.grabbit.android.core.Categories
import com.grabbit.android.data.model.DownloadJob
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
}
