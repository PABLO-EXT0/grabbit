package com.grabbit.android.core

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/**
 * Questions to one page's content script (assets/extensions/grabbit/bridge.js), matched to their answers.
 * [send] delivers a message to the page. Safe from any thread.
 */
class PageCalls(private val send: (JSONObject) -> Unit) {
    private val next = AtomicInteger()
    private val pending = ConcurrentHashMap<Int, CompletableDeferred<Any?>>()
    @Volatile private var closed = false

    /** The page's answer, or null when it has none, went away or stayed silent for [timeoutMs]. */
    suspend fun call(fn: String, args: Array<out Any?>, timeoutMs: Long = TIMEOUT_MS): Any? {
        if (closed) return null
        val id = next.incrementAndGet()
        val answer = CompletableDeferred<Any?>()
        pending[id] = answer
        return try {
            send(JSONObject().put("type", "cmd").put("id", id).put("fn", fn).put("args", JSONArray(args.toList())))
            if (closed) null else withTimeoutOrNull(timeoutMs) { answer.await() }
        } finally {
            pending.remove(id)
        }
    }

    fun answer(id: Int, value: Any?) {
        pending[id]?.complete(value.takeUnless { it === JSONObject.NULL })
    }

    fun close() {
        closed = true
        pending.values.forEach { it.complete(null) }
    }

    private companion object {
        const val TIMEOUT_MS = 15_000L
    }
}
