package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationPolicyTest {
    @Test fun httpsAndHttpPassThrough() {
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("https://m.facebook.com/watch/?v=1"))
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("http://example.com/a.mp4"))
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("HTTPS://Example.com"))
    }

    @Test fun facebookDeepLinkIsBlocked() {
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://native_post/123456?x=1"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://facewebmodal/f?href=https%3A%2F%2Ffacebook.com"))
    }

    @Test fun fullscreenVideoDeepLinkRedirectsToWatchPage() {
        val want = NavDecision.Redirect("https://www.facebook.com/watch/?v=123456789")
        assertEquals(want, NavigationPolicy.decide("fb://fullscreen_video/123456789"))
        assertEquals(want, NavigationPolicy.decide("fb://fullscreen_video/123456789?source=x&a=b"))
        assertEquals(want, NavigationPolicy.decide(" FB://fullscreen_video/123456789/ "))
    }

    @Test fun malformedFullscreenVideoLinksStayBlocked() {
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://fullscreen_video/"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://fullscreen_video/abc"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://fullscreen_video/12x"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("fb://fullscreen_videos/12"))
    }

    @Test fun marketAndOtherSchemesAreBlocked() {
        assertEquals(NavDecision.Block, NavigationPolicy.decide("market://details?id=com.facebook.katana"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("mailto:a@b.c"))
        assertEquals(NavDecision.Block, NavigationPolicy.decide("tel:123"))
    }

    @Test fun javascriptUrlIsBlocked() {
        assertEquals(NavDecision.Block, NavigationPolicy.decide("javascript:alert(1)"))
    }

    @Test fun aboutBlankAllowed() {
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("about:blank"))
    }

    @Test fun blobAndDataAllowed() {
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("blob:https://example.com/1234-abcd"))
        assertEquals(NavDecision.Allow, NavigationPolicy.decide("data:text/html;base64,PGh0bWw+"))
    }

    @Test fun intentWithoutFallbackIsBlocked() {
        assertEquals(
            NavDecision.Block,
            NavigationPolicy.decide("intent://post/1#Intent;scheme=fb;package=com.facebook.katana;end")
        )
        assertEquals(NavDecision.Block, NavigationPolicy.decide("intent://post/1"))
    }

    @Test fun intentWithHttpsFallbackRedirects() {
        val url = "intent://post/1#Intent;scheme=fb;package=com.facebook.katana;" +
            "S.browser_fallback_url=https%3A%2F%2Fm.facebook.com%2Fstory.php%3Fid%3D1;end"
        assertEquals(
            NavDecision.Redirect("https://m.facebook.com/story.php?id=1"),
            NavigationPolicy.decide(url)
        )
    }

    @Test fun intentWithNonHttpFallbackIsBlocked() {
        val url = "intent://x#Intent;scheme=fb;S.browser_fallback_url=market%3A%2F%2Fdetails%3Fid%3Dx;end"
        assertEquals(NavDecision.Block, NavigationPolicy.decide(url))
        val js = "intent://x#Intent;scheme=fb;S.browser_fallback_url=javascript%3Aalert(1);end"
        assertEquals(NavDecision.Block, NavigationPolicy.decide(js))
    }

    @Test fun isWebUrl() {
        assertTrue(NavigationPolicy.isWebUrl("https://a.b"))
        assertTrue(NavigationPolicy.isWebUrl("http://a.b"))
        assertFalse(NavigationPolicy.isWebUrl("fb://native_post/1"))
        assertFalse(NavigationPolicy.isWebUrl(null))
    }
}
