package com.grabbit.android.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.GridView
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.Menu
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.grabbit.android.ui.theme.GrabbitColors

/** The four places of the bottom bar. Every other route belongs to More. */
enum class Place(val route: String, val label: String, val icon: ImageVector) {
    NOW("downloads", "Now", Icons.Outlined.PlayArrow),
    BROWSER("browser", "Browser", Icons.Outlined.Language),
    LIBRARY("library", "Library", Icons.Outlined.GridView),
    MORE("more", "More", Icons.Outlined.Menu);

    companion object {
        fun of(route: String): Place = entries.firstOrNull { it.route == route } ?: MORE
    }
}

@Composable
fun BottomBar(route: String, onGo: (String) -> Unit) {
    Row(
        Modifier.fillMaxWidth().background(GrabbitColors.Bg).navigationBarsPadding().padding(horizontal = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Place.entries.forEach { place ->
            val here = Place.of(route) == place
            val color = if (here) GrabbitColors.Accent else GrabbitColors.Text
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
                modifier = Modifier
                    .weight(1f)
                    .selectable(selected = here, role = Role.Tab) { onGo(place.route) }
                    .heightIn(min = 60.dp)
                    .padding(vertical = 6.dp),
            ) {
                Icon(place.icon, contentDescription = null, tint = color)
                Text(place.label, style = MaterialTheme.typography.labelSmall, color = color, maxLines = 1)
            }
        }
    }
}
