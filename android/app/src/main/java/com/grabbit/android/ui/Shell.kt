package com.grabbit.android.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.grabbit.android.ui.theme.GrabbitColors
import kotlin.math.sin

/** The stops along the river, from where links are found to where files end up. Every other route belongs to More. */
enum class Place(val route: String, val label: String) {
    BROWSER("browser", "Browser"),
    WAITING("waiting", "Waiting"),
    NOW("downloads", "Now"),
    LIBRARY("library", "Library"),
    MORE("more", "More");

    companion object {
        fun of(route: String): Place = entries.firstOrNull { it.route == route } ?: MORE
    }
}

/** "12", "999+"; nothing for none. */
internal fun countWords(count: Int): String = if (count <= 0) "" else if (count > 999) "999+" else "$count"

/** The course of the river, drawn in one line; the drop on it shows where you are. */
private fun course(x: Float, unit: Float) = (sin(x / unit * 0.052f) * 3.2f + sin(x / unit * 0.021f + 1) * 1.6f) * unit

@Composable
fun BottomBar(route: String, counts: Map<Place, Int> = emptyMap(), onGo: (String) -> Unit) {
    val here = Place.of(route)
    val at by animateFloatAsState(here.ordinal.toFloat(), spring(dampingRatio = 0.68f, stiffness = 260f), label = "here")
    val ink = GrabbitColors.Text
    val paper = GrabbitColors.Bg
    val short = LocalConfiguration.current.screenHeightDp < 500
    val high = (if (short) 50 else 66).dp * LocalDensity.current.fontScale.coerceIn(1f, 1.3f)
    val stops = Place.entries.size
    // Five words share the width: beyond a point they cannot grow with the phone's letters.
    val scale = LocalDensity.current.fontScale.let { minOf(it, 1.2f) / it }
    Box(Modifier.fillMaxWidth().background(paper).navigationBarsPadding()) {
        Row(
            Modifier
                .fillMaxWidth()
                .height(high)
                .selectableGroup()
                .drawWithCache {
                    val unit = density
                    val line = (if (short) 18 else 22).dp.toPx()
                    val step = size.width / stops
                    val path = Path()
                    var x = step * 0.5f
                    val end = size.width - step * 0.5f
                    path.moveTo(x, line + course(x, unit))
                    while (x < end) {
                        x = minOf(end, x + 4 * unit)
                        path.lineTo(x, line + course(x, unit))
                    }
                    val stroke = Stroke(2.dp.toPx(), cap = StrokeCap.Round)
                    onDrawBehind {
                        drawPath(path, ink, style = stroke)
                        for (i in 0 until stops) {
                            val c = step * (i + 0.5f)
                            val p = Offset(c, line + course(c, unit))
                            drawCircle(ink, 5.4.dp.toPx(), p)
                            drawCircle(paper, 3.4.dp.toPx(), p)
                        }
                        val c = step * (at + 0.5f)
                        drawCircle(ink, 7.dp.toPx(), Offset(c, line + course(c, unit)))
                    }
                },
        ) {
            Place.entries.forEach { place ->
                val chosen = here == place
                val count = countWords(counts[place] ?: 0)
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .selectable(
                            selected = chosen, role = Role.Tab, indication = null,
                            interactionSource = remember { MutableInteractionSource() },
                        ) { onGo(place.route) }
                        .semantics(mergeDescendants = true) {
                            contentDescription = if (count.isEmpty()) place.label else "${place.label}, $count"
                        },
                ) {
                    if (count.isNotEmpty()) Text(
                        count,
                        style = MaterialTheme.typography.labelSmall.copy(lineHeight = 13.sp * scale, fontSize = 12.sp * scale),
                        color = GrabbitColors.Muted,
                        maxLines = 1,
                        softWrap = false,
                        modifier = Modifier.align(Alignment.TopCenter),
                    )
                    Text(
                        place.label,
                        style = MaterialTheme.typography.titleSmall.copy(fontSize = 15.sp * scale, fontWeight = if (chosen) FontWeight.Bold else FontWeight.SemiBold),
                        color = ink,
                        maxLines = 1,
                        softWrap = false,
                        modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = if (short) 5.dp else 9.dp),
                    )
                }
            }
        }
    }
}
