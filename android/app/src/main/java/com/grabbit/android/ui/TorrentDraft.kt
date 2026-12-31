package com.grabbit.android.ui

import com.grabbit.android.engine.TorrentContents

/** A torrent being looked at before it joins the list. [data] is its .torrent file, when it came as one. */
data class TorrentDraft(
    val magnet: String,
    val data: ByteArray?,
    val name: String,
    val contents: TorrentContents? = null,
    val message: String? = null
)
