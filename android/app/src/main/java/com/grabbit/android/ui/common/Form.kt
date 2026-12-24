package com.grabbit.android.ui.common

import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.GrabbitColors

/** The corners of menus, sheets and small panels. (It was square once.) */
val Square = RoundedCornerShape(20.dp)

/** The ground of a page: paper by day, deep ink by night. */
@Composable
fun BigPage(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalContentColor provides GrabbitColors.Text) {
        Box(modifier.fillMaxSize().background(GrabbitColors.Bg)) { content() }
    }
}

/** A round icon button; [main] fills it with ink. */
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
    val background = fill ?: if (main) GrabbitColors.Accent else Color.Transparent
    val tint = when {
        !enabled -> GrabbitColors.Muted.copy(alpha = 0.45f)
        main -> GrabbitColors.AccentText
        else -> GrabbitColors.Text
    }
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .size(size)
            .clip(CircleShape)
            .background(background)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
    ) {
        Icon(icon, contentDescription = description, tint = tint, modifier = Modifier.size(22.dp))
    }
}

/** A switch: an outline with a bead when off, filled when on. */
@Composable
fun SquareSwitch(checked: Boolean, onCheckedChange: (Boolean) -> Unit, description: String, modifier: Modifier = Modifier) {
    val bead by animateDpAsState(if (checked) 33.dp else 7.dp, spring(dampingRatio = 0.6f, stiffness = 500f), label = "bead")
    Box(
        modifier
            .semantics { contentDescription = description }
            .toggleable(value = checked, role = Role.Switch, onValueChange = onCheckedChange)
            .padding(vertical = 8.dp)
            .size(width = 60.dp, height = 32.dp)
            .clip(CircleShape)
            .background(if (checked) GrabbitColors.Accent else Color.Transparent)
            .border(2.5.dp, GrabbitColors.Text, CircleShape)
    ) {
        Box(
            Modifier
                .offset { IntOffset(bead.roundToPx(), 6.dp.roundToPx()) }
                .size(20.dp)
                .clip(CircleShape)
                .background(if (checked) GrabbitColors.AccentText else GrabbitColors.Text)
        )
    }
}

/** A round tick for lists; the row around it handles the tap. */
@Composable
fun SquareCheck(checked: Boolean, modifier: Modifier = Modifier, hole: Color? = null) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .size(26.dp)
            .clip(CircleShape)
            .background(if (checked) GrabbitColors.Accent else hole ?: Color.Transparent)
            .border(2.dp, if (checked) GrabbitColors.Accent else GrabbitColors.Muted, CircleShape)
    ) {
        if (checked) {
            Icon(
                Icons.Default.Check,
                contentDescription = null,
                tint = GrabbitColors.AccentText,
                modifier = Modifier.size(20.dp)
            )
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

/** A small whole number as stepping stones: as many are lit as are chosen. */
@Composable
fun Stones(value: Int, count: Int, onChange: (Int) -> Unit, what: String) {
    Row(Modifier.selectableGroup()) {
        for (n in 1..count) {
            val lit = n <= value
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(44.dp)
                    .clip(CircleShape)
                    .selectable(selected = n == value, role = Role.RadioButton) { onChange(n) }
                    .semantics { contentDescription = "$n $what" }
            ) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(38.dp)
                        .clip(CircleShape)
                        .background(if (lit) GrabbitColors.Accent else GrabbitColors.Elevated)
                ) {
                    Text(
                        "$n",
                        style = MaterialTheme.typography.titleMedium,
                        color = if (lit) GrabbitColors.AccentText else GrabbitColors.Text,
                        textDecoration = if (n == value) TextDecoration.Underline else null
                    )
                }
            }
        }
    }
}

/** A field as the River draws it: large words on a thick line, no box. */
@Composable
fun LineField(
    value: String,
    onValueChange: (String) -> Unit,
    hint: String,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    clearable: Boolean = false,
    enabled: Boolean = true,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    trailing: @Composable (() -> Unit)? = null
) {
    val line = GrabbitColors.Text
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        singleLine = true,
        enabled = enabled,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = GrabbitColors.Text, fontWeight = FontWeight.SemiBold),
        cursorBrush = SolidColor(GrabbitColors.AccentInk),
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        modifier = modifier.semantics { contentDescription = hint },
        decorationBox = { inner ->
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .heightIn(min = 48.dp)
                    .drawBehind {
                        val thick = 3.dp.toPx()
                        drawLine(line, Offset(0f, size.height - thick / 2), Offset(size.width, size.height - thick / 2), thick)
                    }
            ) {
                if (icon != null) {
                    Icon(icon, contentDescription = null, tint = GrabbitColors.Text, modifier = Modifier.padding(end = 10.dp).size(22.dp))
                }
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
                    if (value.isEmpty()) {
                        Text(hint, style = MaterialTheme.typography.bodyLarge, color = GrabbitColors.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    inner()
                }
                trailing?.invoke()
                if (clearable && value.isNotEmpty()) {
                    SquareButton(Icons.Default.Close, "Clear", { onValueChange("") }, size = 44.dp)
                }
            }
        }
    )
}

/**
 * A setting: on wide screens the label sits right-aligned on the left half and the control on the
 * right half. On a phone they stack, except [inline] controls, which keep the label beside
 * them unless large text leaves it no room.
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
            Text(label, style = MaterialTheme.typography.titleMedium, textAlign = align, modifier = Modifier.fillMaxWidth())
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
            inline && maxWidth / LocalDensity.current.fontScale >= 270.dp -> Row(verticalAlignment = Alignment.CenterVertically) {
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

/** A thin progress line with round ends. */
@Composable
fun ThinBar(progress: Float, modifier: Modifier = Modifier, height: Dp = 6.dp) {
    Box(modifier.fillMaxWidth().height(height).clip(CircleShape).background(GrabbitColors.Elevated)) {
        Box(Modifier.fillMaxWidth(progress.coerceIn(0f, 1f)).fillMaxHeight().clip(CircleShape).background(GrabbitColors.Accent2))
    }
}

/** Lets a picture run edge to edge out of a list that has [side] margins. */
fun Modifier.bleed(side: Dp): Modifier = layout { measurable, constraints ->
    val extra = side.roundToPx() * 2
    val placeable = measurable.measure(constraints.copy(minWidth = constraints.maxWidth + extra, maxWidth = constraints.maxWidth + extra))
    layout(constraints.maxWidth, placeable.height) { placeable.place(-extra / 2, 0) }
}
