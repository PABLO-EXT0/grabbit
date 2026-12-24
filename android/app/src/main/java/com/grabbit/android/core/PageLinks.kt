package com.grabbit.android.core

import java.net.URI
import java.net.URLDecoder

/** A file the page linked to, which the browser does not show itself. */
data class PageFile(val url: String, val name: String)

/** What the user held a finger on in a page. */
data class HeldElement(val link: String?, val media: String?, val mediaName: String = "media")

/** One line of the long-press menu. */
data class HeldAction(val kind: Kind, val label: String, val url: String) {
    enum class Kind { DOWNLOAD_LINK, DOWNLOAD_MEDIA, OPEN, COPY }
}

/** Rules for downloads that start in a page. */
object PageLinks {
    /** An add-on to install rather than a file to keep. */
    fun isAddOn(url: String, contentType: String): Boolean =
        contentType.startsWith("application/x-xpinstall", true) ||
            url.substringBefore('#').substringBefore('?').endsWith(".xpi", true)

    /** The name in a Content-Disposition header, else the address's last part, else "". */
    fun fileName(url: String, disposition: String?): String {
        val header = disposition.orEmpty()
        val encoded = Regex("filename\\*=\\s*(?:UTF-8'[^']*')?([^;]+)", RegexOption.IGNORE_CASE).find(header)
            ?.groupValues?.get(1)?.trim()
        val plain = Regex("filename=\\s*(\"[^\"]*\"|[^;]+)", RegexOption.IGNORE_CASE).find(header)
            ?.groupValues?.get(1)?.trim()?.trim('"')
        val name = encoded?.let(::decode) ?: plain?.takeIf { it.isNotEmpty() }
            ?: decode(url.substringBefore('#').substringBefore('?').substringAfter("://").substringAfter('/', "")
                .trimEnd('/').substringAfterLast('/'))
        return if (name.isBlank()) "" else Categories.safeFileName(name)
    }

    private fun decode(text: String): String =
        runCatching { URLDecoder.decode(text.replace("+", "%2B"), "UTF-8") }.getOrDefault(text)

    /**
     * The Referer a browser sends: the whole page address to its own origin, only the origin elsewhere,
     * and nothing from a secure page to a plain address.
     */
    fun referer(pageUrl: String?, target: String): String? {
        if (pageUrl == null || !NavigationPolicy.isWebUrl(pageUrl)) return null
        val page = runCatching { URI(pageUrl) }.getOrNull()
        val to = runCatching { URI(target) }.getOrNull()
        val scheme = pageUrl.substringBefore(':').lowercase()
        val authority = pageUrl.substringAfter("://").takeWhile { it != '/' && it != '?' && it != '#' }.substringAfterLast('@')
        if (authority.isEmpty()) return null
        if (scheme == "https" && target.startsWith("http:", true)) return null
        val sameOrigin = page?.scheme.equals(to?.scheme, true) && page?.rawAuthority.equals(to?.rawAuthority, true) &&
            page?.rawAuthority != null
        return if (sameOrigin) pageUrl.substringBefore('#') else "$scheme://$authority/"
    }

    /** The menu for [element]; empty when nothing in it has a web address. */
    fun actions(element: HeldElement): List<HeldAction> {
        val link = element.link?.takeIf(NavigationPolicy::isWebUrl)
        val media = element.media?.takeIf(NavigationPolicy::isWebUrl)
        val target = link ?: media ?: return emptyList()
        return buildList {
            if (link != null) add(HeldAction(HeldAction.Kind.DOWNLOAD_LINK, "Download link", link))
            if (media != null && media != link) {
                add(HeldAction(HeldAction.Kind.DOWNLOAD_MEDIA, "Download ${element.mediaName}", media))
            }
            add(HeldAction(HeldAction.Kind.OPEN, "Open in new tab", target))
            add(HeldAction(HeldAction.Kind.COPY, "Copy link", target))
        }
    }
}
