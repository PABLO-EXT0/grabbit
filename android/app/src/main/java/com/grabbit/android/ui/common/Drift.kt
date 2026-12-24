package com.grabbit.android.ui.common

import android.provider.Settings
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first

/** False when animations are switched off in the phone's settings. */
@Composable
fun rememberMotionOn(): Boolean {
    val context = LocalContext.current
    return remember(context) {
        Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f
    }
}

/**
 * The clock of drifting things, in seconds. It is only a number that grows: read it while drawing, never
 * while composing. It slows to a stop [IDLE_SECONDS] after the last [wake], and stands still while the
 * app is not in front, so that nothing is drawn for nobody.
 */
class Drift internal constructor(internal val moving: Boolean) {
    private val now = mutableFloatStateOf(START)
    val seconds: State<Float> get() = now

    private val awake = MutableStateFlow(true)
    private var left = IDLE_SECONDS

    fun wake() {
        left = IDLE_SECONDS
        if (moving) awake.value = true
    }

    internal suspend fun run() {
        while (true) {
            awake.first { it }
            var last = 0L
            while (left > 0f) {
                withFrameNanos { frame ->
                    if (last != 0L) {
                        val step = ((frame - last) / 1e9f).coerceIn(0f, 0.05f)
                        left -= step
                        // The last seconds run ever slower, so it comes to rest instead of freezing.
                        now.floatValue += step * (left / EASE_SECONDS).coerceIn(0f, 1f)
                    }
                    last = frame
                }
            }
            awake.value = false
        }
    }

    internal companion object {
        /** Any place in the drift will do; not zero, where all the waves would line up. */
        const val START = 40f
        const val IDLE_SECONDS = 25f
        const val EASE_SECONDS = 3f
    }
}

@Composable
fun rememberDrift(): Drift {
    val moving = rememberMotionOn()
    val drift = remember(moving) { Drift(moving) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(drift, lifecycle) {
        if (drift.moving) lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            drift.wake()
            drift.run()
        }
    }
    return drift
}
