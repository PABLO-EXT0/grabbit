package com.grabbit.android.ui

import com.grabbit.android.browser.ReadablePage
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.PageProbe
import com.grabbit.android.ui.screens.PagePick
import com.grabbit.android.ui.screens.PageRead
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The reading of a pasted link's page, with a page that says what the test wants. */
class PageReadTest {
    private val link = "https://videos.example/watch/clip"

    private class FakePage(override var url: String?) : ReadablePage {
        override var loaded = true
        override var failed = false
        override val userAgent = "agent"
        var single: String? = null
        var page: String = """{"html":"<h1>hello</h1>","password":false,"video":false}"""
        var open = false
        var closed = false
        override fun open() {
            open = true
        }

        override fun close() {
            closed = true
        }

        override suspend fun ask(fn: String): Any? = if (fn == "single") single else page
    }

    private fun payload(token: String = "a") =
        """{"items":[{"title":"Clip","referer":"$link","variants":[
        {"url":"https://videos.example/get/360.mp4?t=$token","height":360},
        {"url":"https://videos.example/get/720.mp4?t=$token","height":720}]}]}"""

    private val signIn = """{"html":"<form></form>","password":true,"video":false}"""

    private var seconds = 0

    private fun kotlinx.coroutines.CoroutineScope.read(
        fake: FakePage, quiet: Boolean = false, quality: Int = 0, each: (PageRead, Int) -> Unit = { _, _ -> },
    ): PageRead {
        lateinit var read: PageRead
        read = PageRead(link, quiet, quality, this, { fake }) {
            yield()
            seconds++
            each(read, seconds)
        }
        return read
    }

    @Test
    fun `a sign-in page is shown to the user once, and its video is found after it`() = runBlocking {
        val fake = FakePage(link).apply { page = signIn }
        var shownAt = 0
        var shownAgain = false
        val read = read(fake) { r, second ->
            if (r.shown && shownAt == 0) {
                shownAt = second
                assertEquals(PageProbe.Step.ASKS, r.step)
                r.shown = false // the user puts it away
            } else if (r.shown) shownAgain = true
            if (second == 20) fake.single = payload()
        }
        read.run()
        assertTrue(shownAt > 0)
        assertFalse(shownAgain)
        assertNotNull(read.found)
        assertFalse(read.shown)
    }

    @Test
    fun `a link that downloads as it is never shows its page by itself`() = runBlocking {
        val fake = FakePage(link).apply { page = signIn }
        var everShown = false
        val read = read(fake, quiet = true) { r, second ->
            everShown = everShown || r.shown
            if (second == 12) fake.single = payload()
        }
        read.run()
        assertFalse(everShown)
    }

    @Test
    fun `download queues the quality picked, with the link read again`() = runBlocking {
        val fake = FakePage(link).apply { single = payload("old") }
        val read = read(fake)
        read.run()
        assertEquals("the best is picked to begin with", 0, read.selected)
        fake.single = payload("new")
        read.selected = 1
        val queued = mutableListOf<Triple<KvsPage.Item, String, String?>>()
        var done = 0
        val pick = PagePick { item, url, agent -> queued += Triple(item, url, agent) }
        read.download(pick) { done++ }
        read.download(pick) { done++ } // a second tap
        repeat(5) { yield() }
        val (item, url, agent) = queued.single()
        assertEquals("https://videos.example/get/360.mp4?t=new", item.variants.single().url)
        assertEquals(link, url)
        assertEquals("agent", agent)
        assertEquals(1, done)
    }

    @Test
    fun `cancelling closes the page`() = runBlocking {
        val fake = FakePage(link)
        val read = read(fake)
        val job = launch(start = CoroutineStart.UNDISPATCHED) { read.run() }
        repeat(3) { yield() }
        job.cancelAndJoin()
        read.close()
        assertTrue(fake.open)
        assertTrue(fake.closed)
        assertNull(read.page)
        assertNull(read.found)
    }

    @Test
    fun `a page without a video says so, and is given up in the end`() = runBlocking {
        val fake = FakePage(link)
        var saidNothing = 0
        val read = read(fake) { r, second ->
            if (r.step == PageProbe.Step.NOTHING && saidNothing == 0) saidNothing = second
        }
        read.run()
        assertTrue(saidNothing in PageProbe.SETTLE..PageProbe.SETTLE + 3)
        assertEquals(PageProbe.Step.TIMED_OUT, read.step)
        assertEquals(PageProbe.GIVE_UP, seconds)
        assertTrue(fake.closed)
        assertNull(read.page)
    }

    @Test
    fun `a page that fails or whose engine dies ends the reading, and can be tried again`() = runBlocking {
        val fake = FakePage(link)
        val read = read(fake) { _, second -> if (second == 3) fake.failed = true }
        read.run()
        assertEquals(PageProbe.Step.FAILED, read.step)
        assertNull(read.page)
        read.again()
        assertEquals(PageProbe.Step.READING, read.step)
        assertEquals(1, read.attempt)
    }
}
