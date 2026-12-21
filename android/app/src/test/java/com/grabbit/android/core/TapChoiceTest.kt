package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TapChoiceTest {
    private val page = "https://playlist-site.example/playlists/10001/sample-video/?video=sample"
    private val generic = "https://example.com/watch/42"
    private val full = "https://st1.example.com/get_file/7/abc/12000/12345/12345_720p.mp4/?t=1"
    private val preview = "https://st1.example.com/get_file/7/abc/12000/12345/12345_preview.mp4/"

    @Test
    fun bVideoSrcWinsAndKeepsPageAsReferer() {
        val d = BrowserCompat.decideTap(full, page, recorded = listOf("https://x.com/other.mp4"))
        assertEquals('b', d.step)
        assertEquals(BrowserCompat.VideoTapPlan.Direct(full), d.plan)
    }

    @Test
    fun bHttpSrcWithoutMediaExtensionStillCounts() {
        val d = BrowserCompat.decideTap("https://cdn.example.com/stream?id=4", page)
        assertEquals('b', d.step)
    }

    @Test
    fun cRecordedRequestWhenSrcIsBlobOrEmpty() {
        assertEquals('c', BrowserCompat.decideTap("blob:https://playlist-site.example/x", page, recorded = listOf(full)).step)
        val d = BrowserCompat.decideTap("", page, recorded = listOf(full))
        assertEquals(BrowserCompat.VideoTapPlan.Direct(full), d.plan)
    }

    @Test
    fun previewNeverBeatsFullVideo() {
        // newest first: the preview was requested last
        val d = BrowserCompat.decideTap(null, page, recorded = listOf(preview, full))
        assertEquals(BrowserCompat.VideoTapPlan.Direct(full), d.plan)
        // a preview src is not used directly either
        val d2 = BrowserCompat.decideTap(preview, page, recorded = listOf(full))
        assertEquals('c', d2.step)
        assertEquals(BrowserCompat.VideoTapPlan.Direct(full), d2.plan)
        // a preview alone is not a download
        assertEquals('d', BrowserCompat.decideTap(preview, page, recorded = listOf(preview)).step)
    }

    @Test
    fun getVideoPreviewIsIgnoredForTheFullSource() {
        val pv = "https://playlist-site.example/get_video/12/0123456789abcdef/205000/205555/205555_preview.mp4/"
        val fv = "https://st43.playlist-site.example/get_video/12/0123456789abcdef/205000/205555/205555_1080p.mp4/"
        assertEquals(fv, BrowserCompat.chooseRecorded(listOf(pv, fv), pv, page))
        assertNull(BrowserCompat.chooseRecorded(listOf(pv), null, page))
    }

    @Test
    fun recordedChoiceOrdering() {
        val low = "https://c.example.com/get_file/1/a/1_480p.mp4/"
        val high = "https://c.example.com/get_file/1/a/1_1080p.mp4/"
        val hls = "https://c.example.com/v/index.m3u8"
        val seg = "https://c.example.com/v/seg-3.mp4"
        assertEquals(high, BrowserCompat.chooseRecorded(listOf(seg, low, hls, high)))
        assertEquals(low, BrowserCompat.chooseRecorded(listOf(low, hls)))
        assertEquals(hls, BrowserCompat.chooseRecorded(listOf(seg, hls)))
        assertEquals(low, BrowserCompat.chooseRecorded(listOf(high, low), src = low))
        assertNull(BrowserCompat.chooseRecorded(listOf(seg, "https://c.example.com/a.js")))
        // equal quality: the newest (first) wins
        val a = "https://c.example.com/a.mp4"
        val b = "https://c.example.com/b.mp4"
        assertEquals(a, BrowserCompat.chooseRecorded(listOf(a, b)))
    }

    @Test
    fun genericSiteKeepsEarlierBehaviour() {
        // src is direct only with a media extension; recorded requests are not used
        assertEquals(BrowserCompat.VideoTapPlan.Direct("https://cdn.example.com/v.mp4"), BrowserCompat.decideTap("https://cdn.example.com/v.mp4", generic).plan)
        assertEquals(BrowserCompat.VideoTapPlan.Direct("https://cdn.example.com/stream?id=4"), BrowserCompat.decideTap("https://cdn.example.com/stream?id=4", generic).plan)
        assertTrue(BrowserCompat.decideTap(null, generic, recorded = listOf(full)).plan is BrowserCompat.VideoTapPlan.Page)
        // the reported KVS/OpenPlayer page turns the new steps on
        assertEquals('c', BrowserCompat.decideTap(null, generic, recorded = listOf(full), kvsPage = true).step)
        assertEquals('b', BrowserCompat.decideTap("https://cdn.example.com/stream?id=4", generic, kvsPage = true).step)
    }

    @Test
    fun dPageWhenNothingElse() {
        val d = BrowserCompat.decideTap("blob:x", page)
        assertEquals('d', d.step)
        assertTrue(d.plan is BrowserCompat.VideoTapPlan.Page)
        assertEquals(page, (d.plan as BrowserCompat.VideoTapPlan.Page).url)
    }

    @Test
    fun kvsLookingPageNoLongerForcesPageWhenMediaIsKnown() {
        val kvsPage = "https://example.com/videos/123/slug/"
        assertEquals('b', BrowserCompat.decideTap("https://cdn.example.com/v.mp4", kvsPage).step)
        assertEquals('c', BrowserCompat.decideTap(null, kvsPage, recorded = listOf(full)).step)
        assertEquals('d', BrowserCompat.decideTap(null, kvsPage).step)
    }

    @Test
    fun elementSrcWinsOnListingPage() {
        val listing = "https://example.com/models/jane/"
        val link = "https://example.com/videos/9/other/"
        val src = "https://cdn.example.com/card.mp4"
        val d = BrowserCompat.decideTap(src, listing, link, recorded = listOf(full))
        assertEquals('b', d.step)
        assertEquals(BrowserCompat.VideoTapPlan.Direct(src), d.plan)
    }

    @Test
    fun playlistVideoQueryIsAKvsVideoPage() {
        assertTrue(BrowserCompat.isKvsVideoPage(page))
        assertFalse(BrowserCompat.isKvsVideoPage("https://playlist-site.example/playlists/10001/sample-video/"))
    }

    @Test
    fun getFileUrlsCountAsMedia() {
        assertTrue(SniffFilter.isMediaUrl(full))
        assertTrue(SniffFilter.isMediaUrl("https://x.com/get_file/1/2/3/4/5/"))
        assertEquals("mp4", SniffFilter.extOf(full))
        assertFalse(SniffFilter.isMediaUrl("https://x.com/app.js"))
        assertFalse(SniffFilter.isMediaUrl("blob:https://x.com/1"))
        assertTrue(SniffFilter.isTeaser("https://x.com/a/movie_trailer.mp4"))
    }

    @Test
    fun elementSrcBeatsRecordedOnAnyPage() {
        val own = "https://cdn.example.com/main.mp4"
        val d = BrowserCompat.decideTap(own, generic, recorded = listOf("https://cdn.example.com/other_1080p.mp4"))
        assertEquals('b', d.step)
        assertEquals(BrowserCompat.VideoTapPlan.Direct(own), d.plan)
    }

    @Test
    fun adHostSrcIsNotTakenAsElementSrc() {
        val ad = "https://a.doubleclick.net/ad.mp4"
        assertTrue(BrowserCompat.decideTap(ad, generic).plan !is BrowserCompat.VideoTapPlan.Direct)
    }

    @Test
    fun largestKnownProgressiveFileWins() {
        val small = "https://c.example.com/ad_1080p.mp4"
        val big = "https://c.example.com/main.mp4"
        assertEquals(big, BrowserCompat.chooseRecorded(listOf(small, big), sizes = mapOf(small to 100L, big to 5000L)))
        assertEquals(small, BrowserCompat.chooseRecorded(listOf(small, big)))
    }
}
