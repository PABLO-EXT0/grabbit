package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class StorageCaptureTest {
    private val page = "https://playlist-site.example/playlists/1/x/?video=a"
    private val get = "https://playlist-site.example/get_video/28/abc/1/2/2_720p.mp4/?v-acctoken=S"
    private val st = "https://st43.playlist-site.example/remote_control.php?file=OPAQUE&acctoken=T"

    @Test fun acceptsOnlySameSiteStorageHosts() {
        assertTrue(StorageCapture.isStorageUrl(st, page))
        assertTrue(StorageCapture.isStorageUrl("https://st7.playlist-site.example/x/file.mp4", page))
        assertTrue(StorageCapture.isStorageUrl("https://cdn.playlist-site.example/remote_control.php?file=a", page))
        assertFalse(StorageCapture.isStorageUrl("https://st43.evil.com/remote_control.php?file=a", page)) // other site
        assertFalse(StorageCapture.isStorageUrl("https://cdn.playlist-site.example/a.js", page))
        assertFalse(StorageCapture.isStorageUrl("https://static.playlist-site.example/a.mp4", page)) // "st" but no digits
        assertFalse(StorageCapture.isStorageUrl(get, page)) // the signed link itself
        assertFalse(StorageCapture.isStorageUrl("ftp://st1.playlist-site.example/a", page))
        assertFalse(StorageCapture.isStorageUrl(null, page))
    }

    @Test fun firstAfterTriggerWithinWindowWins() {
        val c = StorageCapture.Capture(1, page, 1_000)
        assertFalse(c.offer(st, 999)) // before the trigger: the player's own request
        assertFalse(c.offer("https://st1.other.com/remote_control.php", 1_100))
        assertTrue(c.offer(st, 1_200))
        assertFalse(c.offer("https://st44.playlist-site.example/remote_control.php?file=b", 1_300)) // only the first
        assertEquals(st, c.result.getCompleted())
    }

    @Test fun windowExpires() {
        val c = StorageCapture.Capture(1, page, 1_000)
        assertFalse(c.offer(st, 1_000 + StorageCapture.WINDOW_MS + 1))
        assertFalse(c.result.isCompleted)
        assertTrue(c.offer(st, 1_000 + StorageCapture.WINDOW_MS))
    }

    @Test fun globalHookOnlyWhenArmed() {
        assertFalse(StorageCapture.onRequest(st))
        val c = StorageCapture.Capture(2, page, 0, { 5L })
        StorageCapture.arm(c)
        assertTrue(StorageCapture.onRequest(st))
        StorageCapture.disarm(c)
        assertFalse(StorageCapture.onRequest(st))
    }

    @Test fun stallRules() {
        assertNull(InBrowser.stallReason(false, 10_000, ""))
        assertTrue(InBrowser.stallReason(false, 30_001, "fetching video page")!!.contains("fetching video page"))
        assertNull(InBrowser.stallReason(true, 60_000, "downloading"))
        assertTrue(InBrowser.stallReason(true, 91_000, "")!!.contains("stopped sending data"))
        assertEquals("why", InBrowser.failureText(0, "stalled", "why"))
    }

    @Test fun resolverChecksJobNonceAndTab() {
        var top: String? = page
        val r = InBrowser.Resolver(5, "n", page) { top }
        assertFalse(r.resolved(6, "n", get, ""))
        assertFalse(r.resolved(5, "bad", get, ""))
        top = "https://other.test/"
        assertFalse(r.resolved(5, "n", get, ""))
        top = page
        assertTrue(r.resolved(5, "n", get, ""))
        assertEquals(get, r.result.getCompleted().url)
        val r2 = InBrowser.Resolver(5, "n", page) { top }
        r2.resolved(5, "n", "https://evil.test/get_video/x/", "")
        assertNull(r2.result.getCompleted().url)
        val r3 = InBrowser.Resolver(5, "n", page) { top }
        r3.resolved(5, "n", "", "bot check")
        assertEquals("bot check", r3.result.getCompleted().error)
    }

    @Test fun getVideoJobsStillRouteToTheBrowser() {
        assertTrue(InBrowser.routes(get, page))
    }
}
