package com.grabbit.android.ui

import com.grabbit.android.ui.screens.BRIDGE_BATCH_WINDOW_MS
import com.grabbit.android.ui.screens.BRIDGE_TAP_WINDOW_MS
import com.grabbit.android.ui.screens.TapGate
import com.grabbit.android.ui.screens.fileNeedsConfirm
import com.grabbit.android.ui.screens.needsConfirm
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BridgeGateTest {
    private fun tap(gate: TapGate, at: Long) {
        gate.down(10f, 10f, at)
        gate.up(11f, 10f, at + 80)
    }

    @Test fun nothingIsAllowedWithoutATap() {
        val gate = TapGate(8f)
        assertFalse(gate.consume(100))
        assertFalse(gate.tappedWithin(100, BRIDGE_BATCH_WINDOW_MS))
    }

    @Test fun oneTapPaysForOneDownload() {
        val gate = TapGate(8f)
        tap(gate, 1_000)
        assertTrue(gate.consume(1_200))
        assertFalse(gate.consume(2_100))
        tap(gate, 3_000)
        assertTrue(gate.consume(3_200))
    }

    @Test fun anOldTapOrOneOnThePreviousPageDoesNotCount() {
        val gate = TapGate(8f)
        tap(gate, 1_000)
        assertFalse(gate.consume(1_081 + BRIDGE_TAP_WINDOW_MS))
        assertTrue(gate.tappedWithin(60_000, BRIDGE_BATCH_WINDOW_MS))
        gate.reset()
        assertFalse(gate.tappedWithin(1_100, BRIDGE_BATCH_WINDOW_MS))
    }

    @Test fun scrollsPinchesAndCancelledGesturesAreNotTaps() {
        val gate = TapGate(8f)
        gate.down(10f, 10f, 0); gate.move(10f, 90f); gate.up(10f, 10f, 100)
        assertFalse(gate.consume(100))
        gate.down(10f, 10f, 200); gate.up(10f, 90f, 300)
        assertFalse(gate.consume(300))
        gate.down(10f, 10f, 400); gate.cancel(); gate.up(10f, 10f, 500)
        assertFalse(gate.consume(500))
    }

    private val page = "https://www.site.com/videos/1/x/"

    @Test fun thePagesOwnSiteNeedsNoConfirm() {
        assertFalse(needsConfirm("https://site.com/videos/2/y/", page))
        assertFalse(needsConfirm("https://media.site.com/a.mp4", page))
        assertFalse(needsConfirm("http://192.168.1.5/a.mp4", "http://192.168.1.5/index.html"))
    }

    @Test fun anotherSiteNeedsConfirm() {
        assertTrue(needsConfirm("https://other.net/videos/1/x/", page))
        assertTrue(needsConfirm("https://b.github.io/a", "https://a.github.io/"))
        assertTrue(needsConfirm("not a url", page))
    }

    @Test fun aCdnFileThePlayerFetchedNeedsNoConfirm() {
        val file = "https://cdn.example.net/v.mp4"
        assertTrue(needsConfirm(file, page))
        assertFalse(needsConfirm(file, page, listOf(file)))
    }

    @Test fun localAddressesAlwaysNeedConfirm() {
        for (url in listOf(
            "http://192.168.1.1/videos/1/x/", "http://10.0.1.1/a.mp4", "http://127.0.0.1/a.mp4", "http://2130706433/a.mp4",
            "http://localhost/a.mp4", "http://router/a.mp4", "http://nas.local/a.mp4", "http://[::1]/a.mp4"
        )) assertTrue(url, needsConfirm(url, page, listOf(url)))
        // The last two numbers of two addresses are not a shared "site".
        assertTrue(needsConfirm("http://8.8.1.1/a.mp4", "http://9.9.1.1/"))
    }

    @Test fun aTapPaysForOneFileEvenAfterTheNextPageStarted() {
        val gate = TapGate(8f)
        gate.down(1f, 1f, 1_000)
        gate.up(1f, 1f, 1_050)
        gate.reset()
        assertTrue(gate.consumeForFile(5_000))
        assertFalse(gate.consumeForFile(5_001))
        gate.down(1f, 1f, 6_000)
        gate.up(1f, 1f, 6_050)
        assertFalse(gate.consumeForFile(30_000))
    }

    @Test fun whichFilesAskFirst() {
        val page = "https://a.example/p"
        assertFalse(fileNeedsConfirm("https://cdn.other.example/f.zip", "f.zip", page, true))
        assertTrue(fileNeedsConfirm("https://a.example/f.zip", "f.zip", page, false))
        assertTrue(fileNeedsConfirm("https://a.example/f.apk", "f.apk", page, true))
        assertTrue(fileNeedsConfirm("http://192.168.1.1/f.zip", "f.zip", page, true))
    }
}
