package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class KvsPageTest {
    private val page = "https://www.playlist-site.example/videos/sample-video/"

    private fun json(vararg items: String) = """{"items":[${items.joinToString(",")}]}"""
    private fun item(title: String, referer: String, vararg variants: Pair<String, Int>) =
        """{"title":"$title","referer":"$referer","variants":[${variants.joinToString(",") { """{"url":"${it.first}","height":${it.second}}""" }}]}"""

    @Test fun parsesAValidItem() {
        val items = KvsPage.parse(json(item("Ruth", page, "https://cdn.x.com/a_480p.mp4/" to 480, "https://cdn.x.com/a_720p.mp4/" to 720)), page)
        assertEquals(1, items.size)
        assertEquals(2, items[0].variants.size)
        assertEquals(page, items[0].referer)
    }

    @Test fun dropsNonWebLinksAndForeignReferers() {
        val items = KvsPage.parse(
            json(
                item("a", page, "javascript:alert(1)" to 480, "file:///etc/passwd" to 720),
                item("b", "https://evil.example/videos/1/", "https://cdn.x.com/b.mp4" to 480),
                item("c", page, "https://cdn.x.com/c.mp4" to 480)
            ),
            page
        )
        assertEquals(listOf("c"), items.map { it.title })
    }

    @Test fun rejectsMalformedAndOversizedInput() {
        assertTrue(KvsPage.parse("not json", page).isEmpty())
        assertTrue(KvsPage.parse(null, page).isEmpty())
        assertTrue(KvsPage.parse(json(item("a", page, "https://x.com/a.mp4" to 480)), "about:blank").isEmpty())
        val many = json(*Array(500) { item("v$it", page, "https://x.com/$it.mp4" to 480) })
        assertEquals(KvsPage.MAX_ITEMS, KvsPage.parse(many, page).size)
    }

    @Test fun choosesBestWithinMaxHeight() {
        val items = KvsPage.parse(json(item("a", page, "https://x.com/lo.mp4" to 480, "https://x.com/hi.mp4" to 1080, "https://x.com/mid.mp4" to 720)), page)
        assertEquals("https://x.com/mid.mp4", KvsPage.choose(items, 720)[0].url)
        assertEquals("https://x.com/hi.mp4", KvsPage.choose(items, null)[0].url)
        assertEquals("https://x.com/lo.mp4", KvsPage.choose(items, 360)[0].url)
    }

    @Test fun numbersTitlesOnlyForBatches() {
        val a = item("One", page, "https://x.com/1.mp4" to 480)
        val b = item("Two/2", page, "https://x.com/2.mp4" to 480)
        val chosen = KvsPage.choose(KvsPage.parse(json(a, b), page), null)
        assertEquals(listOf("01 - One.mp4", "02 - Two_2.mp4"), chosen.map { it.title })
        assertEquals("One.mp4", KvsPage.choose(KvsPage.parse(json(a), page), null)[0].title)
    }

    @Test fun headersCarryRefererUaAndSameSiteCookiesOnly() {
        val own = KvsPage.Chosen("https://st1.playlist-site.example/get_file/a.mp4/", page, "a.mp4")
        val h = KvsPage.headers(own, "UA/1", "a=b")
        assertEquals(page, h["Referer"]); assertEquals("UA/1", h["User-Agent"]); assertEquals("a=b", h["Cookie"])
        val other = KvsPage.Chosen("https://cdn.other.net/a.mp4", page, "a.mp4")
        assertNull(KvsPage.headers(other, null, "a=b")["Cookie"])
        assertFalse(KvsPage.headers(other, null, null).containsKey("User-Agent"))
    }

    @Test fun slugVideoUrlsAreVideoPagesButListingSortsAreNot() {
        assertTrue(KvsResolver.isVideoUrl("https://www.playlist-site.example/videos/sample-video/"))
        assertTrue(KvsResolver.isVideoUrl("https://x.com/video/some-slug/"))
        assertTrue(KvsResolver.isVideoUrl("https://x.com/en/videos/12/clip/"))
        assertFalse(KvsResolver.isPrefetchUrl("https://www.playlist-site.example/videos/sample-video/"))
        assertFalse(KvsResolver.isPrefetchUrl("https://x.com/video/some-slug/"))
        assertTrue(KvsResolver.isPrefetchUrl("https://x.com/en/videos/12/clip/"))
        assertTrue(KvsResolver.isPrefetchUrl("https://x.com/playlists/1/a/?video=clip"))
        assertFalse(KvsResolver.isVideoUrl("https://x.com/videos/"))
        assertFalse(KvsResolver.isVideoUrl("https://x.com/videos/latest/"))
        assertFalse(KvsResolver.isVideoUrl("https://x.com/models/ruth/"))
    }

    @Test fun contentCheckOnlyForGenericOrForbidden() {
        assertTrue(KvsResolver.wantsContentCheck("ERROR: [generic] sample-video: Unable to download webpage: HTTP Error 403"))
        assertTrue(KvsResolver.wantsContentCheck("HTTP Error 403: Forbidden"))
        assertFalse(KvsResolver.wantsContentCheck("ERROR: [youtube] abc: Video unavailable"))
        assertFalse(KvsResolver.wantsContentCheck(null))
    }

    @Test fun challengeMessageNamesTheBrowserTab() {
        assertTrue(KvsResolver.CHALLENGE.contains("GrabBit's Browser tab"))
    }

    @Test fun permalinkItemsParseAndChooseWithoutVariants() {
        val j = """{"items":[{"title":"One","referer":"${page}?video=one","permalink":true,"variants":[]},{"title":"Two","referer":"${page}?video=two","permalink":true}]}"""
        val items = KvsPage.parse(j, page)
        assertEquals(2, items.size)
        assertTrue(items.all { it.permalink })
        val chosen = KvsPage.choose(items, 720)
        assertEquals("${page}?video=one", chosen[0].url)
        assertTrue(chosen[0].permalink)
        assertEquals("01 - One.mp4", chosen[0].title)
    }

    @Test fun capFitsAFullProfile() {
        assertTrue(KvsPage.MAX_ITEMS >= 500)
        val many = """{"items":[${(0 until 138).joinToString(",") { """{"title":"v$it","referer":"${page}?video=v$it","permalink":true}""" }}]}"""
        assertEquals(138, KvsPage.parse(many, page).size)
    }
}
