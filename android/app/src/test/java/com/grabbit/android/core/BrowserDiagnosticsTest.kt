package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BrowserDiagnosticsTest {
    @Test fun keepsOnlyLastCapacityLines() {
        val d = BrowserDiagnostics(capacity = 3, clock = { 0L })
        for (i in 1..5) d.log("t", "m$i")
        val s = d.snapshot()
        assertEquals(3, s.size)
        assertTrue(s.first().endsWith("m3"))
        assertTrue(s.last().endsWith("m5"))
    }

    @Test fun formatsConsoleAndErrors() {
        val d = BrowserDiagnostics(clock = { 0L })
        d.console("ERROR", "boom", "https://x/a.js", 12)
        d.receivedError(true, "https://x", -2, "NAME_NOT_RESOLVED")
        val s = d.snapshot()
        assertTrue(s[0].contains("[console.ERROR] boom (https://x/a.js:12)"))
        assertTrue(s[1].contains("[error.main] -2 NAME_NOT_RESOLVED https://x"))
    }

    @Test fun capsHttpErrorNoise() {
        val d = BrowserDiagnostics(clock = { 0L }, maxHttpErrors = 2)
        for (i in 1..10) d.httpError(false, 404, "https://x/$i")
        val s = d.snapshot()
        assertEquals(3, s.size)
        assertTrue(s.last().contains("suppressed"))
    }

    @Test fun truncatesLongLinesAndDumpsWithHeader() {
        val d = BrowserDiagnostics(clock = { 0L })
        d.log("t", "x".repeat(5000))
        assertTrue(d.snapshot()[0].length < 700)
        val dump = d.dump("Grabbit 1.0")
        assertTrue(dump.startsWith("Grabbit 1.0\n"))
        d.clear()
        assertEquals(0, d.size())
        assertFalse(d.dump("h").contains("xxx"))
    }

    @Test fun summaryLinesMayBeLongerThanOrdinaryLines() {
        val d = BrowserDiagnostics(clock = { 0L })
        d.log("summary.finished", "x".repeat(5000), BrowserDiagnostics.MAX_SUMMARY_LINE)
        assertTrue(d.snapshot()[0].length > 5000)
    }

    @Test fun paintProbeCoversPointsOverlaysAndVideos() {
        val script = BrowserDiagnostics.SUMMARY_SCRIPT
        assertTrue(script.contains("elementFromPoint"))
        assertTrue(script.contains("covers"))
        assertTrue(script.contains("videoInfo"))
        assertTrue(script.contains("bodyBg"))
    }

    @Test fun videoPickDropsQueryStrings() {
        val d = BrowserDiagnostics(clock = { 0L })
        d.videoPick(null, listOf("https://www.facebook.com/watch/Plaannp/?token=secret#x", "junk"))
        val line = d.snapshot().single()
        assertTrue(line.contains("chosen=none"))
        assertTrue(line.contains("www.facebook.com/watch/Plaannp/"))
        assertFalse(line.contains("secret"))
    }
}
