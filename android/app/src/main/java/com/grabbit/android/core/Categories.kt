package com.grabbit.android.core

import java.util.Locale

/**
 * Port of grabbit/core/categories.py: sorts downloads into subfolders by file extension.
 */
object Categories {
    private const val MAX_NAME_BYTES = 180

    private val groups = mapOf(
        "Video" to setOf("3gp", "avi", "flv", "m4v", "mkv", "mov", "mp4", "mpeg", "mpg", "ogv", "ts", "webm", "wmv"),
        "Audio" to setOf("aac", "flac", "m4a", "mp3", "oga", "ogg", "opus", "wav", "wma"),
        "Archives" to setOf("7z", "bz2", "gz", "iso", "rar", "tar", "tbz2", "tgz", "txz", "xz", "zip", "zst"),
        "Documents" to setOf("csv", "doc", "docx", "epub", "md", "odp", "ods", "odt", "pdf", "ppt", "pptx", "rtf", "txt", "xls", "xlsx"),
    )

    private val extToCategory: Map<String, String> = buildMap {
        for ((folder, exts) in groups) {
            for (ext in exts) {
                put(ext, folder)
            }
        }
    }

    fun categoryForFile(fileName: String): String {
        val ext = fileName.substringAfterLast('.', "").lowercase(Locale.ROOT)
        return extToCategory[ext] ?: "Other"
    }

    fun safeFileName(raw: String, fallback: String = "download"): String {
        val cleaned = raw
            .replace(Regex("[\\\\/:*?\"<>|\\x00-\\x1F]"), "_")
            .replace(Regex("\\s+"), " ")
            .trim()
            .trim('.')
        val name = cleaned.ifEmpty { fallback }
        // Keep the extension when shortening: without it Android cannot tell what the file is.
        val ext = name.substringAfterLast('.', "")
        return if (ext.lowercase(Locale.ROOT) in extToCategory) withExtension(name.dropLast(ext.length + 1), ext)
        else truncate(name, MAX_NAME_BYTES)
    }

    /** "title" + "mp4" -> a file name that ends in .mp4 and fits the 255-byte limit with room to spare. */
    fun withExtension(title: String, ext: String): String {
        val clean = title.replace(Regex("[\\\\/:*?\"<>|\\x00-\\x1F]"), "_").trim().trim('.')
        val stem = if (clean.endsWith(".$ext", ignoreCase = true)) clean.dropLast(ext.length + 1) else clean
        return truncate(stem.ifEmpty { "download" }, MAX_NAME_BYTES - ext.length - 1) + ".$ext"
    }

    private fun truncate(text: String, maxBytes: Int): String {
        var end = minOf(text.length, maxBytes)
        while (end > 0 && text.substring(0, end).toByteArray().size > maxBytes) end--
        if (end in 1 until text.length && text[end - 1].isHighSurrogate()) end--
        return text.substring(0, end).trim()
    }

    fun formatBytes(bytes: Long): String {
        if (bytes < 0) return "—"
        if (bytes < 1024) return "$bytes B"
        val units = arrayOf("KB", "MB", "GB", "TB")
        var value = bytes.toDouble()
        var idx = -1
        while (value >= 1024.0 && idx < units.lastIndex) {
            value /= 1024.0
            idx++
        }
        return String.format(Locale.US, "%.1f %s", value, units[idx])
    }
}
