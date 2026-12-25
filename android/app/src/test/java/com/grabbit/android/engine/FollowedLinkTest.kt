package com.grabbit.android.engine

import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobKind
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The browser says where the signed link leads: the file is downloaded from there, with no hidden video. */
class FollowedLinkTest {
    @get:Rule val tmp = TemporaryFolder()

    @Test fun theFileComesFromWhereTheSignedLinkLeads() = runBlocking {
        val body = ByteArray(300_000) { (it % 251).toByte() }
        val server = MockWebServer()
        server.enqueue(
            MockResponse().setResponseCode(206).setHeader("Content-Type", "video/mp4")
                .setHeader("Content-Range", "bytes 0-${body.size - 1}/${body.size}").setBody(Buffer().write(body))
        )
        val page = server.url("/videos/one/").toString()
        val calls = mutableListOf<String>()
        val handle = object : BrowserHandle {
            override val alive = true
            override fun topUrl() = page
            override suspend fun call(fn: String, vararg args: Any?): Any? {
                calls += fn
                if (fn == "resolve") {
                    val o = args[0] as JSONObject
                    InBrowserDownloader.onResolved(
                        o.getLong("jobId"), o.getString("nonce"), server.url("/get_video/1/sig/one_720p.mp4/").toString(), ""
                    )
                }
                return if (fn == "userAgent") "UA/1" else true
            }
            override suspend fun follow(url: String, referer: String, userAgent: String?) =
                Followed(206, server.url("/remote_control.php?file=one").toString())
        }
        InBrowserDownloader.register(handle)
        try {
            val job = DownloadJob(id = 91, url = page, title = "one.mp4", destDir = "", kind = JobKind.WEBVIEW, pageUrl = page)
            val file = InBrowserDownloader.fetch(OkHttpClient(), FakeJobDao(), job, page, tmp.root.resolve("job"), { null }) { _, _, _, _ -> }
            assertArrayEquals(body, file.readBytes())
            assertEquals("/remote_control.php?file=one", server.takeRequest().path)
            assertEquals(listOf("ready", "resolve", "userAgent"), calls)
        } finally {
            InBrowserDownloader.unregister(handle)
            server.shutdown()
        }
    }
}
