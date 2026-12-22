package com.grabbit.android.ui.common

import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.sp

/** Whether any line but the last ends in the middle of a word; [ends] are where the lines end in [text]. */
internal fun breaksWord(text: String, ends: List<Int>): Boolean = ends.dropLast(1).any { end ->
    end in 1 until text.length && !text[end - 1].isWhitespace() && !text[end].isWhitespace() && text[end - 1] != '-'
}

/** A title that shrinks, as far as [smallest] sp, rather than break "2026.zip" in the middle. */
@Composable
fun WholeWords(
    text: String,
    style: TextStyle,
    color: Color,
    maxLines: Int,
    modifier: Modifier = Modifier,
    smallest: Float = 20f,
) {
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    BoxWithConstraints(modifier) {
        val width = constraints.maxWidth
        val fitted = remember(text, style, width, maxLines, density.density, density.fontScale) {
            var size = style.fontSize.value
            var candidate = style
            while (size > smallest) {
                val result = measurer.measure(text, candidate, constraints = Constraints(maxWidth = width))
                val ends = List(result.lineCount) { result.getLineEnd(it) }
                if (!breaksWord(text, ends.take(maxLines + 1))) break
                size -= 2f
                candidate = style.copy(fontSize = size.sp, lineHeight = style.lineHeight * (size / style.fontSize.value))
            }
            candidate
        }
        Text(text, style = fitted, color = color, maxLines = maxLines, overflow = TextOverflow.Ellipsis)
    }
}
