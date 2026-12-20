package com.grabbit.android.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class KeepAwakeTest {
    @Test fun onWhenEnabledAndDownloading() = assertTrue(shouldKeepScreenOn(true, 1))
    @Test fun offWhenToggleOff() = assertFalse(shouldKeepScreenOn(false, 3))
    @Test fun offWhenNothingActive() = assertFalse(shouldKeepScreenOn(true, 0))
    @Test fun offWhenBothOff() = assertFalse(shouldKeepScreenOn(false, 0))
}
