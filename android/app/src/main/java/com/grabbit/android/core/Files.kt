package com.grabbit.android.core

import android.content.ClipData
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import kotlinx.coroutines.CancellationException
import java.io.File
import java.io.FileOutputStream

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

    fun exists(context: Context, path: String): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && path.startsWith("Downloads/")) {
            return usableUri(context, path) != null
        }
        return File(path).isFile
    }

    fun sizeBytes(context: Context, path: String): Long {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && path.startsWith("Downloads/")) {
            val uri = usableUri(context, path) ?: return 0L
            val queried = runCatching {
                context.contentResolver.query(uri, arrayOf(MediaStore.Downloads.SIZE), null, null, null)
                    ?.use { if (it.moveToFirst() && !it.isNull(0)) it.getLong(0) else null }
            }.getOrNull()
            if (queried != null && queried >= 0L) return queried
            return runCatching {
                context.contentResolver.openFileDescriptor(uri, "r")?.use { it.statSize }?.takeIf { it >= 0L }
            }.getOrNull() ?: 0L
        }
        return File(path).takeIf { it.isFile }?.length() ?: 0L
    }

    fun copyToStaging(context: Context, path: String): File? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && path.startsWith("Downloads/")) {
            val uri = usableUri(context, path) ?: return null
            val fileName = path.substringAfterLast('/').ifBlank { "video.mp4" }
            val ext = fileName.substringAfterLast('.', "").ifBlank { "mp4" }
            val stem = Categories.safeFileName(fileName.substringBeforeLast('.', fileName), "video")
            val targetDir = File(StorageHelper.stagingDir(context), "compress-${System.nanoTime()}")
            if (!targetDir.mkdirs() && !targetDir.isDirectory) return null
            val staged = File(targetDir, "$stem.$ext")
            return try {
                val input = context.contentResolver.openInputStream(uri) ?: run {
                    targetDir.deleteRecursively()
                    return null
                }
                input.use { inp -> staged.outputStream().use { out -> inp.copyTo(out, bufferSize = 64 * 1024) } }
                staged.takeIf { it.isFile && it.length() > 0L } ?: run {
                    targetDir.deleteRecursively()
                    null
                }
            } catch (_: Throwable) {
                staged.delete()
                targetDir.deleteRecursively()
                null
            }
        }
        return File(path).takeIf { it.isFile }
    }

    /** The MediaStore steps of a replacement, apart from Android so that their order can be tested. */
    internal interface Shelf<T> {
        /** A new, still hidden entry. */
        fun add(name: String): T
        /** Writes all of [file] into [entry] and throws if it did not arrive whole. */
        fun write(entry: T, file: File)
        /** Makes [entry] visible and returns the name it really has. */
        fun publish(entry: T): String
        /** The new name, or null if it kept the old one. */
        fun rename(entry: T, name: String): String?
        /** True when [entry] is gone afterwards. */
        fun remove(entry: T): Boolean
    }

    /**
     * Puts [file] in place of the entry [old] without ever writing into it: the new copy is written and published
     * beside it, and only then is the old one removed. A kill or an error at any step leaves a whole video.
     * [record] is told which name holds the video whenever that changes. Returns that name, or null when the
     * original stays.
     */
    internal suspend fun <T> swap(
        shelf: Shelf<T>,
        old: T,
        oldName: String,
        file: File,
        record: suspend (name: String) -> Unit
    ): String? {
        val target = oldName.substringBeforeLast('.', oldName) + ".mp4"
        val entry = shelf.add(target)
        val saved = try {
            shelf.write(entry, file)
            shelf.publish(entry).also { record(it) }
        } catch (e: Throwable) {
            shelf.remove(entry)
            throw e
        }
        if (!shelf.remove(old)) {
            record(oldName)
            shelf.remove(entry)
            return null
        }
        // Android numbered the new copy because the original still had the name.
        val final = if (saved == target) saved else shelf.rename(entry, target) ?: saved
        if (final != saved) record(final)
        return final
    }

    /**
     * Replaces the video saved at [originalPath] with [compressedFile] and returns its saved path, or null when the
     * original was kept. [onMoved] stores the path of the video each time it changes.
     */
    suspend fun replaceFromStaging(
        context: Context,
        originalPath: String,
        compressedFile: File,
        onMoved: suspend (path: String) -> Unit
    ): String? {
        if (!compressedFile.isFile || compressedFile.length() <= 0L) return null
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q || !originalPath.startsWith("Downloads/")) {
            return compressedFile.absolutePath
        }
        // Gone meanwhile (deleted by the user): there is nothing to replace, and nothing to bring back.
        val old = usableUri(context, originalPath) ?: return null
        val (folder, oldName) = splitSavedPath(originalPath) ?: return null
        val prefix = "Downloads/" + folder.removePrefix("Download/")
        return try {
            swap(MediaShelf(context, folder), old, oldName, compressedFile) { onMoved(prefix + it) }
                ?.let { prefix + it }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            null
        }
    }

    private class MediaShelf(context: Context, private val folder: String) : Shelf<Uri> {
        private val resolver = context.contentResolver

        override fun add(name: String): Uri {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, "video/mp4")
                put(MediaStore.Downloads.RELATIVE_PATH, folder)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            return resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: error("Android refused to create the compressed file in Downloads")
        }

        override fun write(entry: Uri, file: File) {
            val out = resolver.openOutputStream(entry) ?: error("Could not write compressed file to Downloads")
            out.use { o ->
                file.inputStream().use { it.copyTo(o, bufferSize = 64 * 1024) }
                o.flush()
                (o as? FileOutputStream)?.fd?.sync()
            }
            val written = resolver.openFileDescriptor(entry, "r")?.use { it.statSize }
            check(written == file.length()) { "The compressed file was not written whole" }
        }

        override fun publish(entry: Uri): String {
            val values = ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }
            check(resolver.update(entry, values, null, null) > 0) { "Could not publish the compressed file" }
            return nameOf(entry) ?: error("The compressed file disappeared")
        }

        override fun rename(entry: Uri, name: String): String? = runCatching {
            val values = ContentValues().apply { put(MediaStore.Downloads.DISPLAY_NAME, name) }
            if (resolver.update(entry, values, null, null) > 0) nameOf(entry) else null
        }.getOrNull()

        override fun remove(entry: Uri): Boolean = runCatching {
            resolver.delete(entry, null, null) > 0 ||
                resolver.query(entry, arrayOf(MediaStore.Downloads._ID), null, null, null)?.use { !it.moveToFirst() } == true
        }.getOrDefault(false)

        private fun nameOf(entry: Uri): String? =
            resolver.query(entry, arrayOf(MediaStore.Downloads.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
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
        val send = sendIntent(context, paths) ?: return NOT_FOUND
        val chooser = Intent.createChooser(send, "Share").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(chooser) }.exceptionOrNull()?.let { "Nothing can take this file." }
    }

    /** The files as content addresses with leave to read them, or null when none can be handed over. */
    fun sendIntent(context: Context, paths: List<String>): Intent? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
        val uris = ArrayList(paths.mapNotNull { usableUri(context, it) })
        if (uris.isEmpty()) return null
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
        return send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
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
