package com.grabbit.android.engine

import com.grabbit.android.core.Quality
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LinkLookTest {
    private fun video(h: Int, codec: String, size: String) = """{"height":$h,"vcodec":"$codec","acodec":"none","tbr":${h * 2},$size}"""
    private val sound = """{"vcodec":"none","acodec":"mp4a.40.2","tbr":128,"filesize":10}"""

    private fun look(vararg formats: String) = LinkLook.of("""{"title":"Reef","duration":1800.4,"formats":[${formats.joinToString(",")}]}""")!!

    @Test fun `sizes are those of the files that would be fetched`() {
        val look = look(
            sound, video(2160, "vp9", "\"filesize\":9000"), video(1080, "avc1.64", "\"filesize\":500"),
            video(720, "avc1.4d", "\"filesize_approx\":200"),
        )
        assertEquals("Reef", look.title)
        assertEquals(1800L, look.seconds)
        // H.264 goes first, as in the download itself, so "Best" is the 1080p one and is named once.
        assertEquals(
            listOf(SizedQuality(Quality.BEST, 510, false), SizedQuality(720, 210, true), SizedQuality(Quality.AUDIO, 10, false)),
            look.qualities,
        )
    }

    @Test fun `a size nobody has told is not made up`() {
        assertTrue(look(video(1080, "avc1", "\"filesize\":null")).qualities.isEmpty())
        assertEquals(emptyList<SizedQuality>(), LinkLook.of("""{"title":"Page"}""")!!.qualities)
        assertNull(LinkLook.of("not json"))
    }
}
