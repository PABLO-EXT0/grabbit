package com.grabbit.android.core

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BrowserCookiesTest {
    @After fun empty() = BrowserCookies.clear()

    private fun header(url: String) = BrowserCookies.headerFor(url, nowSeconds = 1_000)

    @Test fun sendsOnlyWhatTheBrowserWouldSend() {
        BrowserCookies.replace(
            listOf(
                BrowserCookie("site", "1", ".example.com"),
                BrowserCookie("host", "2", "example.com", hostOnly = true),
                BrowserCookie("deep", "3", ".example.com", path = "/videos"),
                BrowserCookie("safe", "4", ".example.com", secure = true),
                BrowserCookie("old", "5", ".example.com", expires = 999),
                BrowserCookie("other", "6", ".example.org")
            )
        )
        assertEquals("deep=3; site=1; safe=4", header("https://cdn.example.com/videos/a.mp4"))
        assertEquals("site=1; host=2", header("http://example.com/videosX"))
        assertNull(header("https://notexample.com/"))
    }

    @Test fun changesReplaceAndRemove() {
        val cookie = BrowserCookie("a", "1", ".example.com")
        BrowserCookies.put(cookie)
        BrowserCookies.put(cookie.copy(value = "2", domain = "example.com"))
        assertEquals("a=2", header("https://example.com/"))
        BrowserCookies.remove(cookie)
        assertNull(header("https://example.com/"))
    }

    @Test fun downloadsGetThemThroughCookies() {
        BrowserCookies.put(BrowserCookie("sid", "x", ".example.com"))
        assertEquals("sid=x", Cookies.forUrl("https://example.com/a"))
        assertNull(Cookies.forUrl("https://example.com/a", useWebView = false))
    }
}
