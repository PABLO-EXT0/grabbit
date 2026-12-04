package com.grabbit.android.data.prefs

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "grabbit_settings")

data class GrabbitSettings(
    val segments: Int = 8,
    val maxConcurrent: Int = 3,
    val maxHeight: Int? = null, // null = Best available
    val categorizeByType: Boolean = true,
    val clipboardAutoDetect: Boolean = true,
    val playlistLimit: Int = 200
)

class SettingsRepository(private val context: Context) {
    private object Keys {
        val SEGMENTS = intPreferencesKey("segments")
        val MAX_CONCURRENT = intPreferencesKey("max_concurrent")
        val MAX_HEIGHT = intPreferencesKey("max_height")
        val CATEGORIZE = booleanPreferencesKey("categorize")
        val CLIPBOARD_DETECT = booleanPreferencesKey("clipboard_detect")
        val PLAYLIST_LIMIT = intPreferencesKey("playlist_limit")
    }

    val settings: Flow<GrabbitSettings> = context.dataStore.data.map { prefs ->
        val h = prefs[Keys.MAX_HEIGHT] ?: 0
        GrabbitSettings(
            segments = prefs[Keys.SEGMENTS] ?: 8,
            maxConcurrent = prefs[Keys.MAX_CONCURRENT] ?: 3,
            maxHeight = if (h <= 0) null else h,
            categorizeByType = prefs[Keys.CATEGORIZE] ?: true,
            clipboardAutoDetect = prefs[Keys.CLIPBOARD_DETECT] ?: true,
            playlistLimit = prefs[Keys.PLAYLIST_LIMIT] ?: 200
        )
    }

    suspend fun setSegments(value: Int) {
        context.dataStore.edit { it[Keys.SEGMENTS] = value.coerceIn(1, 16) }
    }

    suspend fun setMaxConcurrent(value: Int) {
        context.dataStore.edit { it[Keys.MAX_CONCURRENT] = value.coerceIn(1, 5) }
    }

    suspend fun setMaxHeight(height: Int?) {
        context.dataStore.edit { it[Keys.MAX_HEIGHT] = height ?: 0 }
    }

    suspend fun setCategorizeByType(enabled: Boolean) {
        context.dataStore.edit { it[Keys.CATEGORIZE] = enabled }
    }

    suspend fun setClipboardAutoDetect(enabled: Boolean) {
        context.dataStore.edit { it[Keys.CLIPBOARD_DETECT] = enabled }
    }

    suspend fun setPlaylistLimit(limit: Int) {
        context.dataStore.edit { it[Keys.PLAYLIST_LIMIT] = limit }
    }
}
