package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PageMediaLogTest {
    private val page = "https://s.test/videos/1/x/"

    @Test
    fun keepsOnlyTheNewestFiftyPerPageNewestFirst() {
        val log = PageMediaLog()
        for (i in 1..80) log.record(page, "https://c.test/v$i.mp4", atMs = i.toLong())
        val got = log.forPage(page)
        assertEquals(50, got.size)
        assertEquals("https://c.test/v80.mp4", got.first().url)
        assertEquals("https://c.test/v31.mp4", got.last().url)
    }

    @Test
    fun repeatRequestsRefreshInsteadOfDuplicating() {
        val log = PageMediaLog()
        log.record(page, "https://c.test/a.mp4", 1)
        log.record(page, "https://c.test/b.mp4", 2)
        log.record(page, "https://c.test/a.mp4", 3)
        assertEquals(listOf("https://c.test/a.mp4", "https://c.test/b.mp4"), log.forPage(page).map { it.url })
    }

    @Test
    fun ignoresNonMediaPiecesAndMissingPage() {
        val log = PageMediaLog()
        assertFalse(log.record(page, "https://c.test/app.js"))
        assertFalse(log.record(page, "https://c.test/seg-1.mp4"))
        assertFalse(log.record(null, "https://c.test/a.mp4"))
        assertTrue(log.record(page, "https://c.test/get_file/1/2/3/"))
        assertEquals(1, log.count(page))
    }

    @Test
    fun boundsThePagesAndNeverBorrowsFromOtherPages() {
        var now = 1_000L
        val log = PageMediaLog(maxPages = 3, clock = { now })
        for (i in 1..5) log.record("https://s.test/p$i/", "https://c.test/$i.mp4", now + i)
        assertEquals(0, log.count("https://s.test/p1/"))
        assertEquals(1, log.count("https://s.test/p5/"))
        // a page without its own requests gets none, not those of other pages of the same host
        now += 10
        assertTrue(log.forTap("https://s.test/new/").isEmpty())
        assertTrue(log.forTap("https://other.test/").isEmpty())
        // #fragment is the same page
        assertEquals(1, log.forTap("https://s.test/p5/#top").size)
    }

    @Test
    fun adHostMediaIsNotRecorded() {
        val log = PageMediaLog()
        assertFalse(log.record("https://p.example/v", "https://a.doubleclick.net/x.mp4"))
        assertTrue(log.record("https://p.example/v", "https://c.example.com/x.mp4"))
    }
}
