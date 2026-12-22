package com.grabbit.android.ui

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.common.breaksWord
import com.grabbit.android.ui.screens.buildPlaylistGroups
import com.grabbit.android.ui.screens.settingMatches
import com.grabbit.android.ui.stage.Leader
import com.grabbit.android.ui.stage.Words
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class JoinedUpTest {
    private fun job(id: Long, folder: String = "Downloads/Grabbit", url: String = "https://a.example/$id.mp4") =
        DownloadJob(id = id, url = url, title = "Clip $id", destDir = folder, status = JobStatus.QUEUED)

    @Test fun `a site keeps its colours however it is written`() {
        assertEquals(Leader.tone("example.com"), Leader.tone("www.Example.com"))
        assertTrue((1..20).map { Leader.tone("site$it.example") }.distinct().size > 1)
    }

    @Test fun `a title is only too big when a word is cut`() {
        val name = "release-notes-2026.zip"
        assertTrue(breaksWord(name, listOf(19, name.length)))   // "release-notes-2026." then "zip"
        assertFalse(breaksWord(name, listOf(8, name.length)))   // after a hyphen
        assertFalse(breaksWord("night ferry", listOf(6, 11)))
        assertFalse(breaksWord("ferry", listOf(5)))
    }

    @Test fun `short facts wrap only at the commas`() {
        assertEquals("35%, 2.0\u00A0MB/\u2060s, 3:27\u00A0left", Words.unbroken("35%, 2.0 MB/s, 3:27 left"))
        val error = "The site refused the request and will not say why"
        assertEquals(error, Words.unbroken(error))
    }

    @Test fun `playlist downloads are named after their folder`() {
        val groups = buildPlaylistGroups(
            listOf(job(1, "Slow Evenings"), job(2, "Slow Evenings"), job(3, "Only one"), job(4), job(5)),
        )
        assertEquals(setOf("Slow Evenings", "Only one", "a.example"), groups.map { it.title }.toSet())
        assertEquals("2 videos from a.example", groups.first { it.title == "Slow Evenings" }.subtitle)
    }

    @Test fun `settings search needs every word`() {
        val words = "wi-fi wifi only metered network"
        assertTrue(settingMatches("", words))
        assertTrue(settingMatches(" WiFi only ", words))
        assertFalse(settingMatches("wifi clipboard", words))
    }
}
