package com.grabbit.android.ui.screens

import android.webkit.WebView
import android.widget.Toast
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.grabbit.android.core.KvsPage
import com.grabbit.android.core.PastedLink
import com.grabbit.android.ui.common.Ask
import kotlinx.coroutines.delay
import kotlin.coroutines.resume
import kotlin.coroutines.suspendCoroutine

/** Seconds to wait for the pasted page's video: the site's browser check comes first. */
private const val WAIT_SECONDS = 90

/**
 * Watches the Browser tab for the video of [pasted] and asks which quality to download.
 * [onDone] gets the chosen video (with that one quality), or null when nothing was chosen.
 */
@Composable
internal fun PastedQualities(
    pasted: String?,
    webView: WebView?,
    visible: Boolean,
    onDone: (chosen: KvsPage.Item?, pageUrl: String) -> Unit
) {
    val context = LocalContext.current
    var found by remember(pasted) { mutableStateOf<Pair<KvsPage.Item, String>?>(null) }
    var selected by remember(pasted) { mutableIntStateOf(0) }

    LaunchedEffect(pasted, webView) {
        if (pasted == null || webView == null) return@LaunchedEffect
        repeat(WAIT_SECONDS) {
            delay(1000)
            val url = webView.url
            if (url != null && PastedLink.samePage(pasted, url)) {
                val result = suspendCoroutine { next -> webView.evaluateJavascript(PastedLink.SCRIPT) { next.resume(it) } }
                PastedLink.video(result, url)?.let {
                    found = it to url
                    return@LaunchedEffect
                }
            }
        }
        Toast.makeText(context, "No qualities found. Tap Download video on the page.", Toast.LENGTH_LONG).show()
        onDone(null, pasted)
    }

    val (video, url) = found ?: return
    if (!visible) return
    Ask(
        "Choose quality",
        yes = "Download",
        onYes = { onDone(video.copy(variants = listOf(video.variants[selected])), url) },
        onClose = { onDone(null, url) }
    ) {
        if (video.title.isNotBlank()) Text(video.title, maxLines = 2)
        video.variants.forEachIndexed { index, variant ->
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth().clickable { selected = index }.padding(vertical = 2.dp)
            ) {
                RadioButton(selected = index == selected, onClick = { selected = index })
                Text(PastedLink.label(variant))
            }
        }
    }
}
