package com.grabbit.android.ui

import com.grabbit.android.data.prefs.GrabbitSettings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first

/** Android 10+ gives the clipboard only to the focused window: one look per resume, once focus is there. */
class ClipboardCheck {
    private var due = false

    /** True when the clipboard can be read right away. */
    fun resumed(hasFocus: Boolean): Boolean {
        due = true
        return focusChanged(hasFocus)
    }

    fun focusChanged(hasFocus: Boolean): Boolean {
        if (!due || !hasFocus) return false
        due = false
        return true
    }
}

/**
 * The clipboard's text, or null without reading it when the setting is off. Waits for the stored setting:
 * on a cold start the screen's state still holds the default (on).
 */
suspend fun clipboardText(settings: Flow<GrabbitSettings>, read: () -> String?): String? =
    if (settings.first().clipboardAutoDetect) read() else null
