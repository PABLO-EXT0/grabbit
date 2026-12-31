package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.Torrents
import com.grabbit.android.core.Categories
import com.grabbit.android.core.Links
import com.grabbit.android.core.PageProbe
import com.grabbit.android.core.Quality
import com.grabbit.android.engine.LinkLook
import com.grabbit.android.engine.SizedQuality
import com.grabbit.android.ui.common.InkButton
import com.grabbit.android.ui.common.Puddle
import com.grabbit.android.ui.river.siteName
import com.grabbit.android.ui.theme.Ink
import com.grabbit.android.ui.theme.Inks
import com.grabbit.android.ui.theme.inkFor
import kotlinx.coroutines.delay
import kotlin.math.sqrt

/** The drops' radii in dp: as large as the files are, by area. */
internal fun dropSizes(sizes: List<Long>, largest: Float = 26f, least: Float = 4f): List<Float> {
    val most = sizes.maxOrNull()?.takeIf { it > 0 } ?: return sizes.map { least }
    return sizes.map { (largest * sqrt(it / most.toFloat())).coerceAtLeast(least) }
}

/** "30 min", "1 h 5 min". */
internal fun lengthWords(seconds: Long): String = when {
    seconds < 60 -> "$seconds s"
    seconds < 3600 -> "${(seconds + 30) / 60} min"
    else -> "${seconds / 3600} h ${seconds / 60 % 60} min"
}

/** A size in a short word: "1.6 GB", "304 MB". */
internal fun sizeWords(bytes: Long): String =
    Categories.formatBytes(bytes).let { if (it.substringBefore('.').length > 1) it.replace(Regex("\\.\\d"), "") else it }

private fun hostOf(link: String) =
    link.substringAfter("://").takeWhile { it != '/' && it != '?' && it != '#' }.substringAfterLast('@').substringBefore(':').lowercase().removePrefix("www.")

/** A pool of the site's ink that holds what is about to be added. */
@Composable
fun AddLinksDialog(
    initialText: String = "",
    defaultQuality: Int?,
    onDismiss: () -> Unit,
    onDownload: (urls: List<String>, quality: Int) -> Unit,
    onFetchPlaylist: (String) -> Unit,
    look: suspend (String) -> LinkLook? = { null },
    onTorrent: ((String) -> Unit)? = null,
) {
    var text by rememberSaveable(initialText) { mutableStateOf(initialText) }
    var quality by rememberSaveable { mutableIntStateOf(defaultQuality ?: Quality.BEST) }
    val magnet = remember(text) { Torrents.magnetIn(text) }
    // A magnet link's trackers are not links to download.
    val links = remember(text) { if (magnet != null) emptyList() else Links.extract(text) }
    val one = links.singleOrNull()
    val host = links.firstOrNull()?.let(::hostOf).orEmpty()
    val ink = if (host.isEmpty()) Inks[0] else inkFor(host)

    // What the site itself says about a single link: its title, length and the real sizes.
    var found by remember { mutableStateOf<Pair<String, LinkLook?>?>(null) }
    LaunchedEffect(one) {
        if (one == null || found?.first == one) return@LaunchedEffect
        found = null
        delay(500) // still typing
        found = one to look(one)
    }
    val known = found?.takeIf { it.first == one }?.second
    val asking = one != null && found == null

    Puddle(ink, "Add links", onDismiss) {
        Text(
            known?.title ?: if (links.size > 1) "${links.size} links" else "Add links",
            style = MaterialTheme.typography.headlineSmall, color = ink.on,
            maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(end = 40.dp),
        )
        val facts = listOfNotNull(
            known?.seconds?.let(::lengthWords), known?.bytes?.let(Categories::formatBytes),
            host.takeIf { it.isNotEmpty() }?.let { "from ${siteName(it)}" },
        ).joinToString(", ")
        if (facts.isNotEmpty()) Text(
            facts.replaceFirstChar { it.uppercase() } + if (asking) ". Asking for the sizes…" else "",
            style = MaterialTheme.typography.titleSmall, color = ink.on, modifier = Modifier.padding(top = 4.dp),
        )
        Spacer(Modifier.height(14.dp))
        LinksField(text, { text = it }, ink)
        if (magnet != null && onTorrent != null) {
            Spacer(Modifier.height(18.dp))
            InkButton(ink, "Open torrent", { onTorrent(magnet) }, main = true)
            return@Puddle
        }
        if (text.isNotBlank() && links.isEmpty()) {
            Text("No link found in this text.", style = MaterialTheme.typography.titleSmall, color = ink.on, modifier = Modifier.padding(top = 6.dp))
        }
        Spacer(Modifier.height(18.dp))
        // What only the page itself can say: read out of sight, shown here.
        val picker = LocalPagePick.current
        val want = if (one == null || picker == null || found?.first != one || defaultQuality == Quality.AUDIO) null
        else PageProbe.wanted(one, known)
        val read = if (one != null && want != null) rememberPageRead(one, want == PageProbe.Want.QUIET, quality) else null
        val choosing = read?.found != null
        if (read != null) PageChoices(read, ink)
        // A plain file comes as it is: there is nothing to choose.
        if (!choosing && known?.bytes == null) {
            val sized = known?.qualities.orEmpty()
            if (sized.size > 1) Drops(sized, quality, ink) { quality = it }
            else Plain(quality, ink) { quality = it }
            Spacer(Modifier.height(18.dp))
        }
        val fromPage: (List<String>, Int) -> Unit = { _, _ -> picker?.let { read?.download(it, onDismiss) } }
        Actions(ink, links, quality, if (choosing) fromPage else onDownload, onFetchPlaylist)
        Spacer(Modifier.height(6.dp))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Actions(
    ink: Ink, links: List<String>, quality: Int, onDownload: (List<String>, Int) -> Unit, onFetchPlaylist: (String) -> Unit,
) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        InkButton(
            ink, if (links.size > 1) "Download ${links.size}" else "Download",
            { onDownload(links, quality) }, main = true, enabled = links.isNotEmpty(),
        )
        InkButton(ink, "List playlist", { onFetchPlaylist(links.single()) }, enabled = links.size == 1)
    }
}

@Composable
private fun LinksField(value: String, onChange: (String) -> Unit, ink: Ink) {
    BasicTextField(
        value = value,
        onValueChange = onChange,
        minLines = 1,
        maxLines = 5,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = ink.on),
        cursorBrush = SolidColor(ink.on),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Links, one per line" },
        decorationBox = { field ->
            Box(
                Modifier.heightIn(min = 48.dp).drawBehind {
                    val y = size.height - 1.dp.toPx()
                    drawLine(ink.on, Offset(0f, y), Offset(size.width, y), 2.dp.toPx(), StrokeCap.Round)
                }.padding(vertical = 10.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (value.isEmpty()) Text("One link per line", style = MaterialTheme.typography.bodyLarge, color = ink.on)
                field()
            }
        },
    )
}

/** Qualities as drops as large as the files would be. Only where the site has said how large that is. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Drops(sizes: List<SizedQuality>, quality: Int, ink: Ink, onSelect: (Int) -> Unit) {
    val radii = remember(sizes) { dropSizes(sizes.map { it.bytes }) }
    // The stored choice may be one this video does not have: it then gets the next smaller one.
    val chosen = sizes.firstOrNull { it.quality == quality }?.quality
        ?: sizes.firstOrNull { it.quality in 1..quality }?.quality ?: sizes.first().quality
    LaunchedEffect(chosen) { if (chosen != quality) onSelect(chosen) }
    FlowRow(
        Modifier.fillMaxWidth().selectableGroup(),
        horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        sizes.forEachIndexed { i, size ->
            val here = size.quality == chosen
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                modifier = Modifier
                    .clip(RoundedCornerShape(14.dp))
                    .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { onSelect(size.quality) }
                    .semantics(mergeDescendants = true) { role = Role.RadioButton; selected = here }
                    .then(if (here) Modifier.border(2.5.dp, ink.on, RoundedCornerShape(14.dp)) else Modifier)
                    .defaultMinSize(minWidth = 56.dp)
                    .padding(horizontal = 4.dp, vertical = 8.dp),
            ) {
                Box(Modifier.height(54.dp), contentAlignment = Alignment.BottomCenter) {
                    Box(Modifier.size((radii[i] * 2).dp).background(if (here) ink.on else ink.deep, CircleShape))
                }
                Text(Quality.label(size.quality), style = MaterialTheme.typography.titleSmall, color = ink.on, modifier = Modifier.padding(top = 6.dp))
                Text((if (size.rough) "~" else "") + sizeWords(size.bytes), style = MaterialTheme.typography.labelSmall, color = ink.on)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Plain(quality: Int, ink: Ink, onSelect: (Int) -> Unit) {
    FlowRow(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Quality.options.forEach { (value, label) ->
            val here = value == quality
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .defaultMinSize(minWidth = 48.dp, minHeight = 48.dp)
                    .clip(CircleShape)
                    .background(if (here) ink.on else Color.Transparent)
                    .clickable { onSelect(value) }
                    .semantics { role = Role.RadioButton; selected = here }
                    .padding(horizontal = 14.dp),
            ) {
                Text(
                    label, style = MaterialTheme.typography.titleSmall, textAlign = TextAlign.Center,
                    color = if (!here) ink.on else if (ink.on == Color.White) ink.deep else Color.White,
                )
            }
        }
    }
}

@Composable
fun QualitySelector(quality: Int, onSelect: (Int) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { expanded = true }) {
            Text("Quality: ${Quality.label(quality)}", style = MaterialTheme.typography.labelMedium)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            Quality.options.forEach { (value, label) ->
                DropdownMenuItem(
                    text = { Text(label) },
                    onClick = {
                        onSelect(value)
                        expanded = false
                    }
                )
            }
        }
    }
}
