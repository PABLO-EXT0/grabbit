package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FacebookVideoUrlTest {
    private val id = "1492778386369681"
    private val canon = "https://www.facebook.com/watch/?v=$id"

    @Test fun watchWithVanityParamIsCanonicalized() {
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/watch/?v=$id&vanity=Plaannp&ref=x")))
        assertEquals(canon, facebookVideoUrl(listOf("https://m.facebook.com/watch?v=$id")))
    }

    @Test fun watchLiveWithV() {
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/watch/live/?v=$id&ref=watch_permalink")))
    }

    @Test fun vanityWatchPageRejected() {
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/Plaannp/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/Plaannp/live")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/live/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/live/?ref=notif")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/Plaannp")))
    }

    @Test fun videosPaths() {
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/Plaannp/videos/$id/")))
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/Plaannp/videos/some-title/$id?idorvanity=1")))
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/videos/$id")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/Plaannp/videos/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/Plaannp/videos/some-title")))
    }

    @Test fun reels() {
        assertEquals(canon, facebookVideoUrl(listOf("https://www.facebook.com/reel/$id?s=x")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/reel/")))
    }

    @Test fun shareAndFbWatch() {
        assertEquals("https://www.facebook.com/share/v/1AbCdEf/", facebookVideoUrl(listOf("https://www.facebook.com/share/v/1AbCdEf/?mibextid=x")))
        assertEquals("https://www.facebook.com/share/r/1AbCdEf/", facebookVideoUrl(listOf("https://facebook.com/share/r/1AbCdEf")))
        assertEquals("https://fb.watch/xYz12_a/", facebookVideoUrl(listOf("https://fb.watch/xYz12_a/")))
        assertNull(facebookVideoUrl(listOf("https://fb.watch/")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/share/p/1AbCdEf/")))
    }

    @Test fun firstCandidateWithIdWins() {
        val list = listOf(
            "https://www.facebook.com/watch/Plaannp/",
            "https://www.facebook.com/Plaannp/videos/1111111111/",
            "https://www.facebook.com/reel/2222222222"
        )
        assertEquals("https://www.facebook.com/watch/?v=1111111111", facebookVideoUrl(list))
    }

    @Test fun garbageAndOtherHostsRejected() {
        assertNull(facebookVideoUrl(emptyList()))
        assertNull(facebookVideoUrl(listOf("", "   ", "not a url", "javascript:alert(1)", "ftp://www.facebook.com/watch/?v=$id")))
        assertNull(facebookVideoUrl(listOf("https://evil.org/watch/?v=$id")))
        assertNull(facebookVideoUrl(listOf("https://facebook.com.evil.org/watch/?v=$id")))
        assertNull(facebookVideoUrl(listOf("https://video.fbcdn.net/v/a.mp4")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/?v=abc")))
        assertNull(facebookVideoUrl(listOf("https://www.facebook.com/watch/?v=" + "9".repeat(5000))))
    }
}
