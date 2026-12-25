package com.grabbit.android.core

import java.net.URLDecoder

/** What can be told about a torrent without the torrent engine. */
object Torrents {
    /** No honest .torrent file is larger. */
    const val MAX_FILE = 10 shl 20
    const val MAX_MAGNET = 65536
    const val MIME = "application/x-bittorrent"
    private val MAGNET = Regex("magnet:\\?[^\\s<>\"]+", RegexOption.IGNORE_CASE)
    private val HASH = Regex("xt=urn:bt(?:ih:([0-9a-fA-F]{40}|[A-Za-z2-7]{32})|mh:1220([0-9a-fA-F]{64}))(?:&|$)", RegexOption.IGNORE_CASE)

    /** The whole of [input], or null when it is larger than any .torrent file. */
    fun readCapped(input: java.io.InputStream): ByteArray? {
        val out = java.io.ByteArrayOutputStream()
        val block = ByteArray(64 * 1024)
        while (true) {
            val n = input.read(block)
            if (n < 0) return out.toByteArray()
            out.write(block, 0, n)
            if (out.size() > MAX_FILE) return null
        }
    }

    /** The first magnet link written in [text] that names a torrent. */
    fun magnetIn(text: String): String? =
        MAGNET.findAll(text).map { it.value }.firstOrNull { it.length <= MAX_MAGNET && hashOf(it) != null }

    /** The torrent's fingerprint, in lower-case hex (version 1) or as written, naming it in the list and on disk. */
    fun hashOf(magnet: String): String? {
        val found = HASH.find(magnet) ?: return null
        val v1 = found.groupValues[1]
        return when {
            v1.length == 40 -> v1.lowercase()
            v1.length == 32 -> base32(v1)
            // A version 2 torrent is known by the first 20 bytes of its longer fingerprint.
            else -> found.groupValues[2].take(40).lowercase()
        }
    }

    fun nameOf(magnet: String): String {
        val named = magnet.substringAfter('?').split('&').firstOrNull { it.startsWith("dn=") }
            ?.removePrefix("dn=")
            ?.let { runCatching { URLDecoder.decode(it, "UTF-8") }.getOrNull() }
        return named?.takeIf { it.isNotBlank() }?.let { Categories.safeFileName(it, "Torrent") }
            ?: "Torrent ${hashOf(magnet)?.take(8).orEmpty()}".trim()
    }

    private fun base32(text: String): String {
        var bits = 0
        var held = 0
        val out = StringBuilder()
        for (c in text.uppercase()) {
            val value = if (c >= 'A') c - 'A' else c - '2' + 26
            held = (held shl 5) or value
            bits += 5
            while (bits >= 8) {
                bits -= 8
                out.append("%02x".format((held shr bits) and 0xff))
            }
            held = held and ((1 shl bits) - 1)
        }
        return out.toString()
    }
}
