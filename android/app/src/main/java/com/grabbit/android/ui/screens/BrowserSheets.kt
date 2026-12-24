package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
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
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.grabbit.android.browser.AddOns
import com.grabbit.android.browser.BrowserPrompt
import com.grabbit.android.core.AddOnPermissions
import com.grabbit.android.core.HeldAction
import com.grabbit.android.core.TabList
import com.grabbit.android.ui.common.Ask
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.LineField
import com.grabbit.android.ui.common.SquareButton
import com.grabbit.android.ui.common.WordButton
import com.grabbit.android.ui.theme.GrabbitColors
import org.mozilla.geckoview.WebExtension

/** The open tabs: tap one to show it. */
@Composable
internal fun TabSheet(tabs: TabList, onSelect: (Long) -> Unit, onClose: (Long) -> Unit, onNew: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        Text("Tabs", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(bottom = 12.dp))
        LazyColumn(Modifier.weight(1f, fill = false), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(tabs.tabs, key = { it.id }) { tab ->
                val shown = tab.id == tabs.activeId
                val name = tab.title.ifBlank { tab.url.takeUnless { it == "about:blank" }.orEmpty() }.ifBlank { "New tab" }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(16.dp))
                        .background(if (shown) GrabbitColors.AccentSoft else GrabbitColors.Elevated)
                        .clickable(role = Role.Tab) { onSelect(tab.id) }
                        .padding(start = 16.dp, top = 4.dp, bottom = 4.dp, end = 4.dp)
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(
                            tab.url, style = MaterialTheme.typography.bodySmall, color = GrabbitColors.Muted,
                            maxLines = 1, overflow = TextOverflow.Ellipsis
                        )
                    }
                    SquareButton(Icons.Default.Close, "Close tab $name", { onClose(tab.id) })
                }
            }
        }
        FlatButton("New tab", onNew, main = true, modifier = Modifier.fillMaxWidth().padding(vertical = 16.dp))
    }
}

/** The square with the number of tabs, in the address bar. */
@Composable
internal fun TabsButton(count: Int, onClick: () -> Unit) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier
            .size(44.dp)
            .clickable(role = Role.Button, onClick = onClick)
            .semantics { contentDescription = "Tabs, $count open" }
    ) {
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier.size(22.dp).border(2.dp, GrabbitColors.Text, RoundedCornerShape(6.dp))
        ) {
            Text(if (count > 99) "∞" else "$count", style = MaterialTheme.typography.labelSmall, color = GrabbitColors.Text)
        }
    }
}

/** Installed add-ons, and the two ways to get more. */
@Composable
internal fun AddOnSheet(addOns: AddOns, onBrowse: () -> Unit, onDismiss: () -> Unit) {
    var removing by remember { mutableStateOf<WebExtension?>(null) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        Text("Add-ons", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(bottom = 4.dp))
        Text(
            "Firefox add-ons from addons.mozilla.org, running inside this browser.",
            style = MaterialTheme.typography.bodyMedium,
            color = GrabbitColors.Muted,
            modifier = Modifier.padding(bottom = 12.dp)
        )
        LazyColumn(Modifier.weight(1f, fill = false), contentPadding = PaddingValues(bottom = 8.dp)) {
            items(addOns.installed, key = { it.id }) { extension ->
                val meta = extension.metaData
                Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
                    Text(meta.name ?: extension.id, style = MaterialTheme.typography.titleMedium)
                    Text(
                        listOfNotNull("Version ${meta.version}", "turned off".takeUnless { meta.enabled }).joinToString(", "),
                        style = MaterialTheme.typography.bodySmall,
                        color = GrabbitColors.Muted
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        if (extension.id in addOns.withButton) {
                            WordButton("Open", {
                                onDismiss()
                                addOns.openPopup(extension)
                            })
                        }
                        if (meta.optionsPageUrl != null) {
                            WordButton("Settings", {
                                onDismiss()
                                addOns.openSettings(extension)
                            })
                        }
                        WordButton("Remove", { removing = extension })
                    }
                }
            }
        }
        if (addOns.installed.isEmpty()) {
            Text("None installed.", style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(bottom = 12.dp))
        }
        if (addOns.installed.none { it.id == "uBlock0@raymondhill.net" }) {
            FlatButton(
                if (addOns.busy) "Fetching…" else "Add uBlock Origin",
                { addOns.install(AddOns.UBLOCK_URL) },
                main = true,
                enabled = !addOns.busy,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp)
            )
        }
        FlatButton("Browse add-ons", onBrowse, modifier = Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 16.dp))
    }
    removing?.let { extension ->
        Ask(
            "Remove ${extension.metaData.name ?: "this add-on"}?",
            yes = "Remove",
            onYes = {
                removing = null
                addOns.remove(extension)
            },
            onClose = { removing = null }
        ) { Text("Its settings are deleted with it.") }
    }
}

/** What can be done with the link or picture under a held finger. */
@Composable
internal fun HeldSheet(actions: List<HeldAction>, onPick: (HeldAction) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 16.dp)) {
        Text(
            actions.firstOrNull()?.url.orEmpty(),
            style = MaterialTheme.typography.bodySmall,
            color = GrabbitColors.Muted,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(bottom = 8.dp)
        )
        actions.forEach { action ->
            FlatButton(action.label, { onPick(action) }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
        }
    }
}

/** A question from a page or an add-on install. [onDone] clears it after the answer. */
@Composable
internal fun PromptDialog(prompt: BrowserPrompt, onDone: () -> Unit) {
    when (prompt) {
        is BrowserPrompt.Page -> {
            var text by remember(prompt) { mutableStateOf(prompt.initial.orEmpty()) }
            fun answer(ok: Boolean) {
                onDone()
                prompt.answer(ok, text)
            }
            Ask(
                "This page says",
                yes = "OK",
                onYes = { answer(true) },
                onClose = { answer(false) },
                no = if (prompt.canCancel) "Cancel" else null
            ) {
                Text(prompt.message.take(2000))
                if (prompt.initial != null) LineField(text, { text = it }, "")
            }
        }
        is BrowserPrompt.Choose -> {
            var chosen by remember(prompt) {
                mutableStateOf(prompt.choices.filter { it.selected }.map { it.id }.toSet())
            }
            fun answer(ids: List<String>?) {
                onDone()
                prompt.answer(ids)
            }
            Ask(
                prompt.title.ifBlank { "Choose" },
                yes = if (prompt.multiple) "Done" else "Cancel",
                onYes = { answer(if (prompt.multiple) chosen.toList() else null) },
                onClose = { answer(null) },
                no = null
            ) {
                LazyColumn(Modifier.heightIn(max = 320.dp)) {
                    items(prompt.choices) { choice ->
                        val on = choice.id in chosen
                        Text(
                            (if (on) "● " else "○ ") + choice.label,
                            style = MaterialTheme.typography.bodyLarge,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable(enabled = choice.enabled) {
                                    if (prompt.multiple) chosen = if (on) chosen - choice.id else chosen + choice.id
                                    else answer(listOf(choice.id))
                                }
                                .padding(vertical = 12.dp)
                        )
                    }
                }
            }
        }
        is BrowserPrompt.AddOn -> {
            fun answer(ok: Boolean) {
                onDone()
                prompt.answer(ok)
            }
            val name = prompt.extension.metaData.name ?: "this add-on"
            val lines = AddOnPermissions.describe(prompt.permissions, prompt.origins)
            Ask(
                if (prompt.update) "$name asks for more" else "Add $name?",
                yes = if (prompt.update) "Allow" else "Add",
                onYes = { answer(true) },
                onClose = { answer(false) }
            ) {
                Column(Modifier.heightIn(max = 320.dp)) {
                    LazyColumn {
                        item { Text(if (lines.isEmpty()) "It asks for no special permissions." else "It will be able to:") }
                        items(lines) { Text("• $it", modifier = Modifier.padding(top = 4.dp)) }
                        if (prompt.data.isNotEmpty() && prompt.data != listOf("none")) {
                            item { Text("Data it says it collects: ${prompt.data.joinToString(", ")}", modifier = Modifier.padding(top = 8.dp)) }
                        }
                    }
                }
            }
        }
    }
}
