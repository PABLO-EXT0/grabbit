package com.grabbit.android.ui

import com.grabbit.android.core.UpdateException
import com.grabbit.android.data.prefs.GrabbitSettings
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.io.IOException
import javax.xml.parsers.DocumentBuilderFactory

class HardeningTest {
    private val main = File("src/main")

    @Test fun remoteDebuggingOfPagesIsForDebugBuildsOnly() {
        val calls = main.walk().filter { it.extension == "kt" }.flatMap { it.readLines() }.map { it.trim() }
            .filter { "remoteDebuggingEnabled" in it || "setWebContentsDebuggingEnabled" in it }.toList()
        assertEquals(listOf(".remoteDebuggingEnabled(BuildConfig.DEBUG)"), calls)
    }

    @Test fun nothingIsBackedUpOrTransferred() {
        val manifest = File(main, "AndroidManifest.xml").readText()
        assertTrue("android:allowBackup=\"false\"" in manifest)
        assertTrue("android:dataExtractionRules=\"@xml/data_extraction_rules\"" in manifest)
        val rules = DocumentBuilderFactory.newInstance().newDocumentBuilder()
            .parse(File(main, "res/xml/data_extraction_rules.xml"))
        for (section in listOf("cloud-backup", "device-transfer")) {
            val nodes = (rules.getElementsByTagName(section).item(0) as org.w3c.dom.Element).getElementsByTagName("exclude")
            val domains = (0 until nodes.length).map { (nodes.item(it) as org.w3c.dom.Element).getAttribute("domain") }
            assertTrue(domains.containsAll(listOf("root", "file", "database", "sharedpref", "external")))
        }
    }

    @Test fun theStoredClipboardSettingIsHonouredBeforeReading() = runBlocking {
        var read = false
        val off = flowOf(GrabbitSettings(clipboardAutoDetect = false))
        assertNull(clipboardText(off) { read = true; "https://a.com/v" })
        assertFalse(read)
        assertEquals("x", clipboardText(flowOf(GrabbitSettings())) { "x" })
    }

    @Test fun theClipboardIsReadOncePerResumeAndOnlyWithFocus() {
        val check = ClipboardCheck()
        assertFalse(check.resumed(false))
        assertTrue(check.focusChanged(true))
        assertFalse(check.focusChanged(true)) // a dialog closing
        assertTrue(check.resumed(true))
    }

    @Test fun installerErrorsBecomeAMessage() = runBlocking {
        assertEquals("Confirm the installation to finish.", installStatus { })
        assertEquals("no", installStatus { throw UpdateException("no") })
        assertEquals("The update failed: disk", installStatus { throw IOException("disk") })
        assertEquals("The update failed: denied", installStatus { throw SecurityException("denied") })
        assertEquals("The update failed: IllegalStateException", installStatus { throw IllegalStateException() })
    }
}
