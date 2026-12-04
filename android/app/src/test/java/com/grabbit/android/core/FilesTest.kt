package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FilesTest {
    @Test fun savedPathsAsMediaStoreKnowsThem() {
        assertEquals("Download/Grabbit/Video/" to "a b.mp4", Files.splitSavedPath("Downloads/Grabbit/Video/a b.mp4"))
        assertEquals("Download/" to "a.mp4", Files.splitSavedPath("Downloads/a.mp4"))
        assertNull(Files.splitSavedPath("/storage/emulated/0/Download/a.mp4"))
        assertNull(Files.splitSavedPath("Downloads/Grabbit/"))
    }
}
