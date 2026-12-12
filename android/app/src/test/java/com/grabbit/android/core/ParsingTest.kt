package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ParsingTest {
    @Test fun linksFromPastedText() {
        val text = "see https://a.test/1, and https://a.test/2.\nexample.test/watch?v=3\nhttps://a.test/1\njust words\nfile.mp4 please"
        assertEquals(listOf("https://a.test/1", "https://a.test/2", "https://example.test/watch?v=3"), Links.extract(text))
        assertEquals(emptyList<String>(), Links.extract("hello"))
    }

    @Test fun chosenQualityBeatsTheDefault() {
        assertEquals(720, Quality.resolve(null, 720))
        assertNull(Quality.resolve(Quality.BEST, 720))
        assertEquals(Quality.AUDIO, Quality.resolve(Quality.AUDIO, 720))
    }

    @Test fun progressLines() {
        assertEquals(
            LineProgress(120L * 1048576, 2L * 1048576),
            Progress.parse("[download]  45.2% of  120.00MiB at    2.00MiB/s ETA 00:31")
        )
        assertEquals(LineProgress(1024, null), Progress.parse("[download]   1.0% of ~   1.00KiB at  Unknown B/s ETA Unknown (frag 1/9)"))
        assertEquals(LineProgress(null, null), Progress.parse("[Merger] Merging formats into x of 3MiB"))
        assertEquals("0:30 left", Progress.timeLeft(70, 100, 1))
        assertEquals("1:00:00 left", Progress.timeLeft(0, 3600, 1))
        assertNull(Progress.timeLeft(0, -1, 10))
    }

    @Test fun cookieFileStaysOnTheLinksHost() {
        val file = BrowserSession.cookieFile("https://www.a.test:443/v?x=1", "sid=abc; theme=a=b; junk")!!
        assertTrue(file.startsWith("# Netscape HTTP Cookie File\n"))
        assertTrue("www.a.test\tFALSE\t/\tTRUE\t0\tsid\tabc\n" in file)
        assertTrue(".a.test\tTRUE\t/\tTRUE\t0\tsid\tabc\n" in file)
        assertTrue("\ttheme\ta=b\n" in file)
        assertEquals(5, file.trim().lines().size)
        assertNull(BrowserSession.cookieFile("https://a.test/", null))
        assertNull(BrowserSession.cookieFile("https://a.test/", "a=1\nevil\tx"))
    }

    @Test fun facebookCookiesMatchWwwAndBareHost() {
        val file = BrowserSession.cookieFile("https://www.facebook.com/watch/?v=1", "c_user=1; xs=2")!!
        assertTrue("www.facebook.com\tFALSE\t/\tTRUE\t0\tc_user\t1\n" in file)
        assertTrue(".facebook.com\tTRUE\t/\tTRUE\t0\txs\t2\n" in file)
        assertTrue(".www.facebook.com" !in file)
        assertEquals(listOf("localhost" to "FALSE"), BrowserSession.cookieDomains("localhost"))
    }

    @Test fun cookieDomainsNeverWidenToPublicSuffix() {
        assertEquals(
            listOf("www.facebook.com" to "FALSE", ".facebook.com" to "TRUE"),
            BrowserSession.cookieDomains("www.facebook.com"),
        )
        assertEquals(listOf("m.co.uk" to "FALSE"), BrowserSession.cookieDomains("m.co.uk"))
        assertEquals(listOf("www.co.uk" to "FALSE"), BrowserSession.cookieDomains("www.co.uk"))
        assertEquals(
            listOf("www.a.test" to "FALSE", ".a.test" to "TRUE"),
            BrowserSession.cookieDomains("www.a.test"),
        )
    }

    @Test fun historyAndBookmarks() {
        val a = Page("https://a.test/", "A")
        val b = Page("https://b.test/", "B")
        assertEquals(listOf(a, b), BrowserData.visited(listOf(b, a), a))
        assertEquals(listOf(a), BrowserData.visited(listOf(a), a.copy(title = "")))
        assertEquals(emptyList<Page>(), BrowserData.visited(emptyList(), Page("about:blank", "")))
        assertEquals(200, (1..250).fold(emptyList<Page>()) { h, i -> BrowserData.visited(h, Page("https://a.test/$i", "")) }.size)
        assertEquals(listOf(a), BrowserData.toggle(emptyList(), a))
        assertEquals(emptyList<Page>(), BrowserData.toggle(listOf(a), a))
        assertEquals(listOf(a, b), BrowserData.decode(BrowserData.encode(listOf(a, b))))
        assertEquals(emptyList<Page>(), BrowserData.decode("not json"))
    }
}
