package com.grabbit.android.ui.widgets

import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import android.util.LruCache
import android.util.Size
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.toSize
import com.grabbit.android.core.Files
import com.grabbit.android.ui.theme.GrabbitDisplay
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.security.MessageDigest

/** Dark and light tone pairs of the drawn stand-ins (same as the desktop); a site always gets the same pair. */
private val TONES = listOf(
    Color(0xFF3A0A24) to Color(0xFFFF4A8D),
    Color(0xFF0D2436) to Color(0xFF4FB7FF),
    Color(0xFF2B1436) to Color(0xFFB98BFF),
    Color(0xFF36200A) to Color(0xFFFFAB40),
    Color(0xFF0C2B22) to Color(0xFF4BD8A0),
    Color(0xFF371212) to Color(0xFFFF7A5C)
)

internal fun toneIndex(site: String): Int {
    val first = MessageDigest.getInstance("SHA-1").digest(site.ifEmpty { "direct" }.toByteArray())[0]
    return (first.toInt() and 0xFF) % TONES.size
}

/** How a saved video's picture is read; replaceable so previews and screenshots can supply their own. */
fun interface PictureLoader {
    fun load(context: Context, path: String): Bitmap?
}

private val cache = LruCache<String, Bitmap>(24)

val LocalPictureLoader = staticCompositionLocalOf {
    PictureLoader { context, path ->
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) null
        else cache.get(path) ?: Files.find(context, path)?.let { uri ->
            runCatching { context.contentResolver.loadThumbnail(uri, Size(640, 360), null) }.getOrNull()
                ?.also { cache.put(path, it) }
        }
    }
}

/** The video's own picture when [path] has one, otherwise a film leader frame. Square corners. */
@Composable
fun VideoPicture(path: String?, site: String, label: String, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val loader = LocalPictureLoader.current
    val bitmap by produceState<Bitmap?>(null, path) {
        value = path?.let { withContext(Dispatchers.IO) { loader.load(context, it) } }
    }
    Box(modifier.clipToBounds()) {
        val picture = bitmap
        if (picture != null) {
            Image(
                picture.asImageBitmap(),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize()
            )
        } else {
            FilmLeader(site, label, Modifier.fillMaxSize())
        }
    }
}

/** A countdown frame of film leader in the site's two tones, with a short [label] such as MP4 in the middle. */
@Composable
fun FilmLeader(site: String, label: String, modifier: Modifier = Modifier) {
    val (dark, light) = remember(site) { TONES[toneIndex(site)] }
    val measurer = rememberTextMeasurer()
    Canvas(modifier.clipToBounds()) {
        val centre = Offset(size.width * 0.5f, size.height * 0.5f)
        val unit = minOf(size.height, size.width * 9f / 16f) / 720f
        drawRect(
            Brush.radialGradient(
                0f to lerp(dark, light, 0.42f),
                0.55f to lerp(dark, light, 0.12f),
                1f to lerp(dark, Color.Black, 0.4f),
                center = centre,
                radius = size.width * 0.62f
            )
        )
        drawArc(
            lerp(dark, light, 0.6f).copy(alpha = 0.3f),
            startAngle = -90f,
            sweepAngle = 235f,
            useCenter = true,
            topLeft = Offset(centre.x - size.width, centre.y - size.width),
            size = androidx.compose.ui.geometry.Size(size.width * 2, size.width * 2)
        )
        val line = Color.White.copy(alpha = 0.31f)
        val thin = (3 * unit).coerceAtLeast(1f)
        drawLine(line, Offset(0f, centre.y), Offset(size.width, centre.y), thin)
        drawLine(line, Offset(centre.x, 0f), Offset(centre.x, size.height), thin)
        drawCircle(Color.White.copy(alpha = 0.75f), 280 * unit, centre, style = Stroke((10 * unit).coerceAtLeast(1f)))
        drawCircle(lerp(dark, light, 0.2f).copy(alpha = 0.9f), 236 * unit, centre)
        val pixels = 236 * unit * when (label.length) {
            0, 1 -> 1.1f
            2 -> 0.85f
            3 -> 0.62f
            4 -> 0.5f
            else -> 0.38f
        }
        val text = measurer.measure(
            label,
            TextStyle(color = Color.White, fontFamily = GrabbitDisplay, fontWeight = FontWeight.Bold, fontSize = pixels.toSp()),
            softWrap = false,
            maxLines = 1
        )
        drawText(text, topLeft = Offset(centre.x - text.size.toSize().width / 2, centre.y - text.size.toSize().height / 2))
    }
}
