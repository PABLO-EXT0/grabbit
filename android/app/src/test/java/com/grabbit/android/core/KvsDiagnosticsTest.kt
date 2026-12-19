package com.grabbit.android.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class KvsDiagnosticsTest {
    @Test
    fun redactsQueryValuesAndSecrets() {
        val d = KvsDiagnostics()
        d.updatePage(
            """{"page":"playlist-site.example/playlists/1/x/","paramNames":["video"],
            "cookie":"sid=SECRET1","token":"SECRET2",
            "videos":{"count":1,"first":[{"host":"st.x.com","path":"/get_file/1/2/a.mp4","url":"https://st.x.com/a.mp4?key=SECRET3&e=99"}]},
            "error":"fetch https://x.com/p?sess=SECRET4 failed"}"""
        )
        d.recordTap('c', "recorded https://st.x.com/a.mp4?key=SECRET5")
        val text = d.render(
            "https://playlist-site.example/playlists/1/x/?video=SECRET6",
            listOf("https://st.x.com/get_file/9.mp4/?k=SECRET7", "https://st.x.com/b.mp4")
        )
        for (n in 1..7) assertFalse("SECRET$n leaked:\n$text", text.contains("SECRET$n"))
        assertFalse(text.contains("sid="))
        assertTrue(text.contains("st.x.com/get_file/9.mp4/"))
        assertTrue(text.contains("last tap: c:"))
        assertTrue(text.contains("recorded media requests: 2"))
    }

    @Test
    fun listsAtMostFiveRecordedRequestsAndIgnoresGarbage() {
        val d = KvsDiagnostics()
        d.updatePage("not json")
        val text = d.render(null, (1..9).map { "https://c.test/$it.mp4" })
        assertTrue(text.contains("recorded media requests: 9"))
        assertTrue(text.contains("c.test/5.mp4"))
        assertFalse(text.contains("c.test/6.mp4"))
        assertTrue(text.contains("not reported yet"))
    }

    @Test
    fun dumpPutsTheSectionBeforeTheLog() {
        val b = BrowserDiagnostics()
        b.log("x", "line")
        val out = b.dump("HEAD", "== KVS ==\nfoo")
        assertTrue(out.indexOf("== KVS ==") in 1 until out.indexOf("[x] line"))
    }
}
