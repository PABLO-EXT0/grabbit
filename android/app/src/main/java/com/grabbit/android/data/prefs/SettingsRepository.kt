package com.grabbit.android.data.prefs

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.grabbit.android.core.ListPrefs
import com.grabbit.android.core.Quality
import com.grabbit.android.core.SortKey
import com.grabbit.android.core.StatusFilter
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

internal val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "grabbit_settings")

/** Stored by name. */
enum class ThemeMode { AUTO, DARK, LIGHT }

/** What was stored. It was only ever written when someone picked a look, so nothing stored means the system's. */
internal fun storedTheme(raw: String?): ThemeMode = ThemeMode.entries.firstOrNull { it.name == raw } ?: ThemeMode.AUTO

/** Re-encode finished videos; [bitsPerPixel] sets the target bitrate (0 = off). */
enum class CompressMode(val label: String, val bitsPerPixel: Double) {
    OFF("Off", 0.0),
    LIGHT("Light", 0.10),
    BALANCED("Balanced", 0.07),
    SMALL("Small", 0.045)
}

data class GrabbitSettings(
    val segments: Int = 8,
    val maxConcurrent: Int = 3,
    val maxHeight: Int? = null, // null = Best available, Quality.AUDIO = audio only
    val categorizeByType: Boolean = true,
    val clipboardAutoDetect: Boolean = true,
    val playlistLimit: Int = 200,
    val wifiOnly: Boolean = false,
    val checkUpdates: Boolean = true,
    val themeMode: ThemeMode = ThemeMode.AUTO,
    val compress: CompressMode = CompressMode.OFF, // auto-compress after download
    val compressTab: CompressMode? = null, // Compress screen's own preset; null follows [compress]
    val keepAwake: Boolean = false,
    val siteOrder: List<String> = emptyList(),
    val speedPreset: String = "full",
    val defaultSiteConcurrent: Int = 0,
    val siteConcurrency: Map<String, Int> = emptyMap()
)

class SettingsRepository(private val context: Context) {
    private object Keys {
        val SEGMENTS = intPreferencesKey("segments")
        val MAX_CONCURRENT = intPreferencesKey("max_concurrent")
        val MAX_HEIGHT = intPreferencesKey("max_height")
        val CATEGORIZE = booleanPreferencesKey("categorize")
        val CLIPBOARD_DETECT = booleanPreferencesKey("clipboard_detect")
        val PLAYLIST_LIMIT = intPreferencesKey("playlist_limit")
        val WIFI_ONLY = booleanPreferencesKey("wifi_only")
        val CHECK_UPDATES = booleanPreferencesKey("check_updates")
        val COMPRESS = stringPreferencesKey("compress")
        val COMPRESS_TAB = stringPreferencesKey("compress_tab")
        val KEEP_AWAKE = booleanPreferencesKey("keep_awake")
        val THEME_MODE = stringPreferencesKey("theme_mode")
        val SITE_ORDER = stringPreferencesKey("site_order")
        val SPEED_PRESET = stringPreferencesKey("speed_preset")
        val DEFAULT_SITE_CONCURRENT = intPreferencesKey("default_site_concurrent")
        val SITE_CONCURRENCY = stringPreferencesKey("site_concurrency")
        val LIST_STATUS = stringPreferencesKey("list_status")
        val LIST_TYPE = stringPreferencesKey("list_type")
        val LIST_SITE = stringPreferencesKey("list_site")
        val LIST_SORT = stringPreferencesKey("list_sort")
        val LIST_ASCENDING = booleanPreferencesKey("list_ascending")
        val LIST_ACTIVE_FIRST = booleanPreferencesKey("list_active_first")
    }

    val settings: Flow<GrabbitSettings> = context.dataStore.data.map { prefs ->
        val h = prefs[Keys.MAX_HEIGHT] ?: 0
        GrabbitSettings(
            segments = prefs[Keys.SEGMENTS] ?: 8,
            maxConcurrent = prefs[Keys.MAX_CONCURRENT] ?: 3,
            maxHeight = when {
                h == AUDIO_STORED -> Quality.AUDIO
                h <= 0 -> null
                else -> h
            },
            categorizeByType = prefs[Keys.CATEGORIZE] ?: true,
            clipboardAutoDetect = prefs[Keys.CLIPBOARD_DETECT] ?: true,
            playlistLimit = prefs[Keys.PLAYLIST_LIMIT] ?: 200,
            wifiOnly = prefs[Keys.WIFI_ONLY] ?: false,
            checkUpdates = prefs[Keys.CHECK_UPDATES] ?: true,
            themeMode = storedTheme(prefs[Keys.THEME_MODE]),
            compress = CompressMode.entries.firstOrNull { it.name == prefs[Keys.COMPRESS] } ?: CompressMode.OFF,
            compressTab = CompressMode.entries.firstOrNull { it.name == prefs[Keys.COMPRESS_TAB] && it != CompressMode.OFF },
            keepAwake = prefs[Keys.KEEP_AWAKE] ?: false,
            siteOrder = prefs[Keys.SITE_ORDER]
                ?.split(',')
                ?.map { it.trim().lowercase().removePrefix("www.") }
                ?.filter { it.isNotEmpty() }
                ?.distinct()
                ?: emptyList(),
            speedPreset = prefs[Keys.SPEED_PRESET]?.takeIf { it in SPEED_PRESETS } ?: "full",
            defaultSiteConcurrent = (prefs[Keys.DEFAULT_SITE_CONCURRENT] ?: 0).coerceIn(0, 10),
            siteConcurrency = parseSiteConcurrency(prefs[Keys.SITE_CONCURRENCY])
        )
    }

    val listPrefs: Flow<ListPrefs> = context.dataStore.data.map { prefs ->
        ListPrefs(
            status = StatusFilter.entries.firstOrNull { it.name == prefs[Keys.LIST_STATUS] } ?: StatusFilter.ALL,
            type = prefs[Keys.LIST_TYPE],
            site = prefs[Keys.LIST_SITE],
            sort = SortKey.entries.firstOrNull { it.name == prefs[Keys.LIST_SORT] } ?: SortKey.DATE,
            ascending = prefs[Keys.LIST_ASCENDING] ?: false,
            activeFirst = prefs[Keys.LIST_ACTIVE_FIRST] ?: true
        )
    }

    suspend fun setListPrefs(value: ListPrefs) {
        context.dataStore.edit {
            it[Keys.LIST_STATUS] = value.status.name
            if (value.type == null) it.remove(Keys.LIST_TYPE) else it[Keys.LIST_TYPE] = value.type
            if (value.site == null) it.remove(Keys.LIST_SITE) else it[Keys.LIST_SITE] = value.site
            it[Keys.LIST_SORT] = value.sort.name
            it[Keys.LIST_ASCENDING] = value.ascending
            it[Keys.LIST_ACTIVE_FIRST] = value.activeFirst
        }
    }

    suspend fun setThemeMode(mode: ThemeMode) {
        context.dataStore.edit { it[Keys.THEME_MODE] = mode.name }
    }

    suspend fun setSiteOrder(hosts: List<String>) {
        val normalized = hosts
            .map { it.trim().lowercase().removePrefix("www.") }
            .filter { it.isNotEmpty() }
            .distinct()
        context.dataStore.edit {
            if (normalized.isEmpty()) it.remove(Keys.SITE_ORDER)
            else it[Keys.SITE_ORDER] = normalized.joinToString(",")
        }
    }

    suspend fun setSpeedPreset(preset: String) {
        val normalized = preset.trim().lowercase().takeIf { it in SPEED_PRESETS } ?: "full"
        context.dataStore.edit { it[Keys.SPEED_PRESET] = normalized }
    }

    suspend fun setDefaultSiteConcurrent(limit: Int) {
        context.dataStore.edit { it[Keys.DEFAULT_SITE_CONCURRENT] = limit.coerceIn(0, 10) }
    }

    suspend fun setSiteConcurrency(host: String, limit: Int?) {
        val normalized = host.trim().lowercase().removePrefix("www.")
        if (normalized.isEmpty()) return
        context.dataStore.edit { prefs ->
            val map = parseSiteConcurrency(prefs[Keys.SITE_CONCURRENCY]).toMutableMap()
            val clean = limit?.coerceIn(0, 10) ?: 0
            if (clean <= 0) map.remove(normalized) else map[normalized] = clean
            if (map.isEmpty()) prefs.remove(Keys.SITE_CONCURRENCY)
            else prefs[Keys.SITE_CONCURRENCY] = map.entries.joinToString(",") { "${it.key}=${it.value}" }
        }
    }

    private fun parseSiteConcurrency(raw: String?): Map<String, Int> {
        if (raw.isNullOrBlank()) return emptyMap()
        val result = LinkedHashMap<String, Int>()
        for (entry in raw.split(',')) {
            val eq = entry.indexOf('=')
            if (eq <= 0) continue
            val host = entry.substring(0, eq).trim().lowercase().removePrefix("www.")
            val limit = entry.substring(eq + 1).trim().toIntOrNull()?.takeIf { it in 1..10 } ?: continue
            if (host.isNotEmpty()) result[host] = limit
        }
        return result
    }

    suspend fun setCompress(mode: CompressMode) {
        context.dataStore.edit { it[Keys.COMPRESS] = mode.name }
    }

    /** Sets the Compress screen's own preset; null goes back to following the auto-compress one. */
    suspend fun setCompressTab(mode: CompressMode?) {
        context.dataStore.edit {
            if (mode == null || mode == CompressMode.OFF) it.remove(Keys.COMPRESS_TAB)
            else it[Keys.COMPRESS_TAB] = mode.name
        }
    }

    suspend fun setKeepAwake(enabled: Boolean) {
        context.dataStore.edit { it[Keys.KEEP_AWAKE] = enabled }
    }

    suspend fun setWifiOnly(enabled: Boolean) {
        context.dataStore.edit { it[Keys.WIFI_ONLY] = enabled }
    }

    suspend fun setCheckUpdates(enabled: Boolean) {
        context.dataStore.edit { it[Keys.CHECK_UPDATES] = enabled }
    }

    suspend fun setSegments(value: Int) {
        context.dataStore.edit { it[Keys.SEGMENTS] = value.coerceIn(1, 16) }
    }

    suspend fun setMaxConcurrent(value: Int) {
        context.dataStore.edit { it[Keys.MAX_CONCURRENT] = value.coerceIn(1, 5) }
    }

    suspend fun setMaxHeight(height: Int?) {
        context.dataStore.edit {
            it[Keys.MAX_HEIGHT] = if (height == Quality.AUDIO) AUDIO_STORED else height ?: 0
        }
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

    private companion object {
        // 0 was already taken: it is how "best available" is stored.
        const val AUDIO_STORED = -2
        val SPEED_PRESETS = setOf("full", "half", "quiet")
    }
}
