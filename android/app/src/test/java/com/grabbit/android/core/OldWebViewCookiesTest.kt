package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class OldWebViewCookiesTest {
    private val now = 1_700_000_000L

    /** Chromium's time for a Unix time in seconds. */
    private fun chromium(seconds: Long) = ((seconds + 11_644_473_600L) * 1_000_000).toString()

    private fun row(vararg changes: Pair<String, String?>) = mapOf(
        "host_key" to ".example.com", "name" to "sid", "value" to "1", "path" to "/",
        "expires_utc" to chromium(now + 60), "has_expires" to "1", "is_secure" to "1", "is_httponly" to "1",
        "samesite" to "0", "top_frame_site_key" to ""
    ) + changes

    @Test fun aDomainCookieKeepsItsAttributes() {
        val c = OldWebViewCookies.convert(row(), now)!!
        assertEquals("https://example.com/", c.getString("url"))
        assertEquals(".example.com", c.getString("domain"))
        assertEquals(now + 60, c.getLong("expirationDate"))
        assertEquals(true, c.getBoolean("secure"))
        assertEquals(true, c.getBoolean("httpOnly"))
        assertEquals("no_restriction", c.getString("sameSite"))
    }

    @Test fun aHostOnlySessionCookieStaysOne() {
        val c = OldWebViewCookies.convert(
            row("host_key" to "www.example.com", "has_expires" to "0", "expires_utc" to "0", "is_secure" to "0", "path" to "/a"),
            now
        )!!
        assertEquals("http://www.example.com/a", c.getString("url"))
        assertFalse(c.has("domain"))
        assertFalse(c.has("expirationDate"))
        // SameSite=None is only allowed on secure cookies.
        assertFalse(c.has("sameSite"))
    }

    @Test fun whatCannotBeCarriedIsLeftOut() {
        assertNull(OldWebViewCookies.convert(row("expires_utc" to chromium(now - 1)), now))
        assertNull(OldWebViewCookies.convert(row("top_frame_site_key" to "https://other.example"), now))
        assertNull(OldWebViewCookies.convert(row("value" to "", "has_encrypted_value" to "1"), now))
        assertNull(OldWebViewCookies.convert(row("host_key" to ""), now))
        assertNull(OldWebViewCookies.convert(emptyMap(), now))
    }
}
