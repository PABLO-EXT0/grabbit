package com.grabbit.android.ui

import com.grabbit.android.browser.takesPlace
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PromptPlaceTest {
    @Test
    fun `a page's alert does not dismiss the question about an add-on`() {
        assertFalse(takesPlace(addOnWaiting = true, nextIsAddOn = false))
        assertTrue(takesPlace(addOnWaiting = true, nextIsAddOn = true))
        assertTrue(takesPlace(addOnWaiting = false, nextIsAddOn = false))
        assertTrue(takesPlace(addOnWaiting = false, nextIsAddOn = true))
    }
}
