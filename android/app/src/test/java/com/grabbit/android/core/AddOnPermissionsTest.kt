package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Test

class AddOnPermissionsTest {
    @Test fun allSitesComeFirstAndQuietOnesAreLeftOut() {
        assertEquals(
            listOf("Read and change your data on all websites", "Block or change requests", "somethingNew"),
            AddOnPermissions.describe(listOf("storage", "webRequestBlocking", "somethingNew", "<all_urls>"), listOf("<all_urls>"))
        )
    }

    @Test fun namedSitesAreListed() {
        assertEquals(
            listOf("Read and change your data on a.com, b.com"),
            AddOnPermissions.describe(emptyList(), listOf("https://a.com/*", "*://b.com/x"))
        )
    }
}
