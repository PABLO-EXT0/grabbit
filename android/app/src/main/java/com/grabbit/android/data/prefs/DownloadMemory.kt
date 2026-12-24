package com.grabbit.android.data.prefs

import android.content.Context
import com.grabbit.android.core.DownloadRules
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Small local memory: links finished once (even if removed from the list) and files already compressed. */
class DownloadMemory(context: Context) {
    private val prefs = context.getSharedPreferences("grabbit_memory", Context.MODE_PRIVATE)
    private val _compressed = MutableStateFlow(prefs.getStringSet(COMPRESSED, emptySet()).orEmpty().toSet())
    val compressed: StateFlow<Set<String>> = _compressed.asStateFlow()

    @Synchronized fun finished(): Set<String> = prefs.getStringSet(FINISHED, emptySet()).orEmpty().toSet()

    @Synchronized fun addFinished(url: String, path: String?) {
        val entry = DownloadRules.rememberEntry(url, path)
        val next = finished().filterNot { it.substringBefore(DownloadRules.SEP) == url }.takeLast(MAX - 1) + entry
        prefs.edit().putStringSet(FINISHED, next.toSet()).apply()
    }

    /** The waiting downloads that were told to go first, the next one at the head. */
    private val _goFirst = MutableStateFlow(
        prefs.getString(GO_FIRST, "").orEmpty().split(',').mapNotNull { it.toLongOrNull() }
    )
    val goFirst: StateFlow<List<Long>> = _goFirst.asStateFlow()

    @Synchronized fun addGoFirst(id: Long, waiting: Set<Long>) {
        val next = (listOf(id) + _goFirst.value.filter { it != id && it in waiting }).take(MAX_FIRST)
        _goFirst.value = next
        prefs.edit().putString(GO_FIRST, next.joinToString(",")).apply()
    }

    @Synchronized fun addCompressed(path: String) {
        val next = (_compressed.value + path).toList().takeLast(MAX).toSet()
        _compressed.value = next
        prefs.edit().putStringSet(COMPRESSED, next).apply()
    }

    private companion object {
        const val FINISHED = "finished"
        const val COMPRESSED = "compressed"
        const val GO_FIRST = "goFirst"
        const val MAX = 5000
        const val MAX_FIRST = 200
    }
}
