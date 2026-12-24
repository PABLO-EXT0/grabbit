package com.grabbit.android.ui.common

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.GenericShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.paneTitle
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.grabbit.android.ui.theme.Ink

/** A pool of ink: sides that bulge a little, corners that are almost round, no two alike. */
val PuddleShape = GenericShape { size, _ ->
    val w = size.width
    val h = size.height
    val r = minOf(w, h) * 0.2f
    val out = minOf(w * 0.022f, 10f * w / 400f)
    moveTo(r, out * 0.6f)
    quadraticTo(w * 0.5f, -out * 0.2f, w - r * 1.1f, out)
    cubicTo(w - r * 0.4f, out * 1.2f, w - out, r * 0.4f, w - out * 0.6f, r)
    quadraticTo(w + out * 0.3f, h * 0.5f, w - out, h - r * 1.05f)
    cubicTo(w - out * 1.2f, h - r * 0.35f, w - r * 0.35f, h - out * 0.4f, w - r, h - out * 0.4f)
    quadraticTo(w * 0.5f, h + out * 0.2f, r * 1.1f, h - out)
    cubicTo(r * 0.4f, h - out * 1.3f, out, h - r * 0.4f, out * 0.8f, h - r)
    quadraticTo(-out * 0.3f, h * 0.5f, out, r * 1.1f)
    cubicTo(out * 1.2f, r * 0.35f, r * 0.35f, out * 0.8f, r, out * 0.6f)
    close()
}

/** One thing held in a pool of its site's ink, over the page. */
@Composable
fun Puddle(ink: Ink, label: String, onClose: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    val moving = rememberMotionOn()
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        val swell = remember { Animatable(if (moving) 0.72f else 1f) }
        LaunchedEffect(Unit) { swell.animateTo(1f, spring(dampingRatio = 0.62f, stiffness = 380f)) }
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .fillMaxSize()
                .pointerInput(Unit) { detectTapGestures { onClose() } }
                .safeDrawingPadding()
                .padding(8.dp),
        ) {
            PuddleBody(
                ink, label, onClose,
                Modifier.graphicsLayer {
                    scaleX = swell.value
                    scaleY = 2f - swell.value.coerceAtLeast(1f) - (1f - swell.value.coerceAtMost(1f))
                    alpha = ((swell.value - 0.7f) * 6f).coerceIn(0f, 1f)
                },
                content,
            )
        }
    }
}

@Composable
internal fun PuddleBody(
    ink: Ink,
    label: String,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    CompositionLocalProvider(LocalContentColor provides ink.on) {
        Box(
            modifier
                .widthIn(max = 480.dp)
                .fillMaxWidth()
                .clip(PuddleShape)
                .background(ink.full)
                .pointerInput(Unit) { detectTapGestures { } } // a tap on it is not a tap beside it
                .semantics { paneTitle = label },
        ) {
            Column(
                Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 26.dp),
                content = content,
            )
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = 14.dp, end = 12.dp)
                    .size(48.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button, onClick = onClose),
            ) {
                Icon(Icons.Default.Close, contentDescription = "Close", modifier = Modifier.size(26.dp))
            }
        }
    }
}

/** A pill on ink: filled for the main action, an outline otherwise. */
@Composable
fun InkButton(ink: Ink, text: String, onClick: () -> Unit, modifier: Modifier = Modifier, main: Boolean = false, enabled: Boolean = true) {
    val look = if (main) Modifier.background(ink.on) else Modifier.border(2.5.dp, ink.on.copy(alpha = if (enabled) 1f else 0.4f), CircleShape)
    Box(
        contentAlignment = Alignment.Center,
        modifier = modifier
            .defaultMinSize(minHeight = 48.dp)
            .clip(CircleShape)
            .then(look)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 20.dp, vertical = 8.dp),
    ) {
        Text(
            text,
            style = MaterialTheme.typography.titleMedium,
            color = when {
                !main -> ink.on.copy(alpha = if (enabled) 1f else 0.4f)
                ink.on == Color.White -> ink.deep
                else -> Color.White
            },
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}
