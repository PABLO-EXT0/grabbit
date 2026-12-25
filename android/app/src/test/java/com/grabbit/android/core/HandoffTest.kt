package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Test

class HandoffTest {
    @Test
    fun eachAppTakesOnlyWhatItCanUse() {
        val files = listOf("Video" to "clip.mp4", "Audio" to "song.M4A", "Audio" to "radio.wma", "Documents" to "notes.pdf")
        fun taken(app: Handoff.App) = files.filter { (category, name) -> app.accepts(category, name) }.map { it.second }
        assertEquals(listOf("clip.mp4"), taken(Handoff.App.VIDSIZE))
        assertEquals(listOf("song.M4A"), taken(Handoff.App.CUEFORM))
        assertEquals(files.map { it.second }, taken(Handoff.App.BOXCAR))
    }
}
