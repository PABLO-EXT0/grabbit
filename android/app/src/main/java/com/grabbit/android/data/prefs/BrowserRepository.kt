package com.grabbit.android.data.prefs

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.grabbit.android.core.BrowserData
import com.grabbit.android.core.Page
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

data class BrowserState(
    val startPage: String? = null,
    val bookmarks: List<Page> = emptyList(),
    val history: List<Page> = emptyList()
)

class BrowserRepository(private val context: Context) {
    private val startPage = stringPreferencesKey("browser_start")
    private val bookmarks = stringPreferencesKey("browser_bookmarks")
    private val history = stringPreferencesKey("browser_history")

    val state: Flow<BrowserState> = context.dataStore.data.map {
        BrowserState(it[startPage], BrowserData.decode(it[bookmarks]), BrowserData.decode(it[history]))
    }

    suspend fun visit(page: Page) {
        context.dataStore.edit {
            it[history] = BrowserData.encode(BrowserData.visited(BrowserData.decode(it[history]), page))
        }
    }

    suspend fun toggleBookmark(page: Page) {
        context.dataStore.edit {
            it[bookmarks] = BrowserData.encode(BrowserData.toggle(BrowserData.decode(it[bookmarks]), page))
        }
    }

    suspend fun setStartPage(url: String) {
        context.dataStore.edit { it[startPage] = url }
    }

    suspend fun clearHistory() {
        context.dataStore.edit { it.remove(history) }
    }
}
