package com.grabbit.android.core

import java.io.FileNotFoundException
import java.io.IOException
import java.net.SocketTimeoutException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RetryPolicyTest {
    @Test fun networkDropsAreInterruptions() {
        assertTrue(RetryPolicy.isInterruption(SocketTimeoutException("timeout")))
        assertTrue(RetryPolicy.isInterruption(IOException("Software caused connection abort")))
        assertTrue(RetryPolicy.isInterruption(RuntimeException("wrap", IOException("unexpected end of stream"))))
    }

    @Test fun browserInterruptionsRetry() {
        assertTrue(RetryPolicy.isInterruption(IllegalStateException("The Browser tab kept interrupting the download.")))
    }

    @Test fun genuineFailuresDoNot() {
        assertFalse(RetryPolicy.isInterruption(IllegalStateException("Protected content (DRM): this video cannot be downloaded.")))
        assertFalse(RetryPolicy.isInterruption(IOException("No space left on device")))
        assertFalse(RetryPolicy.isInterruption(FileNotFoundException("x")))
        assertFalse(RetryPolicy.isInterruption(IllegalStateException("HTTP Error 404")))
        assertFalse(RetryPolicy.isInterruption(IllegalStateException("The site kept rate-limiting this download.")))
    }

    @Test fun retriesStopAfterTheLimit() {
        val e = IOException("connection reset")
        assertTrue(RetryPolicy.shouldRetry(e, RetryPolicy.MAX_RETRIES - 1))
        assertFalse(RetryPolicy.shouldRetry(e, RetryPolicy.MAX_RETRIES))
    }

    @Test fun backoffGrowsAndIsCapped() {
        assertEquals(5_000L, RetryPolicy.backoffMs(1))
        assertEquals(10_000L, RetryPolicy.backoffMs(2))
        assertEquals(20_000L, RetryPolicy.backoffMs(3))
        assertEquals(60_000L, RetryPolicy.backoffMs(10))
    }
}
