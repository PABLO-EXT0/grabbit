package com.grabbit.android.data.prefs

import android.app.UiModeManager
import android.content.Context
import android.os.Build

/**
 * The chosen look where it can be read before the settings file is: for the first frame, and, from
 * Android 12, for the launch screen the system draws by itself.
 */
class LookMemory(private val context: Context) {
    private val prefs = context.getSharedPreferences("look", Context.MODE_PRIVATE)

    fun last(): ThemeMode = storedTheme(prefs.getString(KEY, null))

    fun remember(mode: ThemeMode) {
        if (mode == last()) return
        prefs.edit().putString(KEY, mode.name).apply()
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        // Kept by the system. AUTO here means "as the rest of the phone".
        context.getSystemService(UiModeManager::class.java)?.setApplicationNightMode(
            when (mode) {
                ThemeMode.AUTO -> UiModeManager.MODE_NIGHT_AUTO
                ThemeMode.LIGHT -> UiModeManager.MODE_NIGHT_NO
                ThemeMode.DARK -> UiModeManager.MODE_NIGHT_YES
            }
        )
    }

    private companion object {
        const val KEY = "theme"
    }
}
