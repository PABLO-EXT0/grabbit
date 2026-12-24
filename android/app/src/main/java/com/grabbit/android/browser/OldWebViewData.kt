package com.grabbit.android.browser

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import com.grabbit.android.core.OldWebViewCookies
import java.io.File
import org.json.JSONObject

/** What the WebView browser of 1.6 left in the app's private storage. */
internal object OldWebViewData {
    private const val PREFS = "browser_engine"
    private const val DONE = "webview_cookies_moved"

    private fun folder(context: Context) = File(context.applicationInfo.dataDir, "app_webview")

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** The cookies still to hand over; empty when there are none or it was done before. */
    fun pendingCookies(context: Context): List<JSONObject> {
        if (prefs(context).getBoolean(DONE, false)) return emptyList()
        val source = listOf("Default/Cookies", "Cookies").map { File(folder(context), it) }.firstOrNull { it.isFile }
        val cookies = source?.let { runCatching { read(context, it) }.getOrNull() }
        // Nothing to move, or a database that cannot be read: do not look again.
        if (cookies.isNullOrEmpty()) done(context)
        return cookies.orEmpty()
    }

    fun done(context: Context) = prefs(context).edit().putBoolean(DONE, true).apply()

    /** For "Clear browser data": the old sign-ins go too. */
    fun delete(context: Context) {
        done(context)
        folder(context).deleteRecursively()
        File(context.cacheDir, "WebView").deleteRecursively()
    }

    private fun read(context: Context, source: File): List<JSONObject> {
        // A copy, so that a journal left behind can be replayed without touching the original.
        val work = File(context.cacheDir, "old-cookies").apply { mkdirs() }
        try {
            for (suffix in listOf("", "-journal", "-wal")) {
                val file = File(source.path + suffix)
                if (file.isFile) file.copyTo(File(work, "Cookies$suffix"), overwrite = true)
            }
            val now = System.currentTimeMillis() / 1000
            return SQLiteDatabase.openDatabase(File(work, "Cookies").path, null, SQLiteDatabase.OPEN_READWRITE).use { db ->
                db.rawQuery(OldWebViewCookies.QUERY, null).use { cursor ->
                    buildList {
                        while (cursor.moveToNext()) OldWebViewCookies.convert(row(cursor), now)?.let(::add)
                    }
                }
            }
        } finally {
            work.deleteRecursively()
        }
    }

    private fun row(cursor: Cursor): Map<String, String?> = buildMap {
        for (i in 0 until cursor.columnCount) {
            if (cursor.getType(i) == Cursor.FIELD_TYPE_BLOB) {
                if (cursor.getBlob(i)?.isNotEmpty() == true) put("has_" + cursor.getColumnName(i), "1")
            } else put(cursor.getColumnName(i), cursor.getString(i))
        }
    }
}
