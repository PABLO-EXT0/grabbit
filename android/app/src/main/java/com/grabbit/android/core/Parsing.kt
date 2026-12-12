package com.grabbit.android.core

/** What one download asks for. Stored jobs use null for best, 0 for audio only, else a height limit. */
object Quality {
    /** "Best" picked by hand, as opposed to null, which means "use the default setting". */
    const val BEST = -1
    const val AUDIO = 0

    val options: List<Pair<Int, String>> = listOf(
        BEST to "Best", 2160 to "2160p", 1080 to "1080p", 720 to "720p", 480 to "480p", 360 to "360p",
        AUDIO to "Audio only"
    )

    fun resolve(chosen: Int?, default: Int?): Int? = when (chosen) {
        null -> default
        BEST -> null
        else -> chosen
    }

    fun label(choice: Int): String = options.firstOrNull { it.first == choice }?.second ?: "${choice}p"
}

object Links {
    private val URL = Regex("https?://[^\\s<>\"]+")
    private val BARE = Regex("[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)*\\.[A-Za-z]{2,}(/\\S*)?")

    /** Every link in pasted text, one line may hold several; "example.com/x" alone on a line counts too. */
    fun extract(text: String): List<String> = text.lines().flatMap { line ->
        val found = URL.findAll(line).map { it.value.trimEnd('.', ',', ')', ']', '\'', ';') }.toList()
        val bare = line.trim()
        when {
            found.isNotEmpty() -> found
            BARE.matches(bare) -> listOf("https://$bare")
            else -> emptyList()
        }
    }.distinct()
}

data class LineProgress(val totalBytes: Long?, val speed: Long?)

object Progress {
    private val TOTAL = Regex("\\bof\\s+~?\\s*([0-9.]+)\\s*([KMGT]?i?B)")
    private val SPEED = Regex("\\bat\\s+([0-9.]+)\\s*([KMGT]?i?B)/s")

    /** Size and speed from a yt-dlp "[download]" line. */
    fun parse(line: String): LineProgress {
        if (!line.startsWith("[download]")) return LineProgress(null, null)
        return LineProgress(bytes(TOTAL.find(line)), bytes(SPEED.find(line)))
    }

    private fun bytes(match: MatchResult?): Long? {
        val (number, unit) = match?.destructured ?: return null
        val value = number.toDoubleOrNull() ?: return null
        val power = "KMGT".indexOf(unit.first()) + 1
        return (value * Math.pow(if ('i' in unit) 1024.0 else 1000.0, power.toDouble())).toLong()
    }

    /** "m:ss left", or null when it cannot be told. */
    fun timeLeft(downloaded: Long, total: Long, speed: Long): String? {
        if (speed <= 0 || total <= 0 || downloaded >= total) return null
        val seconds = (total - downloaded) / speed
        return if (seconds >= 3600) "%d:%02d:%02d left".format(seconds / 3600, seconds / 60 % 60, seconds % 60)
        else "%d:%02d left".format(seconds / 60, seconds % 60)
    }
}

object BrowserSession {
    /** A job header that is never sent: it says "use the cookies of the in-app browser". */
    const val HEADER = "Grabbit-Browser-Session"

    /**
     * Domain rows for a host. yt-dlp (Python's cookie jar) matches `.www.a.test` to neither `www.a.test`
     * nor `a.test`, so the host itself is host-only and its parent (www., m., web., mbasic. dropped) is
     * a domain cookie, as the WebView's own `.facebook.com` cookies are.
     */
    internal fun cookieDomains(host: String): List<Pair<String, String>> {
        val parent = listOf("www.", "m.", "web.", "mbasic.").firstOrNull { host.startsWith(it) }
            ?.let { host.removePrefix(it) } ?: host
        return buildList {
            add(host to "FALSE")
            if (parent != host && isSafeParent(parent)) add(".$parent" to "TRUE")
        }
    }

    private val multiPartSuffixes = setOf(
        "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "co.jp", "co.in", "com.br", "co.nz", "co.za",
        "com.cn", "com.mx",
    )

    /** A parent domain is only widened to when it has 2+ labels and is not a public suffix like co.uk. */
    private fun isSafeParent(parent: String): Boolean {
        val labels = parent.split('.')
        if (labels.size < 2 || labels.any { it.isEmpty() }) return false
        if (parent in multiPartSuffixes) return false
        return !(labels.size == 2 && labels[1].length == 2 &&
            labels[0] in setOf("co", "com", "org", "net", "gov", "ac", "edu"))
    }

    /** A cookie file in the Netscape format yt-dlp reads, limited to the link's own host. */
    fun cookieFile(url: String, cookieHeader: String?): String? {
        if (!url.startsWith("http")) return null
        val host = url.substringAfter("://").takeWhile { it != '/' && it != '?' && it != '#' }
            .substringAfterLast('@').substringBefore(':').lowercase()
        val secure = if (url.startsWith("https")) "TRUE" else "FALSE"
        val domains = cookieDomains(host)
        val rows = cookieHeader.orEmpty().split(';').map { pair ->
            val name = pair.substringBefore('=', "").trim()
            val value = pair.substringAfter('=', "").trim()
            if (name.isEmpty() || (name + value).any { it < ' ' }) emptyList()
            else domains.map { (domain, subdomains) -> "$domain\t$subdomains\t/\t$secure\t0\t$name\t$value" }
        }.flatten()
        if (host.isEmpty() || rows.isEmpty()) return null
        return rows.joinToString("\n", prefix = "# Netscape HTTP Cookie File\n", postfix = "\n")
    }
}
