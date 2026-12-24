package com.grabbit.android.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ExtensionMessageTest {
    private fun parse(json: String) = ExtensionMessage.parse(JSONObject(json))

    @Test fun mediaCarriesTheHeadersTheBrowserSent() {
        val media = parse(
            """{"type":"media","url":"https://cdn.example/a.m3u8","pageUrl":"https://example.com/v","pageTitle":"V",
                "headers":{"cookie":"a=1","User-Agent":"UA","Referer":"https://example.com/v"}}"""
        ) as ExtensionMessage.Media
        assertEquals("a=1", media.header("Cookie"))
        assertEquals("UA", media.header("user-agent"))
        assertEquals("https://example.com/v", media.pageUrl)
    }

    @Test fun refusesWhatIsNotAWebAddress() {
        assertNull(parse("""{"type":"media","url":"file:///etc/passwd"}"""))
        assertNull(parse("""{"type":"media"}"""))
        assertNull(parse("""{"type":"nonsense"}"""))
        assertNull(ExtensionMessage.parse("media"))
    }

    @Test fun cookies() {
        val all = parse("""{"type":"cookies","cookies":[{"name":"a","value":"1","domain":".x.com","expires":5},{"name":"no domain"}]}""")
        assertEquals(listOf(BrowserCookie("a", "1", ".x.com", expires = 5)), (all as ExtensionMessage.AllCookies).cookies)
        val change = parse("""{"type":"cookie","removed":true,"cookie":{"name":"a","value":"1","domain":"x.com","hostOnly":true}}""")
        assertEquals(true, (change as ExtensionMessage.CookieChange).removed)
        assertEquals(true, change.cookie.hostOnly)
    }

    @Test fun tapIsCleaned() {
        val tap = parse(
            """{"type":"tap","src":"has space","permalink":null,"candidates":"[\"https://a/1\",5]","label":"  A video  "}"""
        ) as ExtensionMessage.Tap
        assertNull(tap.src)
        assertNull(tap.permalink)
        assertEquals(listOf("https://a/1"), tap.candidates)
        assertEquals("A video", tap.label)
        assertEquals(emptyList<String>(), (parse("""{"type":"tap","candidates":"{"}""") as ExtensionMessage.Tap).candidates)
    }

    @Test fun thePageScriptsMessages() {
        assertEquals("{}", (parse("""{"type":"kvs","json":"{}"}""") as ExtensionMessage.Kvs).json)
        assertEquals("https://st.example/f", (parse("""{"type":"request","url":"https://st.example/f"}""") as ExtensionMessage.Request).url)
        assertNull(parse("""{"type":"request","url":"data:x"}"""))
        assertNull(parse("""{"type":"kvs"}"""))
        val answer = parse("""{"type":"answer","id":3,"value":true}""") as ExtensionMessage.Answer
        assertEquals(3, answer.id)
        assertEquals(true, answer.value)
        assertEquals("chunk", (parse("""{"type":"dl","m":"chunk"}""") as ExtensionMessage.Download).body.getString("m"))
    }

    @Test fun theImportedCookiesAreCounted() {
        assertEquals(ExtensionMessage.CookiesImported(3, 1), parse("""{"type":"cookiesImported","count":3,"failed":1}"""))
    }
}
