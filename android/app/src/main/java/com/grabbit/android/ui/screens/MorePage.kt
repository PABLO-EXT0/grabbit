package com.grabbit.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.common.FlatButton
import com.grabbit.android.ui.common.PageTitle
import com.grabbit.android.ui.common.Rope
import com.grabbit.android.ui.common.bleed
import com.grabbit.android.ui.common.rememberDrift
import com.grabbit.android.ui.theme.GrabbitColors
import com.grabbit.android.ui.theme.Inks

/** The other pages, as large words. */
@Composable
fun MorePage(
    onCompress: () -> Unit,
    onSites: () -> Unit,
    onPlaylists: () -> Unit,
    onSettings: () -> Unit,
    canPause: Boolean,
    canResume: Boolean,
    onPauseAll: () -> Unit,
    onResumeAll: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .background(GrabbitColors.Bg)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        PageTitle("More")
        // A piece of the river, to the edges of the page.
        val drift = rememberDrift()
        val rope = remember { Rope(5) }
        val glint = if (GrabbitColors.Night) Color.White.copy(alpha = 0.8f) else Color.White
        Spacer(
            Modifier.bleed(16.dp).fillMaxWidth().height(84.dp)
                .drawBehind { with(rope) { draw(drift.seconds.value, size.height / 2, Inks.take(5), glint) } }
        )
        listOf("Playlists" to onPlaylists, "Compress" to onCompress, "Sites" to onSites, "Settings" to onSettings)
            .forEach { (label, go) ->
                Text(
                    label,
                    style = MaterialTheme.typography.headlineMedium,
                    color = GrabbitColors.Text,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(role = Role.Button, onClick = go)
                        .defaultMinSize(minHeight = 56.dp)
                        .padding(vertical = 12.dp),
                )
            }
        Spacer(Modifier.height(24.dp))
        Text("Everything", style = MaterialTheme.typography.bodyMedium, color = GrabbitColors.Muted)
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FlatButton("Pause all", onPauseAll, enabled = canPause)
            FlatButton("Resume all", onResumeAll, enabled = canResume)
        }
    }
}
