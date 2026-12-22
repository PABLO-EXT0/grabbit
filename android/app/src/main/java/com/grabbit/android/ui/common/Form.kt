package com.grabbit.android.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.layout
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.GrabbitColors

val Square = RoundedCornerShape(4.dp)

/** The plain dark ground of a page. */
@Composable
fun BigPage(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalContentColor provides GrabbitColors.Text) {
        Box(modifier.fillMaxSize().background(GrabbitColors.Bg)) { content() }
    }
}

/** A square icon button; [main] makes it pink. */
@Composable
fun SquareButton(
    icon: ImageVector,
    description: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    main: Boolean = false,
    enabled: Boolean = true,
    size: Dp = 48.dp,
    fill: Color? = null
) {
    val background = fill ?: if (main) GrabbitColors.Accent else GrabbitColors.Hover
    val tint = when {
        !enabled -> GrabbitColors.Muted.copy(alpha = 0.45f)
        main -> GrabbitColors.AccentText
        else -> GrabbitColors.Text
    }
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .size(size)
            .clip(Square)
            .background(background)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
    ) {
        Icon(icon, contentDescription = description, tint = tint, modifier = Modifier.size(22.dp))
    }
}

@Composable
fun SquareSwitch(checked: Boolean, onCheckedChange: (Boolean) -> Unit, description: String, modifier: Modifier = Modifier) {
    Box(
        modifier
            .semantics { contentDescription = description }
            .toggleable(value = checked, role = Role.Switch, onValueChange = onCheckedChange)
            .padding(vertical = 8.dp)
            .size(width = 58.dp, height = 32.dp)
            .clip(Square)
            .background(if (checked) GrabbitColors.Accent else GrabbitColors.Border)
    ) {
        Box(
            Modifier
                .offset(x = if (checked) 30.dp else 4.dp, y = 4.dp)
                .size(24.dp)
                .clip(RoundedCornerShape(2.dp))
                .background(if (checked) GrabbitColors.AccentText else Paper)
        )
    }
}

/** A square tick box for lists; the row around it handles the tap. */
@Composable
fun SquareCheck(checked: Boolean, modifier: Modifier = Modifier, hole: Color? = null) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .size(26.dp)
            .clip(Square)
            .background(if (checked) GrabbitColors.Accent else GrabbitColors.Border)
            .padding(if (checked) 0.dp else 2.dp)
    ) {
        if (checked) {
            Icon(
                Icons.Default.Check,
                contentDescription = null,
                tint = GrabbitColors.AccentText,
                modifier = Modifier.size(20.dp)
            )
        } else {
            Box(Modifier.fillMaxSize().background(hole ?: GrabbitColors.Bg))
        }
    }
}

@Composable
fun Stepper(value: Int, range: IntRange, onChange: (Int) -> Unit, what: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        SquareButton(Icons.Default.Remove, "Fewer $what", { onChange(value - 1) }, enabled = value > range.first)
        Text(
            "$value",
            style = MaterialTheme.typography.titleLarge,
            textAlign = TextAlign.Center,
            modifier = Modifier.widthIn(min = 56.dp)
        )
        SquareButton(Icons.Default.Add, "More $what", { onChange(value + 1) }, enabled = value < range.last)
    }
}

/**
 * A setting: on wide screens the label sits right-aligned on the left half and the control on the
 * right half. On a phone they stack, except [inline] controls, which keep the label beside them.
 */
@Composable
fun FieldRow(
    label: String,
    hint: String? = null,
    inline: Boolean = false,
    control: @Composable ColumnScope.() -> Unit
) {
    val labels: @Composable (Modifier, TextAlign) -> Unit = { modifier, align ->
        Column(modifier) {
            Text(label, style = MaterialTheme.typography.bodyLarge, textAlign = align, modifier = Modifier.fillMaxWidth())
            if (hint != null) {
                Text(
                    hint,
                    style = MaterialTheme.typography.bodySmall,
                    color = GrabbitColors.Muted,
                    textAlign = align,
                    modifier = Modifier.fillMaxWidth()
                )
            }
        }
    }
    BoxWithConstraints(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
        when {
            maxWidth >= 600.dp -> Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(28.dp)
            ) {
                labels(Modifier.weight(1f), TextAlign.End)
                Column(Modifier.weight(1f), content = control)
            }
            inline -> Row(verticalAlignment = Alignment.CenterVertically) {
                labels(Modifier.weight(1f).padding(end = 16.dp), TextAlign.Start)
                Column(content = control)
            }
            else -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                labels(Modifier.fillMaxWidth(), TextAlign.Start)
                Column(Modifier.fillMaxWidth(), content = control)
            }
        }
    }
}

/** A thin, flat progress bar. */
@Composable
fun ThinBar(progress: Float, modifier: Modifier = Modifier, height: Dp = 6.dp) {
    Box(modifier.fillMaxWidth().height(height).background(Color.White.copy(alpha = 0.18f))) {
        Box(Modifier.fillMaxWidth(progress.coerceIn(0f, 1f)).fillMaxHeight().background(GrabbitColors.Accent))
    }
}

/** Lets a picture run edge to edge out of a list that has [side] margins. */
fun Modifier.bleed(side: Dp): Modifier = layout { measurable, constraints ->
    val extra = side.roundToPx() * 2
    val placeable = measurable.measure(constraints.copy(minWidth = constraints.maxWidth + extra, maxWidth = constraints.maxWidth + extra))
    layout(constraints.maxWidth, placeable.height) { placeable.place(-extra / 2, 0) }
}
