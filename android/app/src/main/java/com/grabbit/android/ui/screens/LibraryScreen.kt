package com.grabbit.android.ui.screens

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MoreHoriz
import androidx.compose.material3.Icon
import androidx.compose.foundation.clickable
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Categories
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.common.Segmented
import com.grabbit.android.ui.common.WholeWords
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.PaperItem
import com.grabbit.android.ui.common.PaperMenu
import com.grabbit.android.ui.stage.MosaicImage
import com.grabbit.android.ui.stage.Tiles
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.stage.rememberPicture
import com.grabbit.android.ui.theme.GrabbitColors

internal enum class LibraryType(val label: String) {
    ALL("All"), VIDEO("Video"), AUDIO("Audio"), OTHER("Other");

    fun matches(category: String) = when (this) {
        ALL -> true
        VIDEO -> category == "Video"
        AUDIO -> category == "Audio"
        OTHER -> category != "Video" && category != "Audio"
    }
}

internal enum class LibraryOrder(val label: String) { NEWEST("Newest first"), NAME("By name"), LARGEST("Largest first") }

/** Finished files for the wall, filtered and ordered. */
internal fun libraryJobs(
    jobs: List<DownloadJob>,
    type: LibraryType,
    site: String?,
    query: String,
    order: LibraryOrder,
): List<DownloadJob> {
    val needle = query.trim()
    val found = jobs.filter {
        it.status == JobStatus.DONE && type.matches(JobList.categoryOf(it)) &&
            (site == null || JobList.siteOf(it) == site) &&
            (needle.isEmpty() || it.title.contains(needle, true) || it.url.contains(needle, true) ||
                it.pageUrl?.contains(needle, true) == true)
    }
    return when (order) {
        LibraryOrder.NEWEST -> found.sortedByDescending { it.createdAt }
        LibraryOrder.NAME -> found.sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it.title })
        LibraryOrder.LARGEST -> found.sortedByDescending { it.totalBytes }
    }
}

/** A wall of pictures: the newest large, two columns below. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LibraryScreen(
    jobs: List<DownloadJob>,
    actions: JobActions,
    prompts: JobPrompts,
    onSelectJob: (DownloadJob) -> Unit,
) {
    var type by rememberSaveable { mutableStateOf(LibraryType.ALL) }
    var order by rememberSaveable { mutableStateOf(LibraryOrder.NEWEST) }
    var site by rememberSaveable { mutableStateOf<String?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    val done = remember(jobs) { jobs.filter { it.status == JobStatus.DONE } }
    val finished = remember(jobs) { jobs.filter { it.status == JobStatus.DONE || it.status == JobStatus.CANCELLED } }
    val shown = remember(jobs, type, site, query, order) { libraryJobs(jobs, type, site, query, order) }
    val bytes = done.sumOf { it.totalBytes.coerceAtLeast(0) }

    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
        contentPadding = PaddingValues(bottom = 16.dp),
        modifier = Modifier.fillMaxSize().background(GrabbitColors.Bg),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(
                Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                PageTitle(
                    "Library",
                    "${done.size} ${if (done.size == 1) "file" else "files"}" +
                        if (bytes > 0) ", ${Categories.formatBytes(bytes)}" else "",
                )
                Segmented(LibraryType.entries.map { it to it.label }, type, { type = it })
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text("Search") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Picker(site ?: "All sites") { close ->
                        PaperItem("All sites") { site = null; close() }
                        done.map(JobList::siteOf).filter { it.isNotEmpty() }.distinct().sorted().forEach { name ->
                            PaperItem(name) { site = name; close() }
                        }
                    }
                    Picker(order.label) { close ->
                        LibraryOrder.entries.forEach { o -> PaperItem(o.label) { order = o; close() } }
                    }
                    FlatButton("Clear list", { prompts.remove(finished, clearing = true) }, enabled = finished.isNotEmpty())
                }
            }
        }
        if (shown.isEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Text(
                    if (done.isEmpty()) "Nothing here yet. Finished downloads show up as pictures." else "Nothing here matches.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = GrabbitColors.Muted,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 24.dp),
                )
            }
        }
        itemsIndexed(
            shown,
            key = { _, job -> job.id },
            span = { index, _ -> GridItemSpan(if (index == 0) maxLineSpan else 1) },
        ) { index, job ->
            Frame(job, lead = index == 0, actions, prompts, onSelectJob)
        }
    }
}

@Composable
private fun Picker(label: String, items: @Composable (close: () -> Unit) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        FlatButton("$label  ▾", { open = true })
        PaperMenu(open, { open = false }) { items { open = false } }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Frame(
    job: DownloadJob,
    lead: Boolean,
    actions: JobActions,
    prompts: JobPrompts,
    onSelectJob: (DownloadJob) -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    Box(
        Modifier
            .fillMaxWidth()
            // Room for the button, two lines of title and the facts, also with large text.
            .height(if (lead) 240.dp else 132.dp * LocalDensity.current.fontScale.coerceAtLeast(1f))
            .combinedClickable(
                onClick = { actions.open(job) },
                onClickLabel = "Open",
                onLongClick = { menu = true },
                onLongClickLabel = "More",
            )
    ) {
        val picture = rememberPicture(job, small = !lead, leaderSize = if (lead) IntSize(720, 420) else IntSize(360, 220))
        MosaicImage(picture, Tiles.WHOLE, Modifier.fillMaxSize(), maxWidth = if (lead) 1080 else 480)
        Column(
            Modifier
                .align(Alignment.BottomStart)
                .fillMaxWidth()
                .background(Brush.verticalGradient(0f to Color(0x000B090E), 0.45f to Color(0xB30B090E), 1f to Color(0xF20B090E)))
                .padding(start = 12.dp, end = 12.dp, top = if (lead) 28.dp else 14.dp, bottom = 8.dp),
        ) {
            if (lead) {
                WholeWords(job.title, MaterialTheme.typography.headlineSmall, GrabbitColors.Text, maxLines = 2, smallest = 17f)
            } else {
                Text(
                    job.title,
                    style = MaterialTheme.typography.titleSmall,
                    color = GrabbitColors.Text,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Text(
                listOfNotNull(Words.quality(job), job.totalBytes.takeIf { it > 0 }?.let(Categories::formatBytes))
                    .joinToString(", "),
                style = MaterialTheme.typography.bodySmall,
                color = GrabbitColors.Text,
                maxLines = 1,
            )
        }
        Box(Modifier.align(Alignment.TopEnd)) {
            JobMenu(
                job, actions, prompts,
                onSelect = { onSelectJob(job) },
                onDetails = { prompts.details = job },
                open = menu,
                onOpenChange = { menu = it },
            ) { open ->
                // A small dark square in the corner; the touch target around it stays 48 dp.
                Box(
                    Modifier.size(48.dp).clickable(role = Role.Button, onClick = open)
                        .semantics { contentDescription = "More for ${job.title}" },
                    contentAlignment = Alignment.Center,
                ) {
                    Box(
                        Modifier.size(32.dp).clip(MaterialTheme.shapes.small).background(Color(0x990B090E)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(Icons.Default.MoreHoriz, null, tint = GrabbitColors.Text, modifier = Modifier.size(20.dp))
                    }
                }
            }
        }
    }
}
