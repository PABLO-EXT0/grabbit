package com.grabbit.android.core

/** What an add-on asks for, in words, for the question before it is installed. */
object AddOnPermissions {
    private val WORDS = mapOf(
        "activeTab" to "Access the tab you are on",
        "bookmarks" to "Read and change bookmarks",
        "browsingData" to "Clear browsing data",
        "clipboardRead" to "Read what you copied",
        "clipboardWrite" to "Put text on the clipboard",
        "cookies" to "Read and change cookies",
        "downloads" to "Download files",
        "history" to "Read your history",
        "management" to "Manage other add-ons",
        "nativeMessaging" to "Exchange messages with other apps",
        "notifications" to "Show notifications",
        "privacy" to "Change privacy settings",
        "proxy" to "Control proxy settings",
        "tabs" to "See your tabs and their addresses",
        "webNavigation" to "See where you navigate",
        "webRequest" to "See the requests pages make",
        "webRequestBlocking" to "Block or change requests"
    )
    private val EVERYWHERE = setOf("<all_urls>", "*://*/*", "http://*/*", "https://*/*")

    /** Lines to show, site access first. A permission nobody has words for is shown by its name. */
    fun describe(permissions: List<String>, origins: List<String>): List<String> {
        val sites = when {
            origins.any { it in EVERYWHERE } -> listOf("Read and change your data on all websites")
            origins.isNotEmpty() -> {
                val hosts = origins.map { it.substringAfter("://").substringBefore('/') }.distinct()
                listOf("Read and change your data on " + hosts.take(4).joinToString(", ") +
                    if (hosts.size > 4) " and ${hosts.size - 4} more" else "")
            }
            else -> emptyList()
        }
        // Permissions that mean nothing to a person are left out, as Firefox does.
        val quiet = setOf("storage", "unlimitedStorage", "alarms", "contextMenus", "menus", "dns", "scripting", "idle", "theme")
        return sites + permissions.filterNot { it in quiet || "://" in it || it == "<all_urls>" }.map { WORDS[it] ?: it }.distinct()
    }
}
