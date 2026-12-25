package com.grabbit.android.engine

import com.grabbit.android.core.InBrowser
import com.grabbit.android.data.model.JobKind
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PageListingTest {
    private val url = "https://videos.example/models/someone/"

    private fun page(vararg answers: String?) = object : BrowserHandle {
        private var next = 0
        override val alive = true
        override fun topUrl() = url
        override suspend fun call(fn: String, vararg args: Any?): Any? = answers.getOrNull(next++)
    }

    @Test
    fun theLoadedPagesListBecomesAPlaylistItDownloadsItself() = runBlocking {
        val done = """{"title":"Someone","items":[
            {"title":"One","referer":"https://videos.example/videos/one/","permalink":true},
            {"title":"Two","referer":"https://videos.example/videos/two/","permalink":true}]}"""
        val list = PageListing.fetch(page("""{"busy":true}""", done), url, 10, setOf("https://videos.example/videos/two/"))!!
        assertEquals(listOf("One", "Two"), list.entries.map { it.title })
        assertTrue(list.entries.all { it.kind == JobKind.WEBVIEW })
        assertEquals(listOf(false, true), list.entries.map { it.alreadyDownloaded })
    }

    @Test
    fun aPageWithoutAListIsLeftToTheUsualWays() = runBlocking {
        assertNull(PageListing.fetch(page(null), url, 10, emptySet()))
    }

    @Test
    fun onlyAnotherFileCountsAsTheStorageLink() {
        val fresh = "https://videos.example/get_video/1/a/7_720p.mp4/"
        assertTrue(InBrowser.isStorageAnswer(206, "https://st1.example/remote_control.php?f=1", fresh))
        assertFalse(InBrowser.isStorageAnswer(206, "$fresh?rnd=1", fresh))
        assertFalse(InBrowser.isStorageAnswer(403, "https://st1.example/remote_control.php", fresh))
        assertEquals(
            InBrowser.TURNED_AWAY,
            InBrowser.failureText(200, "media", "NetworkError when attempting to fetch resource.")
        )
    }
}
