package com.grabbit.android.core

import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PageCallsTest {
    @Test
    fun aCallGetsItsOwnAnswer() = runBlocking {
        val sent = mutableListOf<JSONObject>()
        val calls = PageCalls { sent += it }
        val first = async { calls.call("ready", emptyArray()) }
        val second = async { calls.call("trigger", arrayOf<Any?>(7L, "https://s.test/get_video/1")) }
        yield()
        assertEquals("trigger", sent[1].getString("fn"))
        assertEquals(7, sent[1].getJSONArray("args").getInt(0))
        calls.answer(sent[1].getInt("id"), "two")
        calls.answer(sent[0].getInt("id"), true)
        assertEquals(true, first.await())
        assertEquals("two", second.await())
    }

    @Test
    fun aPageThatLeftOrStaysSilentAnswersNothing() = runBlocking {
        val calls = PageCalls {}
        assertNull(calls.call("ready", emptyArray(), timeoutMs = 10))
        val waiting = async { calls.call("ready", emptyArray()) }
        yield()
        calls.close()
        assertNull(waiting.await())
        assertNull(calls.call("ready", emptyArray()))
    }
}
