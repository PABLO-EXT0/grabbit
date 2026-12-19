package com.grabbit.android.engine

import org.junit.Assert.assertEquals
import org.junit.Test

class VideoCompressorTest {
    @Test
    fun bitrateFromPixelsAndCapped() {
        assertEquals(1_944_000, VideoCompressor.targetBitrate(1280, 720, 30f, 0.07, null))
        assertEquals(500_000, VideoCompressor.targetBitrate(1280, 720, 30f, 0.07, 500_000L))
    }
}
