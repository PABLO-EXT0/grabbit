package com.grabbit.android.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class StorageHelperTest {
    @Test fun onlyAndroid8And9AskForStorage() {
        assertTrue(StorageHelper.needsStoragePermission(26)) // Android 8.0, the oldest supported
        assertTrue(StorageHelper.needsStoragePermission(28)) // Android 9
        assertFalse(StorageHelper.needsStoragePermission(29)) // Android 10 saves through MediaStore
        assertFalse(StorageHelper.needsStoragePermission(35))
    }
}
