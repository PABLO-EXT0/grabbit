package com.grabbit.android.core

import android.content.ClipData
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import java.io.File

/**
 * What can be done with a finished download, found again from the path StorageHelper returned.
 * shortcut: Android 8/9 only gets delete and rename; opening there needs a FileProvider.
 */
object Files {
    const val NOT_FOUND = "File not found. It was moved or deleted."

    /** "Downloads/Grabbit/Video/a.mp4" as MediaStore knows it: ("Download/Grabbit/Video/", "a.mp4"). */
    internal fun splitSavedPath(path: String): Pair<String, String>? {
        if (!path.startsWith("Downloads/")) return null
        val rest = path.removePrefix("Downloads/")
        val name = rest.substringAfterLast('/')
        if (name.isEmpty()) return null
        val folder = rest.dropLast(name.length)
        return "Download/$folder" to name
    }

    fun find(context: Context, path: String): Uri? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
        val (folder, name) = splitSavedPath(path) ?: return null
        return runCatching {
            val base = MediaStore.Downloads.EXTERNAL_CONTENT_URI
            context.contentResolver.query(
                base,
                arrayOf(MediaStore.Downloads._ID),
                "${MediaStore.Downloads.RELATIVE_PATH} = ? AND ${MediaStore.Downloads.DISPLAY_NAME} = ?",
                arrayOf(folder, name),
                null
            )?.use { if (it.moveToFirst()) ContentUris.withAppendedId(base, it.getLong(0)) else null }
        }.getOrNull()
    }

    private fun usableUri(context: Context, path: String): Uri? = find(context, path)?.takeIf { uri ->
        // MediaStore can still list a file that something else has removed from disk.
        runCatching { context.contentResolver.openFileDescriptor(uri, "r")?.use { true } }.getOrNull() == true
    }

    fun viewIntent(context: Context, path: String): Intent? {
        val uri = usableUri(context, path) ?: return null
        return Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, context.contentResolver.getType(uri) ?: "*/*")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    /** Returns what went wrong, or null. */
    fun open(context: Context, path: String): String? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return "Open it from your file manager: $path"
        val intent = viewIntent(context, path) ?: return NOT_FOUND
        return runCatching { context.startActivity(intent) }.exceptionOrNull()?.let { "No app can open this file." }
    }

    fun share(context: Context, paths: List<String>): String? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return "Share it from your file manager."
        val uris = ArrayList(paths.mapNotNull { usableUri(context, it) })
        if (uris.isEmpty()) return NOT_FOUND
        val types = uris.map { context.contentResolver.getType(it) ?: "*/*" }.distinct()
        val send = if (uris.size == 1) {
            Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, uris[0])
        } else {
            Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
        }
        send.type = types.singleOrNull() ?: "*/*"
        send.clipData = ClipData.newRawUri(null, uris[0]).also { clip ->
            uris.drop(1).forEach { clip.addItem(ClipData.Item(it)) }
        }
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        val chooser = Intent.createChooser(send, "Share").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(chooser) }.exceptionOrNull()?.let { "Nothing can take this file." }
    }

    /** True when the file is gone afterwards. */
    fun delete(context: Context, path: String): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            val file = File(path)
            return !file.exists() || file.delete()
        }
        val uri = find(context, path) ?: return true
        return runCatching { context.contentResolver.delete(uri, null, null) > 0 }.getOrDefault(false)
    }

    /** Renames the file, keeping its extension. Returns the new saved path, or null if that failed. */
    fun rename(context: Context, path: String, newName: String): String? {
        val oldName = path.substringAfterLast('/')
        val extension = oldName.substringAfterLast('.', "")
        val safe = Categories.safeFileName(newName, oldName)
        val wanted = if (extension.isEmpty()) safe else Categories.withExtension(safe, extension)
        if (wanted == oldName) return path
        val folder = path.dropLast(oldName.length)
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            val target = File(folder + wanted)
            return target.absolutePath.takeIf { !target.exists() && File(path).renameTo(target) }
        }
        val uri = usableUri(context, path) ?: return null
        return runCatching {
            val resolver = context.contentResolver
            val values = ContentValues().apply { put(MediaStore.Downloads.DISPLAY_NAME, wanted) }
            check(resolver.update(uri, values, null, null) > 0)
            val saved = resolver.query(uri, arrayOf(MediaStore.Downloads.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null } ?: wanted
            folder + saved
        }.getOrNull()
    }
}
