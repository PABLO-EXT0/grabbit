package com.grabbit.android.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PastedLinkTest {
    private val page = "https://videos.example/videos/some-clip/"

    private fun evaluated(payload: String) = JSONObject.quote(payload)

    @Test
    fun readsTheQualitiesTheScriptReturns() {
        val payload = """{"items":[{"title":"Clip","referer":"$page","variants":[
            {"url":"https://videos.example/get_file/1/a_1080p.mp4","height":1080},
            {"url":"https://videos.example/get_file/1/a_480p.mp4","height":480}]}]}"""
        val video = PastedLink.video(evaluated(payload), page)!!
        assertEquals(listOf("1080p", "480p"), video.variants.map(PastedLink::label))
    }

    @Test
    fun nothingToReadYet() {
        assertNull(PastedLink.video("null", page))
        assertNull(PastedLink.video(null, page))
        assertNull(PastedLink.video(evaluated("""{"items":[]}"""), page))
    }

    @Test
    fun knowsThePastedPage() {
        assertTrue(PastedLink.samePage(page, "https://www.videos.example/de/videos/some-clip"))
        assertFalse(PastedLink.samePage(page, "https://videos.example/videos/another/"))
        assertFalse(PastedLink.samePage(page, "https://other.example/videos/some-clip/"))
        assertFalse(PastedLink.samePage(page, null))
    }
}
