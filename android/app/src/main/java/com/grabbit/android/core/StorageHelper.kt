package com.grabbit.android.core

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import java.io.File

/**
 * Exports completed downloads from the app's private staging directory into public Downloads/Grabbit
 * (optionally categorized into Video/Audio/Archives/Documents/Other).
 */
object StorageHelper {

    fun stagingDir(context: Context): File {
        val dir = File(context.getExternalFilesDir(null) ?: context.filesDir, "staging")
        if (!dir.exists()) dir.mkdirs()
        return dir
    }

    fun exportToDownloads(
        context: Context,
        sourceFile: File,
        subFolder: String?,
        categorize: Boolean
    ): String {
        val fileName = Categories.safeFileName(sourceFile.name)
        val category = if (categorize) Categories.categoryForFile(fileName) else null
        val relativeParts = buildList {
            add("Grabbit")
            if (!subFolder.isNullOrBlank()) add(Categories.safeFileName(subFolder, "Playlist"))
            if (!category.isNullOrBlank()) add(category)
        }
        val relativeSubPath = relativeParts.joinToString("/")

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val ext = fileName.substringAfterLast('.', "").lowercase()
            val mimeType = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
                ?: "application/octet-stream"

            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                put(MediaStore.Downloads.MIME_TYPE, mimeType)
                put(
                    MediaStore.Downloads.RELATIVE_PATH,
                    "${Environment.DIRECTORY_DOWNLOADS}/$relativeSubPath"
                )
                put(MediaStore.Downloads.IS_PENDING, 1)
            }

            val resolver = context.contentResolver
            val uri: Uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: error("Android refused to create the file in Downloads")

            try {
                val out = resolver.openOutputStream(uri) ?: error("Could not write to Downloads")
                out.use { o -> sourceFile.inputStream().use { it.copyTo(o, bufferSize = 64 * 1024) } }
            } catch (e: Throwable) {
                resolver.delete(uri, null, null)
                throw e
            }

            values.clear()
            values.put(MediaStore.Downloads.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            sourceFile.delete()
            // MediaStore renames duplicates, so ask what the file is really called.
            val saved = resolver.query(uri, arrayOf(MediaStore.Downloads.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null } ?: fileName
            return "Downloads/$relativeSubPath/$saved"
        } else {
            @Suppress("DEPRECATION")
            val downloadsRoot = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            val targetDir = File(downloadsRoot, relativeSubPath)
            if (!targetDir.exists()) targetDir.mkdirs()
            val targetFile = uniqueFile(targetDir, fileName)
            sourceFile.copyTo(targetFile, overwrite = false)
            sourceFile.delete()
            return targetFile.absolutePath
        }
    }

    private fun uniqueFile(dir: File, name: String): File {
        var candidate = File(dir, name)
        if (!candidate.exists()) return candidate
        val stem = name.substringBeforeLast('.', name)
        val ext = if ('.' in name) ".${name.substringAfterLast('.')}" else ""
        var i = 1
        while (candidate.exists()) {
            candidate = File(dir, "$stem ($i)$ext")
            i++
        }
        return candidate
    }
}
