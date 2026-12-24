package com.grabbit.android.ui.common

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.Ink
import com.grabbit.android.ui.theme.LocalGrabbitPalette
import com.grabbit.android.ui.theme.NightPalette

/** The dark ink of questions, the same by day and by night. */
private val AskInk = Ink(
    "dark", pale = Color(0xFFA9A8C6), light = Color(0xFF6E6D92), full = Color(0xFF1D1D38), deep = Color(0xFF14142B),
    on = Color.White, word = Color(0xFF14142B), wordNight = Color(0xFFF4F3FF),
)

/** What stands in a pool of dark ink is drawn as by night. */
private val AskPalette = NightPalette.copy(
    bg = AskInk.full, surface = Color(0xFF2B2B4D), elevated = Color(0xFF34345A), border = Color(0xFF55557C),
)

/**
 * A question in a pool of dark ink. [yes] is its one filled button; "no" is a quiet word beside it. The
 * content scrolls with the pool, so it must not scroll by itself.
 */
@Composable
fun Ask(
    title: String,
    yes: String,
    onYes: () -> Unit,
    onClose: () -> Unit,
    enabled: Boolean = true,
    no: String? = "Cancel",
    onNo: () -> Unit = onClose,
    content: @Composable ColumnScope.() -> Unit = {},
) = Puddle(AskInk, title, onClose) { AskBody(title, yes, onYes, enabled, no, onNo, content) }

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ColumnScope.AskBody(
    title: String,
    yes: String,
    onYes: () -> Unit,
    enabled: Boolean,
    no: String?,
    onNo: () -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    CompositionLocalProvider(LocalGrabbitPalette provides AskPalette) {
        Text(
            title,
            style = MaterialTheme.typography.headlineSmall,
            maxLines = 4,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(end = 48.dp, bottom = 12.dp).semantics { heading() },
        )
        ProvideTextStyle(MaterialTheme.typography.bodyMedium) { content() }
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(20.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
            modifier = Modifier.padding(top = 20.dp),
        ) {
            FlatButton(yes, onYes, main = true, enabled = enabled)
            if (no != null) WordButton(no, onNo)
        }
    }
}

/** A line that is ticked or not; all of it answers to the touch. */
@Composable
fun TickRow(text: String, checked: Boolean, onChange: (Boolean) -> Unit, modifier: Modifier = Modifier) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        modifier = modifier
            .fillMaxWidth()
            .toggleable(value = checked, role = Role.Checkbox, onValueChange = onChange)
            .heightIn(min = 48.dp)
            .padding(vertical = 6.dp),
    ) {
        SquareCheck(checked)
        Text(text, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
    }
}
