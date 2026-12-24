package com.grabbit.android.core

/** One browser tab as the interface shows it. */
data class TabInfo(
    val id: Long,
    val url: String = "",
    val title: String = "",
    val canGoBack: Boolean = false,
    val canGoForward: Boolean = false,
    val progress: Int = 0
)

/** The open tabs and which one is on screen. Immutable; there is always an active tab once one was opened. */
data class TabList(val tabs: List<TabInfo> = emptyList(), val activeId: Long = 0, private val lastId: Long = 0) {
    val active: TabInfo? get() = tabs.firstOrNull { it.id == activeId }
    val nextId: Long get() = lastId + 1

    fun has(id: Long): Boolean = tabs.any { it.id == id }

    /** Adds a tab with id [nextId] after the last one and, unless [select] is false, shows it. */
    fun open(url: String = "", select: Boolean = true): TabList {
        val id = nextId
        return TabList(tabs + TabInfo(id, url), if (select || activeId == 0L) id else activeId, id)
    }

    fun select(id: Long): TabList = if (has(id)) copy(activeId = id) else this

    /** Closing the tab on screen shows the one that slid into its place, or the one before it. */
    fun close(id: Long): TabList {
        val index = tabs.indexOfFirst { it.id == id }
        if (index < 0) return this
        val left = tabs.filterNot { it.id == id }
        val next = if (id != activeId) activeId else left.getOrNull(index)?.id ?: left.lastOrNull()?.id ?: 0L
        return copy(tabs = left, activeId = next)
    }

    fun update(id: Long, change: (TabInfo) -> TabInfo): TabList =
        if (!has(id)) this else copy(tabs = tabs.map { if (it.id == id) change(it).copy(id = id) else it })
}
