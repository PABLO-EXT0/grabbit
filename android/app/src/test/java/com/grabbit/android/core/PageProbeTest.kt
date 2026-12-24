package com.grabbit.android.core

import com.grabbit.android.engine.LinkLook
import com.grabbit.android.engine.SizedQuality
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PageProbeTest {
    private val link = "https://videos.example/videos/12/a-clip/"

    private fun page(html: String, password: Boolean = false, video: Boolean = false) =
        JSONObject().put("html", html).put("password", password).put("video", video).toString()

    @Test
    fun `only a link nothing else could answer for is read from its page`() {
        assertEquals(PageProbe.Want.LOUD, PageProbe.wanted(link, null))
        assertEquals(PageProbe.Want.QUIET, PageProbe.wanted(link, LinkLook("t", 1)))
        assertNull(PageProbe.wanted(link, LinkLook("t", 1, listOf(SizedQuality(720, 10, false)))))
        assertNull(PageProbe.wanted(link, LinkLook(null, null, bytes = 10)))
        assertNull(PageProbe.wanted("https://videos.example/files/a.mp4", null))
        assertNull(PageProbe.wanted("https://www.facebook.com/watch?v=1", null))
        assertNull(PageProbe.wanted("magnet:?xt=urn:btih:abc", null))
    }

    @Test
    fun `a check or a sign-in asks for the user`() {
        assertTrue(PageProbe.asks(link, page("<title>Just a moment...</title>")))
        assertTrue(PageProbe.asks("https://videos.example/login?back=1", page("<html></html>")))
        assertTrue(PageProbe.asks(link, page("<form></form>", password = true)))
    }

    @Test
    fun `an ordinary page does not`() {
        val script = "<p>Videos</p><script src=\"/cdn-cgi/challenge-platform/scripts/jsd/main.js\"></script>"
        assertFalse(PageProbe.asks(link, page(script)))
        assertFalse(PageProbe.asks(link, page("<video></video>", password = true, video = true)))
        assertFalse(PageProbe.asks(link, null))
    }

    @Test
    fun `waiting ends`() {
        assertEquals(PageProbe.Step.READING, PageProbe.step(10, 10, 3, 0, false))
        assertEquals(PageProbe.Step.ASKS, PageProbe.step(10, 10, 6, PageProbe.ASK_AFTER, false))
        assertEquals(PageProbe.Step.NOTHING, PageProbe.step(30, 30, PageProbe.SETTLE, 0, false))
        assertEquals(PageProbe.Step.NOTHING, PageProbe.step(PageProbe.PATIENCE, PageProbe.PATIENCE, null, 0, false))
        // time with the page on screen is the user's own
        assertEquals(PageProbe.Step.READING, PageProbe.step(300, 8, 3, 0, false))
        assertEquals(PageProbe.Step.TIMED_OUT, PageProbe.step(PageProbe.GIVE_UP, 8, 3, PageProbe.ASK_AFTER, false))
        assertEquals(PageProbe.Step.FAILED, PageProbe.step(1, 1, null, 0, true))
    }

    private fun item(vararg heights: Int?) =
        KvsPage.Item("t", link, heights.mapIndexed { i, h -> KvsResolver.Variant(h, "https://videos.example/get_file/$i.mp4") })

    @Test
    fun `one choice per height, best first`() {
        assertEquals(listOf(1080, 720, null), PageProbe.choices(item(720, null, 1080, 720)).map { it.height })
    }

    @Test
    fun `the pick takes the link read again, else the one read before`() {
        val read = item(720, 480)
        val fresh = read.copy(variants = listOf(KvsResolver.Variant(480, "https://videos.example/get_file/new.mp4")))
        assertEquals(fresh.variants, PageProbe.picked(read, read.variants[1], fresh).variants)
        assertEquals(listOf(read.variants[0]), PageProbe.picked(read, read.variants[0], fresh).variants)
        assertEquals(listOf(read.variants[0]), PageProbe.picked(read, read.variants[0], null).variants)
    }
}
