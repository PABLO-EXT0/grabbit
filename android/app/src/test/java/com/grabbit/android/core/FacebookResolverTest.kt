package com.grabbit.android.core

import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FacebookResolverTest {
    @Test fun shareLinks() {
        assertTrue(FacebookResolver.isShareLink("https://www.facebook.com/share/v/1AbC/"))
        assertTrue(FacebookResolver.isShareLink("https://m.facebook.com/share/r/1AbC"))
        assertTrue(FacebookResolver.isShareLink("https://web.facebook.com/SHARE/p/1"))
        assertTrue(FacebookResolver.isShareLink("https://fb.watch/abc123/"))
        assertFalse(FacebookResolver.isShareLink("https://www.facebook.com/watch/?v=1"))
        assertFalse(FacebookResolver.isShareLink("https://evil.test/share/v/1"))
        assertFalse(FacebookResolver.isShareLink("https://facebook.com.evil.test/share/v/1"))
        assertFalse(FacebookResolver.isShareLink("ftp://fb.watch/x"))
        assertFalse(FacebookResolver.isShareLink("not a url"))
    }

    @Test fun onlyHttpsFacebookHostsMayBeRequested() {
        assertTrue(FacebookResolver.isAllowed("https://fb.watch/x"))
        assertTrue(FacebookResolver.isAllowed("https://mbasic.facebook.com/x"))
        assertTrue(FacebookResolver.isAllowed("https://l.facebook.com/x"))
        assertFalse(FacebookResolver.isAllowed("http://www.facebook.com/x"))
        assertFalse(FacebookResolver.isAllowed("https://notfacebook.com/x"))
        assertFalse(FacebookResolver.isAllowed("https://facebook.com.evil.test/x"))
        assertFalse(FacebookResolver.isAllowed("file:///etc/passwd"))
    }

    @Test fun loginPages() {
        assertTrue(FacebookResolver.isLoginPage("https://www.facebook.com/login/?next=x"))
        assertTrue(FacebookResolver.isLoginPage("https://www.facebook.com/login.php?next=x"))
        assertTrue(FacebookResolver.isLoginPage("https://m.facebook.com/checkpoint/"))
        assertFalse(FacebookResolver.isLoginPage("https://www.facebook.com/watch/?v=1"))
        assertFalse(FacebookResolver.isLoginPage("https://evil.test/login"))
    }

    @Test fun loginErrorsFromYtDlp() {
        assertTrue(FacebookResolver.isLoginError("ERROR: [facebook] 1: You must log in to continue"))
        assertTrue(FacebookResolver.isLoginError("ERROR: [facebook] 1: This video is only available for registered users"))
        assertTrue(FacebookResolver.isLoginError("ERROR: [facebook] 1: No video found. Check if this post is accessible"))
        assertFalse(FacebookResolver.isLoginError("ERROR: [youtube] 1: No video found"))
        assertFalse(FacebookResolver.isLoginError(null))
    }

    @Test fun nonShareLinksAreReturnedUntouched() {
        val url = "https://www.facebook.com/watch/?v=1"
        assertEquals(url, FacebookResolver.resolve(url, "c=1", OkHttpClient()))
    }
}
