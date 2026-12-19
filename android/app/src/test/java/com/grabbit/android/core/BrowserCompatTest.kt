package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BrowserCompatTest {
    private val webViewUa =
        "Mozilla/5.0 (Linux; Android 13; Pixel 7 Build/TQ3A.230901.001; wv) AppleWebKit/537.36 " +
            "(KHTML, like Gecko) Version/4.0 Chrome/120.0.6099.144 Mobile Safari/537.36"

    @Test fun removesWebViewMarkerAndVersionToken() {
        assertEquals(
            "Mozilla/5.0 (Linux; Android 13; Pixel 7 Build/TQ3A.230901.001) AppleWebKit/537.36 " +
                "(KHTML, like Gecko) Chrome/120.0.6099.144 Mobile Safari/537.36",
            BrowserCompat.chromeMobileUserAgent(webViewUa)
        )
    }

    @Test fun leavesPlainChromeUserAgentAlone() {
        val chrome = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) " +
            "Chrome/120.0.0.0 Mobile Safari/537.36"
        assertEquals(chrome, BrowserCompat.chromeMobileUserAgent(chrome))
    }

    @Test fun handlesMarkerWithoutSpaceAndMultiPartVersion() {
        val ua = "Mozilla/5.0 (Linux; Android 10;wv) AppleWebKit/537.36 Version/4.0.1 Chrome/99 Mobile Safari/537.36"
        val out = BrowserCompat.chromeMobileUserAgent(ua)
        assertFalse(out.contains("wv"))
        assertFalse(out.contains("Version/"))
        assertTrue(out.contains("Chrome/99 Mobile Safari/537.36"))
    }

    @Test fun directMediaUrlAcceptsPlainMediaLinks() {
        assertEquals("https://cdn.example.com/v/a.mp4?token=1", VideoBridge.directMediaUrl("https://cdn.example.com/v/a.mp4?token=1"))
        assertEquals("http://x.org/live/index.m3u8", VideoBridge.directMediaUrl(" http://x.org/live/index.m3u8 "))
        assertEquals("https://x.org/a.WEBM#t=3", VideoBridge.directMediaUrl("https://x.org/a.WEBM#t=3"))
    }

    @Test fun directMediaUrlRejectsBlobEmptyAndNonMedia() {
        assertNull(VideoBridge.directMediaUrl("blob:https://www.facebook.com/1234-abcd"))
        assertNull(VideoBridge.directMediaUrl(""))
        assertNull(VideoBridge.directMediaUrl(null))
        assertNull(VideoBridge.directMediaUrl("https://www.facebook.com/watch/?v=123456"))
        assertNull(VideoBridge.directMediaUrl("https://x.org/page.html?file=a.mp4"))
        assertNull(VideoBridge.directMediaUrl("javascript:alert(1).mp4"))
        assertNull(VideoBridge.directMediaUrl("file:///sdcard/a.mp4"))
    }

    @Test fun cleanSrcRejectsOversizedAndWhitespaceInput() {
        assertNull(VideoBridge.cleanSrc("   "))
        assertNull(VideoBridge.cleanSrc("https://x.org/a b.mp4"))
        assertNull(VideoBridge.cleanSrc("https://x.org/" + "a".repeat(5000)))
        assertEquals("blob:https://x.org/1", VideoBridge.cleanSrc("blob:https://x.org/1"))
    }
}

class BrowserUserAgentModeTest {
    private val webViewUa =
        "Mozilla/5.0 (Linux; Android 13; Pixel 7 Build/TQ3A; wv) AppleWebKit/537.36 " +
            "(KHTML, like Gecko) Version/4.0 Chrome/120.0.6099.144 Mobile Safari/537.36"

    @Test fun desktopUaReusesChromeVersionAndDropsMobile() {
        val ua = BrowserCompat.desktopChromeUserAgent(webViewUa)
        assertEquals(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) " +
                "Chrome/120.0.6099.144 Safari/537.36",
            ua
        )
        assertFalse(ua.contains("Mobile"))
        assertFalse(ua.contains("Android"))
    }

    @Test fun desktopUaFallsBackWithoutChromeToken() {
        assertTrue(BrowserCompat.desktopChromeUserAgent("weird").contains("Chrome/120.0.0.0"))
    }

    @Test fun userAgentForPicksPerMode() {
        assertEquals(webViewUa, BrowserCompat.userAgentFor(UserAgentMode.WEBVIEW_DEFAULT, webViewUa))
        assertEquals(
            BrowserCompat.chromeMobileUserAgent(webViewUa),
            BrowserCompat.userAgentFor(UserAgentMode.CHROME_MOBILE, webViewUa)
        )
        assertEquals(
            BrowserCompat.desktopChromeUserAgent(webViewUa),
            BrowserCompat.userAgentFor(UserAgentMode.DESKTOP_CHROME, webViewUa)
        )
    }

    @Test fun modeCyclesThroughAll() {
        assertEquals(UserAgentMode.CHROME_MOBILE, UserAgentMode.DESKTOP_CHROME.next())
        assertEquals(UserAgentMode.WEBVIEW_DEFAULT, UserAgentMode.CHROME_MOBILE.next())
        assertEquals(UserAgentMode.AUTO, UserAgentMode.WEBVIEW_DEFAULT.next())
        assertEquals(UserAgentMode.DESKTOP_CHROME, UserAgentMode.AUTO.next())
    }

    @Test fun defaultIsDesktopChromeForEverySite() {
        assertEquals(UserAgentMode.DESKTOP_CHROME, BrowserOptions.userAgentMode)
        listOf("https://example.com/", "https://www.facebook.com/", "about:blank", null).forEach {
            assertEquals(it, UserAgentMode.DESKTOP_CHROME, BrowserCompat.effectiveUserAgentMode(BrowserOptions.userAgentMode, it))
        }
    }

    @Test fun wideViewportOnlyForDesktop() {
        assertTrue(BrowserCompat.usesWideViewport(UserAgentMode.DESKTOP_CHROME))
        UserAgentMode.entries.filter { it != UserAgentMode.DESKTOP_CHROME }
            .forEach { assertFalse(it.name, BrowserCompat.usesWideViewport(it)) }
    }
}

class BrowserOptionsTest {
    @Test fun onOffLabels() {
        assertEquals("on", BrowserOptions.onOff(true))
        assertEquals("off", BrowserOptions.onOff(false))
    }

    @Test fun summaryListsEverySwitch() {
        val saved = listOf(
            BrowserOptions.hardwareAcceleration, BrowserOptions.requestSniffer, BrowserOptions.autoplayNeedsTap
        )
        try {
            BrowserOptions.hardwareAcceleration = false
            BrowserOptions.requestSniffer = false
            BrowserOptions.autoplayNeedsTap = true
            val s = BrowserOptions.summary()
            assertTrue(s.contains("hwAccel=off"))
            assertTrue(s.contains("requestSniffer=off"))
            assertTrue(s.contains("autoplayNeedsTap=on"))
            assertTrue(s.contains("UA="))
            assertTrue(s.contains("videoButtons="))
            assertTrue(s.contains("theme="))
        } finally {
            BrowserOptions.hardwareAcceleration = saved[0]
            BrowserOptions.requestSniffer = saved[1]
            BrowserOptions.autoplayNeedsTap = saved[2]
        }
    }
}

class BrowserHostUaAndTapTest {
    private val auto = UserAgentMode.AUTO

    @Test fun autoUsesDesktopForFacebookHosts() {
        listOf(
            "https://www.facebook.com/watch/?v=123456", "https://facebook.com/", "https://m.facebook.com/x",
            "https://fb.watch/abc", "https://fb.com/x", "https://video.fbcdn.net/v.mp4"
        ).forEach {
            assertEquals(it, UserAgentMode.DESKTOP_CHROME, BrowserCompat.effectiveUserAgentMode(auto, it))
        }
    }

    @Test fun autoUsesMobileElsewhere() {
        listOf("https://example.com/", "https://notfacebook.com/", "https://facebook.com.evil.org/", "about:blank", null)
            .forEach { assertEquals(it, UserAgentMode.CHROME_MOBILE, BrowserCompat.effectiveUserAgentMode(auto, it)) }
    }

    @Test fun explicitModesAreOverrides() {
        UserAgentMode.entries.filter { it != auto }.forEach {
            assertEquals(it, BrowserCompat.effectiveUserAgentMode(it, "https://www.facebook.com/"))
            assertEquals(it, BrowserCompat.effectiveUserAgentMode(it, "https://example.com/"))
        }
    }

    @Test fun facebookAlwaysUsesPageUrl() {
        val page = "https://www.facebook.com/watch/?v=123456"
        val p1 = BrowserCompat.planVideoTap("https://video.fbcdn.net/v/a.mp4?x=1", page)
        assertEquals(BrowserCompat.VideoTapPlan.Page(page, "facebook page download"), p1)
        val p2 = BrowserCompat.planVideoTap("blob:https://www.facebook.com/abc", page)
        assertEquals(BrowserCompat.VideoTapPlan.Page(page, "facebook page download"), p2)
    }

    @Test fun facebookPrefersPermalink() {
        val plan = BrowserCompat.planVideoTap("", "https://www.facebook.com/", "https://www.facebook.com/reel/1234567")
        assertEquals("https://www.facebook.com/watch/?v=1234567", (plan as BrowserCompat.VideoTapPlan.Page).url)
        val evil = BrowserCompat.planVideoTap("", "https://www.facebook.com/", "https://evil.org/x")
        assertTrue(evil is BrowserCompat.VideoTapPlan.Unresolved)
    }

    @Test fun facebookVanityWatchPageIsNotEnqueued() {
        val page = "https://www.facebook.com/watch/Plaannp/"
        assertTrue(BrowserCompat.planVideoTap("blob:x", page, page) is BrowserCompat.VideoTapPlan.Unresolved)
        val ok = BrowserCompat.planVideoTap(
            "blob:x", page, page, listOf(page, "https://www.facebook.com/Plaannp/videos/1492778386369681/")
        )
        assertEquals("https://www.facebook.com/watch/?v=1492778386369681", (ok as BrowserCompat.VideoTapPlan.Page).url)
    }

    @Test fun nonFacebookDirectBlobAndEmpty() {
        val page = "https://example.com/p"
        assertEquals(
            BrowserCompat.VideoTapPlan.Direct("https://example.com/v.mp4"),
            BrowserCompat.planVideoTap("https://example.com/v.mp4", page)
        )
        assertTrue(BrowserCompat.planVideoTap("blob:https://example.com/x", page) is BrowserCompat.VideoTapPlan.Page)
        assertTrue(BrowserCompat.planVideoTap("", page) is BrowserCompat.VideoTapPlan.Page)
    }

    @Test fun rejectsWithoutWebPage() {
        assertTrue(BrowserCompat.planVideoTap("https://a.com/v.mp4", null) is BrowserCompat.VideoTapPlan.Reject)
        assertTrue(BrowserCompat.planVideoTap("", "about:blank") is BrowserCompat.VideoTapPlan.Reject)
    }
    @Test
    fun blobTapUsesOnlyASingleUsableObservationFromTheExactPage() {
        val page = "https://example.com/watch/1"
        val plan = BrowserCompat.planVideoTap("blob:$page", page) as BrowserCompat.VideoTapPlan.Page
        val manifest = "https://media.example.com/movie.m3u8" to page
        val anotherPage = "https://media.example.com/old.mp4" to "https://example.com/watch/2"
        val fragment = "https://media.example.com/seg-2.mp4" to page
        val otherMovie = "https://media.example.com/other.mp4" to page
        val candidates = listOf(manifest, fragment, anotherPage, manifest)
        fun select(items: List<Pair<String, String>>) =
            BrowserCompat.observedForTap(plan, page, items, { it.first }, { it.second })
        assertEquals(manifest, select(candidates))
        // Several matches no longer fail: the progressive file wins over the manifest.
        assertEquals(otherMovie, select(candidates + otherMovie))
        assertEquals(null, select(listOf(anotherPage, fragment)))
    }

    @Test
    fun pageFallbackWithoutBlobDoesNotSelectAnObservation() {
        val page = "https://example.com/watch/1"
        val plan = BrowserCompat.planVideoTap(null, page) as BrowserCompat.VideoTapPlan.Page
        val observed = listOf("https://media.example.com/movie.mp4" to page)
        assertEquals(null, BrowserCompat.observedForTap(plan, page, observed, { it.first }, { it.second }))
    }

    @Test
    fun kvsPermalinkOnModelListingGivesPagePlan() {
        val listing = "https://playlist-site.example/models/jane/"
        val link = "https://playlist-site.example/videos/12345/some-slug/"
        val plan = BrowserCompat.planVideoTap("https://cdn.example.com/preview.mp4", listing, link)
        assertEquals(BrowserCompat.VideoTapPlan.Page(link, "kvs video page download"), plan)
    }

    @Test
    fun kvsLocalePathAndPageUrl() {
        val page = "https://example.com/en/videos/99/x/"
        assertTrue(BrowserCompat.isKvsVideoPage(page))
        assertTrue(BrowserCompat.isKvsVideoPage("http://example.com/video/7/"))
        assertEquals(page, (BrowserCompat.planVideoTap("blob:x", page) as BrowserCompat.VideoTapPlan.Page).url)
    }

    @Test
    fun nonKvsPagesUnaffected() {
        assertFalse(BrowserCompat.isKvsVideoPage("https://example.com/models/jane/"))
        assertFalse(BrowserCompat.isKvsVideoPage("https://example.com/videos/abc/"))
        assertFalse(BrowserCompat.isKvsVideoPage("ftp://example.com/videos/1/"))
        val page = "https://example.com/models/jane/"
        assertEquals(
            BrowserCompat.VideoTapPlan.Direct("https://example.com/v.mp4"),
            BrowserCompat.planVideoTap("https://example.com/v.mp4", page, "https://example.com/about")
        )
    }

    @Test
    fun observedForTapPicksOneOfTwoAndNullForNone() {
        val page = "https://example.com/watch/1"
        val plan = BrowserCompat.planVideoTap("blob:$page", page) as BrowserCompat.VideoTapPlan.Page
        val a = "https://m.example.com/a_480p.mp4" to page
        val b = "https://m.example.com/b_1080p.mp4" to page
        assertEquals(b, BrowserCompat.observedForTap(plan, page, listOf(a, b), { it.first }, { it.second }))
        assertEquals(a, BrowserCompat.observedForTap(plan, page, listOf(a, b), { it.first }, { it.second }, a.first))
        assertEquals(null, BrowserCompat.observedForTap(plan, page, emptyList<Pair<String, String>>(), { it.first }, { it.second }))
    }
}
