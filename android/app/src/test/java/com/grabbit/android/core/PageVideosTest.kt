package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PageVideosTest {
    private val page = "https://videos.example/models/someone/"

    @Test
    fun onlyThisPagesVideosWithoutPreviewsOrRepeats() {
        fun row(url: String, on: String = page) = url to on
        val found = listOf(
            row("https://videos.example/get_video/1/aaa/1/7/7_720p.mp4/"),
            row("https://videos.example/get_video/2/bbb/1/7/7_720p.mp4/"),
            row("https://videos.example/get_video/1/ccc/1/8/8_preview.mp4/"),
            row("https://videos.example/clips/trailer.mp4"),
            row("https://videos.example/clips/other-page.mp4", "https://videos.example/"),
            row("https://cdn.example/a/index.m3u8", "$page#t"),
            row("https://cdn.example/b/index.m3u8")
        )
        val shown = PageVideos.onPage(found, page, { it.first }, { it.second }).map { it.first }
        assertEquals(listOf(found[0].first, found[5].first, found[6].first), shown)
    }

    @Test
    fun buttonsOfAPageState() {
        assertEquals("listing", PageVideos.buttons("""{"pills":"listing"}"""))
        assertEquals("video listing", PageVideos.buttons("""{"pills":"video listing"}"""))
        assertEquals("", PageVideos.buttons("""{"pills":"none (not KVS-shaped)"}"""))
        assertNull(PageVideos.buttons("""{"error":"x"}"""))
    }
}
