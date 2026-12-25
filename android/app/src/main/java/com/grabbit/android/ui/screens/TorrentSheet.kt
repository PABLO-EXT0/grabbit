package com.grabbit.android.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.service.TorrentNotice
import com.grabbit.android.ui.TorrentDraft
import com.grabbit.android.ui.common.InkButton
import com.grabbit.android.ui.common.Puddle
import com.grabbit.android.ui.theme.Inks
import kotlinx.coroutines.delay

/** What a torrent holds, to pick from, before it joins the list. */
@Composable
fun TorrentSheet(draft: TorrentDraft, onDismiss: () -> Unit, onDownload: (chosen: Set<Int>?) -> Unit) {
    val ink = Inks[0]
    val files = draft.contents?.files.orEmpty()
    var left by remember(draft.contents) { mutableStateOf(emptySet<Int>()) }
    val picked = files.filter { it.index !in left }
    Puddle(ink, "Add torrent", onDismiss) {
        Text(
            draft.name, style = MaterialTheme.typography.headlineSmall, color = ink.on,
            maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(end = 40.dp),
        )
        if (files.isNotEmpty()) Text(
            "${picked.size} of ${files.size} files, ${Categories.formatBytes(picked.sumOf { it.size })}",
            style = MaterialTheme.typography.titleSmall, color = ink.on, modifier = Modifier.padding(top = 4.dp),
        )
        draft.message?.let {
            Text(
                it, style = MaterialTheme.typography.titleSmall, color = ink.on,
                modifier = Modifier.padding(top = 10.dp).semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
        if (files.size > 1) LazyColumn(Modifier.fillMaxWidth().padding(top = 10.dp).heightIn(max = 260.dp)) {
            items(files, key = { it.index }) { file ->
                val on = file.index !in left
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .toggleable(on, role = Role.Checkbox) { left = if (it) left - file.index else left + file.index }
                        .padding(vertical = 10.dp),
                ) {
                    Text(if (on) "●" else "○", style = MaterialTheme.typography.titleLarge, color = ink.on)
                    Spacer(Modifier.width(12.dp))
                    // The torrent's own folder is in every path and says nothing.
                    Text(
                        file.path.substringAfter('/'), style = MaterialTheme.typography.bodyMedium, color = ink.on,
                        maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(Categories.formatBytes(file.size), style = MaterialTheme.typography.labelMedium, color = ink.on)
                }
            }
        }
        Text(
            "Downloads only through Underpass, and stops sharing when done.",
            style = MaterialTheme.typography.labelMedium, color = ink.on, modifier = Modifier.padding(top = 14.dp),
        )
        Spacer(Modifier.height(14.dp))
        InkButton(
            ink, if (draft.contents == null) "Add" else "Download",
            { onDownload(if (left.isEmpty()) null else picked.map { it.index }.toSet()) },
            main = true, enabled = draft.contents == null || picked.isNotEmpty(),
        )
        Spacer(Modifier.height(6.dp))
    }
}

/** "Torrent mode on ✓" and "off", over the top of the screen for a moment. */
@Composable
fun TorrentBanner(notice: TorrentNotice?) {
    var shown by remember { mutableStateOf(false) }
    var text by remember { mutableStateOf("") }
    LaunchedEffect(notice) {
        // Old news is not told again when the screen is rebuilt.
        if (notice == null || System.nanoTime() - notice.at > 3_000_000_000L) return@LaunchedEffect
        text = notice.text
        shown = true
        delay(3000)
        shown = false
    }
    Box(Modifier.fillMaxSize().statusBarsPadding().padding(12.dp), contentAlignment = Alignment.TopCenter) {
        AnimatedVisibility(shown, enter = fadeIn(), exit = fadeOut()) {
            Text(
                text, style = MaterialTheme.typography.titleSmall, color = Inks[0].on,
                modifier = Modifier
                    .clip(CircleShape)
                    .background(Inks[0].deep)
                    .padding(horizontal = 18.dp, vertical = 10.dp)
                    .semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
    }
}
