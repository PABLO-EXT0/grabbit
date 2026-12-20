package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class CookiesTest {
    private val now = 1_800_000_000L
    private val tab = "\t"

    private fun row(domain: String, sub: String, path: String, secure: String, exp: Long, name: String, value: String) =
        listOf(domain, sub, path, secure, exp.toString(), name, value).joinToString(tab)

    @Test fun parseSkipsCommentsBlankAndMalformedLines() {
        val text = listOf(
            "# Netscape HTTP Cookie File",
            "",
            row(".a.test", "TRUE", "/", "FALSE", 0, "sid", "1"),
            "not\ta\tcookie",
            row("b.test", "FALSE", "/", "TRUE", 0, "bad;name", "x"),
            row("c.test", "FALSE", "/", "FALSE", 0, "", "x"),
            "#HttpOnly_" + row(".d.test", "TRUE", "/", "TRUE", 0, "tok", "9"),
        ).joinToString("\r\n")
        val cookies = CookieFile.parse(text)
        assertEquals(listOf("a.test", "d.test"), cookies.map { it.domain })
        assertTrue(cookies[0].subdomains)
        assertTrue(cookies[1].secure)
        assertEquals("tok", cookies[1].name)
    }

    @Test fun hostOnlyCookieIsNotSentToSubdomainsOrOtherHosts() {
        val c = CookieFile.parse(row("a.test", "FALSE", "/", "FALSE", 0, "k", "v"))
        assertEquals("k=v", CookieFile.headerFor(c, "https://a.test/x", now))
        assertNull(CookieFile.headerFor(c, "https://www.a.test/x", now))
        assertNull(CookieFile.headerFor(c, "https://evil-a.test/x", now))
        assertNull(CookieFile.headerFor(c, "https://b.test/", now))
    }

    @Test fun domainCookieGoesToSubdomainsOnly() {
        val c = CookieFile.parse(row(".a.test", "TRUE", "/", "FALSE", 0, "k", "v"))
        assertEquals("k=v", CookieFile.headerFor(c, "https://cdn.a.test/x", now))
        assertEquals("k=v", CookieFile.headerFor(c, "http://a.test/", now))
        assertNull(CookieFile.headerFor(c, "https://nota.test/", now))
    }

    @Test fun secureExpiredAndPathRules() {
        val c = CookieFile.parse(
            listOf(
                row("a.test", "FALSE", "/", "TRUE", 0, "s", "1"),
                row("a.test", "FALSE", "/", "FALSE", now - 10, "old", "2"),
                row("a.test", "FALSE", "/v", "FALSE", now + 1000, "p", "3"),
            ).joinToString("\n")
        )
        assertEquals("p=3", CookieFile.headerFor(c, "http://a.test/v/1", now))
        assertEquals("p=3; s=1".split("; ").sorted().joinToString("; "), CookieFile.headerFor(c, "https://a.test/v/1", now)!!.split("; ").sorted().joinToString("; "))
        assertEquals("s=1", CookieFile.headerFor(c, "https://a.test/other", now))
        assertNull(CookieFile.headerFor(c, "ftp://a.test/", now))
    }

    @Test fun mostSpecificPathComesFirst() {
        val c = CookieFile.parse(
            listOf(
                row("a.test", "FALSE", "/", "FALSE", 0, "a", "1"),
                row("a.test", "FALSE", "/x/y", "FALSE", 0, "b", "2"),
            ).joinToString("\n")
        )
        assertEquals("b=2; a=1", CookieFile.headerFor(c, "http://a.test/x/y/z", now))
    }

    @Test fun mergeLetsBrowserCookiesWin() {
        assertEquals("a=1; b=web; c=3", CookieFile.merge("a=1; b=saved", "b=web; c=3"))
        assertEquals("a=1", CookieFile.merge("a=1", null))
        assertEquals("c=3", CookieFile.merge(null, "c=3"))
        assertNull(CookieFile.merge(null, " ; "))
        assertNull(CookieFile.merge("", null))
    }

    @Test fun serializeRoundTrips() {
        val c = CookieFile.parse(row(".a.test", "TRUE", "/p", "TRUE", 123, "k", "v=1"))
        assertEquals(c, CookieFile.parse(CookieFile.serialize(c)))
    }

    @Test fun countsSites() {
        val c = CookieFile.parse(
            listOf(
                row("a.test", "FALSE", "/", "FALSE", 0, "a", "1"),
                row("a.test", "FALSE", "/", "FALSE", 0, "b", "1"),
                row("b.test", "FALSE", "/", "FALSE", 0, "c", "1"),
            ).joinToString("\n")
        )
        assertEquals(3, c.size)
        assertEquals(2, CookieFile.sites(c))
    }

    @Test fun storeImportClearAndHostScopedLookup() {
        val dir = File.createTempFile("cookies", "").apply { delete(); mkdirs() }
        try {
            Cookies.init(dir)
            assertEquals(0, Cookies.count())
            assertEquals(0, Cookies.importText("garbage"))
            assertEquals(1, Cookies.importText(row(".a.test", "TRUE", "/", "FALSE", 0, "sid", "z")))
            assertEquals(1, Cookies.siteCount())
            assertEquals("sid=z", Cookies.saved("https://www.a.test/v"))
            assertNull(Cookies.saved("https://b.test/"))
            // The file survives a restart (a new init re-reads it).
            Cookies.init(dir)
            assertEquals(1, Cookies.count())
            assertEquals("sid=z", Cookies.forUrl("https://a.test/", useWebView = false))
            Cookies.clear()
            assertEquals(0, Cookies.count())
            assertFalse(File(dir, Cookies.FILE_NAME).exists())
        } finally {
            Cookies.init(File(dir, "gone"))
            dir.deleteRecursively()
        }
    }

    @Test fun signInHintOnlyWhenNothingIsSaved() {
        val dir = File.createTempFile("cookies", "").apply { delete(); mkdirs() }
        try {
            Cookies.init(dir)
            val bare = Cookies.withSignInHint("Failed.", "https://a.test/v")
            assertTrue(bare.contains("a.test") && bare.contains("cookies.txt"))
            Cookies.importText(row("a.test", "FALSE", "/", "FALSE", 0, "sid", "z"))
            assertEquals("Failed.", Cookies.withSignInHint("Failed.", "https://a.test/v"))
            assertTrue(Cookies.withSignInHint("Failed.", "https://b.test/").contains("b.test"))
            assertEquals("Failed.", Cookies.withSignInHint("Failed.", null))
        } finally {
            Cookies.init(File(dir, "gone"))
            dir.deleteRecursively()
        }
    }
}
