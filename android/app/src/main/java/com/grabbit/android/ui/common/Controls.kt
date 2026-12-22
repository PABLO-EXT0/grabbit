package com.grabbit.android.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.GrabbitColors

/** "Paper": the white of menus, the chosen option and the link field. */
val Paper = Color.White
val OnPaper = Color(0xFF0B090E)
val OnPaperMuted = Color(0xFF4A4452)

/** A square, flat button. [main] is the one pink action of a view. */
@Composable
fun FlatButton(
    text: String?,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    main: Boolean = false,
    enabled: Boolean = true,
    description: String? = null,
    tint: Color? = null,
    padding: Dp = 16.dp,
) {
    val fill = if (main) GrabbitColors.Accent else Color(0x24FFFFFF)
    val ink = tint ?: if (main) GrabbitColors.AccentText else GrabbitColors.Text
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
        modifier = modifier
            .defaultMinSize(minWidth = 48.dp, minHeight = 48.dp)
            .clip(MaterialTheme.shapes.small)
            .background(if (enabled) fill else fill.copy(alpha = fill.alpha * 0.4f))
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .then(if (description != null) Modifier.semantics { contentDescription = description } else Modifier)
            .padding(horizontal = if (text == null) 0.dp else padding, vertical = if (text == null) 0.dp else 6.dp),
    ) {
        val color = if (enabled) ink else ink.copy(alpha = 0.45f)
        if (icon != null) Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(20.dp))
        if (icon != null && text != null) Spacer(Modifier.width(8.dp))
        if (text != null) {
            Text(
                text,
                style = MaterialTheme.typography.labelLarge,
                color = color,
                textAlign = TextAlign.Center,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/** One option of a group: paper when chosen. */
@Composable
fun Choice(
    text: String,
    chosen: Boolean,
    modifier: Modifier = Modifier,
    padding: Dp = 12.dp,
    onClick: () -> Unit,
) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .defaultMinSize(minWidth = 44.dp, minHeight = 44.dp)
            .clip(MaterialTheme.shapes.extraSmall)
            .background(if (chosen) Paper else Color(0x14FFFFFF)) // shows on a page and on a sheet
            .clickable(onClick = onClick)
            .semantics {
                selected = chosen
                role = Role.RadioButton
            }
            .padding(horizontal = padding, vertical = 4.dp),
    ) {
        Text(
            text,
            style = MaterialTheme.typography.labelLarge,
            color = if (chosen) OnPaper else GrabbitColors.Text,
            textAlign = TextAlign.Center,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

/** The one segmented control: a choice of one, [columns] to a line. */
@Composable
fun <T> Segmented(
    options: List<Pair<T, String>>,
    selected: T,
    onSelect: (T) -> Unit,
    modifier: Modifier = Modifier,
    columns: Int = options.size,
) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        options.chunked(columns.coerceAtLeast(1)).forEach { row ->
            Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                row.forEach { (value, label) ->
                    // On one line, a longer word gets a wider share; a grid keeps even columns.
                    val share = if (columns == options.size) label.length + 4f else 1f
                    Choice(label, value == selected, Modifier.weight(share).fillMaxHeight(), padding = 2.dp) {
                        onSelect(value)
                    }
                }
                repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

/** A menu on paper. */
@Composable
fun PaperMenu(expanded: Boolean, onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    DropdownMenu(expanded = expanded, onDismissRequest = onDismiss, containerColor = Paper, content = content)
}

@Composable
fun PaperItem(label: String, enabled: Boolean = true, trailing: @Composable (() -> Unit)? = null, onClick: () -> Unit) {
    DropdownMenuItem(
        text = {
            Text(
                label,
                style = MaterialTheme.typography.bodyLarge,
                color = if (enabled) OnPaper else OnPaper.copy(alpha = 0.4f),
            )
        },
        enabled = enabled,
        trailingIcon = trailing,
        onClick = onClick,
    )
}

/** A page's display title with its one-line summary. */
@Composable
fun PageTitle(title: String, summary: String? = null, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth()) {
        Text(title, style = MaterialTheme.typography.displaySmall, color = GrabbitColors.Text)
        if (summary != null) {
            Text(summary, style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Muted)
        }
    }
}

/** A link found on the clipboard. */
@Composable
fun ClipboardBanner(
    url: String,
    onDownload: () -> Unit,
    onPlaylist: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.small)
            .background(GrabbitColors.Surface)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Icons.Default.ContentPaste, contentDescription = null, tint = GrabbitColors.Text, modifier = Modifier.size(18.dp))
            Column(Modifier.weight(1f)) {
                Text("You copied a link", style = MaterialTheme.typography.titleSmall, color = GrabbitColors.Text)
                Text(
                    url,
                    style = MaterialTheme.typography.bodySmall,
                    color = GrabbitColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FlatButton("Download", onDownload)
            FlatButton("Playlist", onPlaylist)
            FlatButton("Dismiss", onDismiss)
        }
    }
}
