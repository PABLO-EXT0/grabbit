package com.grabbit.android.engine

import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Test

class InBrowserHandleTest {
    private class H(override var alive: Boolean, var top: String?) : BrowserHandle {
        override fun topUrl() = top
        override suspend fun call(fn: String, vararg args: Any?): Any? = null
    }

    @Test fun liveHandleOnSameSiteIsUsedEvenWhenAnotherTabIsShown() {
        val h = H(true, "https://example.com/watch/1")
        InBrowserDownloader.register(h)
        try {
            assertSame(h, InBrowserDownloader.handleFor("https://example.com/video/2"))
        } finally { InBrowserDownloader.unregister(h) }
    }

    @Test fun destroyedOrOtherSiteHandleIsNotUsed() {
        val h = H(true, "https://example.com/a")
        InBrowserDownloader.register(h)
        try {
            assertNull(InBrowserDownloader.handleFor("https://other.org/x"))
            h.alive = false
            assertNull(InBrowserDownloader.handleFor("https://example.com/a"))
        } finally { InBrowserDownloader.unregister(h) }
    }
}
