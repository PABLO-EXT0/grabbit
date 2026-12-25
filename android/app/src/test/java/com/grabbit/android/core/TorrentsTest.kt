package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TorrentsTest {
    private val hex = "c12fe1c06bba254a9dc9f519b335aa7c1367a88a"

    @Test fun aMagnetIsFoundAmongOtherWords() {
        val magnet = "magnet:?xt=urn:btih:$hex&dn=A+film&tr=https%3A%2F%2Ftracker.example%2Fannounce"
        assertEquals(magnet, Torrents.magnetIn("Look: $magnet and more"))
        assertEquals(hex, Torrents.hashOf(magnet))
        assertEquals("A film", Torrents.nameOf(magnet))
    }

    @Test fun theSameTorrentWrittenDifferentlyIsOne() {
        assertEquals(hex, Torrents.hashOf("magnet:?xt=urn:btih:${hex.uppercase()}"))
        assertEquals(hex, Torrents.hashOf("magnet:?xt=urn:btih:YEX6DQDLXISUVHOJ6UM3GNNKPQJWPKEK"))
    }

    @Test fun whatNamesNoTorrentIsNotOne() {
        assertNull(Torrents.magnetIn("magnet:?dn=nothing"))
        assertNull(Torrents.magnetIn("magnet:?xt=urn:btih:1234"))
        assertNull(Torrents.magnetIn("https://example.com/a.torrent"))
    }

    @Test fun anOversizedTorrentFileIsRefused() {
        assertNull(Torrents.readCapped(ByteArray(Torrents.MAX_FILE + 1).inputStream()))
        assertEquals(3, Torrents.readCapped(ByteArray(3).inputStream())!!.size)
    }

    @Test fun torrentsRunOnlyInsideAConnectedUnderpass() {
        assertEquals(Underpass.State.On("172.19.0.1"), Underpass.judge(true, true, "172.19.0.1"))
        assertEquals(Underpass.State.Off(Underpass.NOT_CONNECTED), Underpass.judge(false, true, "172.19.0.1"))
        assertEquals(Underpass.State.Off(Underpass.AROUND), Underpass.judge(true, false, "192.168.1.5"))
        assertEquals(Underpass.State.Off(Underpass.NOT_CONNECTED), Underpass.judge(true, true, null))
    }
}
