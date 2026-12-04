package com.grabbit.android.core

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.security.MessageDigest

class UpdaterTest {
    @get:Rule val tmp = TemporaryFolder()
    private val server = MockWebServer()
    private val apk = "a new build"
    private val digest = MessageDigest.getInstance("SHA-256").digest(apk.toByteArray())
        .joinToString("") { "%02x".format(it) }

    @After fun stop() = server.shutdown()

    private fun serve(tag: String = "v1.2.0", sums: String = "$digest  ${Updater.ASSET}\n", latest: Int = 200) {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/latest" -> MockResponse().setResponseCode(latest).setBody(
                    """{"tag_name":"$tag","assets":[
                    {"name":"SHA256SUMS","browser_download_url":"${server.url("/sums")}"},
                    {"name":"${Updater.ASSET}","browser_download_url":"${server.url("/apk")}"}]}"""
                )
                "/sums" -> MockResponse().setBody(sums)
                else -> MockResponse().setBody(apk)
            }
        }
    }

    private fun updater(maxSize: Long = 1000) =
        Updater(server.url("/latest").toString(), httpsOnly = false, maxSize = maxSize)

    @Test fun onlyAPlainHigherVersionIsNewer() {
        assertTrue(Updater.newer("v0.4.1", "0.4.0"))
        assertTrue(Updater.newer("0.10.0", "0.9.9"))
        listOf("0.4.0", "0.3.9", "v0.5.0-rc1", "latest", "1.0").forEach {
            assertFalse(it, Updater.newer(it, "0.4.0"))
        }
    }

    @Test fun aNewerReleaseIsDownloadedAndVerified() {
        serve()
        val release = updater().check("1.1.0")!!
        assertEquals("1.2.0", release.version)
        assertEquals(apk, updater().fetch(release, tmp.root).readText())
        assertEquals("Grabbit", server.takeRequest().getHeader("User-Agent"))
    }

    @Test fun nothingNewerOrNothingReleased() {
        serve()
        assertNull(updater().check("1.2.0"))
        serve(latest = 404)
        assertNull(updater().check("1.0.0"))
        serve(latest = 500)
        assertThrows(UpdateException::class.java) { updater().check("1.0.0") }
    }

    @Test fun aDownloadThatDoesNotMatchIsDeleted() {
        for ((sums, size) in listOf(
            "${"0".repeat(64)}  ${Updater.ASSET}\n" to 1000L, // wrong digest
            "$digest  other.apk\n" to 1000L, // not listed
            "$digest  ${Updater.ASSET}\n" to 3L // too large
        )) {
            serve(sums = sums)
            val release = updater().check("1.0.0")!!
            assertThrows(UpdateException::class.java) { updater(size).fetch(release, tmp.root) }
            assertEquals(emptyList<String>(), tmp.root.list()!!.toList())
        }
    }

    @Test fun plainHttpIsRefused() {
        serve()
        assertThrows(UpdateException::class.java) { Updater(server.url("/latest").toString()).check("1.0.0") }
        assertEquals(0, server.requestCount)
    }

    @Test fun aReleaseWithoutTheApkIsRefused() {
        assertThrows(UpdateException::class.java) { updater().fetch(Release("2.0.0", emptyMap()), tmp.root) }
    }
}
