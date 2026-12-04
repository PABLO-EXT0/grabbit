package com.grabbit.android.engine

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PageCookiesTest {
    @Test
    fun browserCookiesStopAtAnotherHost() {
        MockWebServer().use { server ->
            server.start()
            val start = server.url("/list").newBuilder().host("localhost").build()
            val other = server.url("/elsewhere").newBuilder().host("127.0.0.1").build()
            server.enqueue(MockResponse().setResponseCode(302).addHeader("Location", other.toString()))
            server.enqueue(MockResponse())

            PlaylistExtractor.withCookies(OkHttpClient(), start.toString(), "id=1")
                .newCall(Request.Builder().url(start).build()).execute().close()

            assertEquals("id=1", server.takeRequest().getHeader("Cookie"))
            assertNull(server.takeRequest().getHeader("Cookie"))
        }
    }
}
