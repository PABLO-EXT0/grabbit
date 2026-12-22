package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.StarBorder
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.core.Page
import com.grabbit.android.ui.SniffedMedia
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.stage.FilmLeader
import com.grabbit.android.ui.common.OnPaper
import com.grabbit.android.ui.common.Paper
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.common.Square
import com.grabbit.android.ui.common.SquareButton
import com.grabbit.android.ui.common.ThinBar

/** The Browser tab's own controls; the WebView and everything it does stay in BrowserSnifferScreen. */

internal typealias MenuItems = List<Pair<String, () -> Unit>>

internal class BrowserMenu(
    val expanded: Boolean,
    val onExpand: (Boolean) -> Unit,
    val page: MenuItems,
    val places: MenuItems,
    val tools: MenuItems,
    val settings: MenuItems
)

@Composable
internal fun BrowserBar(
    address: String,
    onAddressChange: (String) -> Unit,
    onGo: () -> Unit,
    progress: Int,
    canGoBack: Boolean,
    canGoForward: Boolean,
    onBack: () -> Unit,
    onForward: () -> Unit,
    onReload: () -> Unit,
    bookmarked: Boolean,
    onBookmark: () -> Unit,
    menu: BrowserMenu
) {
    Column(Modifier.fillMaxWidth().background(GrabbitColors.Bg)) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 8.dp)
        ) {
            SquareButton(Icons.AutoMirrored.Filled.ArrowBack, "Back", onBack, enabled = canGoBack, size = 40.dp, fill = Color.Transparent)
            // Forward only takes room when there is somewhere to go; the menu always lists it.
            if (canGoForward) {
                SquareButton(Icons.AutoMirrored.Filled.ArrowForward, "Forward", onForward, size = 40.dp, fill = Color.Transparent)
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.weight(1f).height(42.dp).clip(Square).background(GrabbitColors.Hover)
            ) {
                Box(Modifier.weight(1f).padding(start = 12.dp), contentAlignment = Alignment.CenterStart) {
                    if (address.isEmpty()) {
                        Text("Search or enter address", style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Muted, maxLines = 1)
                    }
                    BasicTextField(
                        value = address,
                        onValueChange = onAddressChange,
                        singleLine = true,
                        textStyle = MaterialTheme.typography.bodyMedium.copy(color = GrabbitColors.Text),
                        cursorBrush = SolidColor(GrabbitColors.Accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                        keyboardActions = KeyboardActions(onGo = { onGo() }),
                        modifier = Modifier.fillMaxWidth()
                    )
                }
                SquareButton(Icons.Default.Refresh, "Reload", onReload, size = 40.dp, fill = Color.Transparent)
            }
            SquareButton(
                if (bookmarked) Icons.Default.Star else Icons.Default.StarBorder,
                if (bookmarked) "Remove bookmark" else "Bookmark this page",
                onBookmark,
                size = 40.dp,
                fill = Color.Transparent
            )
            Box {
                SquareButton(Icons.Default.MoreVert, "Browser menu", { menu.onExpand(true) }, size = 40.dp, fill = Color.Transparent)
                BrowserDropdown(menu, canGoForward, onForward)
            }
        }
        if (progress in 1..99) ThinBar(progress / 100f, height = 2.dp)
    }
}

/** Paper-white menu in groups; the page switches sit one level down. */
@Composable
private fun BrowserDropdown(menu: BrowserMenu, canGoForward: Boolean, onForward: () -> Unit) {
    var settings by remember(menu.expanded) { mutableStateOf(false) }
    val close = { menu.onExpand(false) }

    @Composable
    fun item(label: String, enabled: Boolean = true, onClick: () -> Unit) {
        DropdownMenuItem(
            text = {
                Text(
                    label,
                    style = MaterialTheme.typography.bodyLarge.copy(fontSize = 16.sp, lineHeight = 22.sp),
                    color = if (enabled) OnPaper else OnPaper.copy(alpha = 0.4f)
                )
            },
            modifier = Modifier.heightIn(min = 48.dp),
            enabled = enabled,
            onClick = onClick
        )
    }

    @Composable
    fun group(items: MenuItems) = items.forEach { (label, action) ->
        item(label) {
            close()
            action()
        }
    }

    @Composable
    fun line() = HorizontalDivider(color = Color(0xFFD9D4DF))

    DropdownMenu(expanded = menu.expanded, onDismissRequest = close, containerColor = Paper, shape = Square) {
        if (settings) {
            item("Back to menu") { settings = false }
            line()
            group(menu.settings)
        } else {
            group(menu.page)
            line()
            item("Forward", enabled = canGoForward) {
                close()
                onForward()
            }
            group(menu.places)
            line()
            group(menu.tools)
            item("Page settings") { settings = true }
        }
    }
}

/** The full-width pink button under the page. */
@Composable
internal fun VideosButton(count: Int, onClick: () -> Unit) {
    FlatButton(
        "${plural(count, "video")} on this page",
        onClick = onClick,
        main = true,
        modifier = Modifier.fillMaxWidth().padding(8.dp).heightIn(min = 54.dp)
    )
}

internal class FoundVideo(
    val media: SniffedMedia,
    val title: String,
    val format: String,
    val quality: String?,
    val host: String
) {
    val facts: String get() = listOfNotNull(format, quality, host.ifBlank { null }).joinToString(", ")
}

/** What the sheet lists: each video with its picture and a square Download button. */
@Composable
internal fun VideoSheet(
    videos: List<FoundVideo>,
    site: String,
    onDownload: (SniffedMedia) -> Unit,
    onDownloadPage: () -> Unit,
    onPlaylist: () -> Unit,
    onClear: () -> Unit,
    onClose: () -> Unit
) {
    var quality by remember { mutableStateOf<String?>(null) }
    val choices = qualityChoices(videos.map { it.quality })
    val chosen = quality?.takeIf { it in choices }
    val shown = videos.filter { chosen == null || it.quality == chosen }

    LazyColumn(
        modifier = Modifier.fillMaxWidth(),
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 16.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        item(key = "head") {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("On this page", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
                if (videos.isNotEmpty()) FlatButton("Clear", onClick = onClear)
                SquareButton(Icons.Default.Close, "Close", onClose)
            }
        }
        if (choices.isNotEmpty()) {
            item(key = "quality") {
                Segmented(
                    listOf<Pair<String?, String>>(null to "All") + choices.map { it to it },
                    chosen,
                    { quality = it },
                    columns = 4
                )
            }
        }
        if (videos.isEmpty()) {
            item(key = "empty") {
                Text(
                    "Play a video on the page and it shows up here.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = GrabbitColors.Muted,
                    modifier = Modifier.padding(vertical = 12.dp)
                )
            }
        }
        items(shown, key = { it.media.url }) { video ->
            if (video === shown.first()) LeadVideo(video, site) { onDownload(video.media) }
            else VideoLine(video, site) { onDownload(video.media) }
        }
        item(key = "page") {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                FlatButton("Choose from this playlist", onClick = onPlaylist, modifier = Modifier.fillMaxWidth())
                FlatButton("Download this page", onClick = onDownloadPage, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

@Composable
private fun LeadVideo(video: FoundVideo, site: String, onDownload: () -> Unit) {
    Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f)) {
        FilmLeader(site, video.format, Modifier.fillMaxSize())
        Box(
            Modifier.fillMaxSize().background(
                Brush.verticalGradient(0.4f to Color.Transparent, 1f to GrabbitColors.Bg.copy(alpha = 0.95f))
            )
        )
        Row(
            verticalAlignment = Alignment.Bottom,
            modifier = Modifier.align(Alignment.BottomStart).fillMaxWidth().padding(12.dp)
        ) {
            Column(Modifier.weight(1f).padding(end = 12.dp)) {
                Text(video.title, style = MaterialTheme.typography.titleLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(video.facts, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            SquareButton(Icons.Default.Download, "Download ${video.title}", onDownload, main = true)
        }
    }
}

@Composable
private fun VideoLine(video: FoundVideo, site: String, onDownload: () -> Unit) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth().background(GrabbitColors.Surface)
    ) {
        FilmLeader(site, video.format, Modifier.width(96.dp).aspectRatio(16f / 9f))
        Column(Modifier.weight(1f).padding(horizontal = 10.dp, vertical = 4.dp)) {
            Text(video.title, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(video.facts, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        SquareButton(
            Icons.Default.Download,
            "Download ${video.title}",
            onDownload,
            main = true,
            modifier = Modifier.padding(end = 6.dp)
        )
    }
}

/** Bookmarks or history. */
@Composable
internal fun PageList(
    title: String,
    pages: List<Page>,
    emptyText: String,
    onOpen: (Page) -> Unit,
    onRemove: ((Page) -> Unit)?
) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        Text(
            title,
            style = MaterialTheme.typography.headlineSmall,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp)
        )
        if (pages.isEmpty()) {
            Text(
                emptyText,
                style = MaterialTheme.typography.bodyLarge,
                color = GrabbitColors.Muted,
                modifier = Modifier.padding(bottom = 24.dp)
            )
        }
        LazyColumn(contentPadding = PaddingValues(bottom = 24.dp)) {
            items(pages, key = { it.url }) { page ->
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.fillMaxWidth().clickable { onOpen(page) }.padding(vertical = 8.dp)
                ) {
                    Column(Modifier.weight(1f).padding(end = 8.dp)) {
                        Text(page.title.ifBlank { page.url }, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(page.url, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    if (onRemove != null) {
                        SquareButton(Icons.Default.Delete, "Remove", { onRemove(page) }, fill = Color.Transparent)
                    }
                }
            }
        }
    }
}
