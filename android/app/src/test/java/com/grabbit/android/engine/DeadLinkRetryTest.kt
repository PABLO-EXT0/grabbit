package com.grabbit.android.engine

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

class DeadLinkRetryTest {
    private fun run(failures: Int, message: String): Pair<Int, String> {
        var calls = 0
        var cleared = 0
        val result = runBlocking {
            runCatching {
                YtDlpEngine.retryDeadLinks(pauseMs = 0, beforeRetry = { cleared++ }) {
                    if (++calls <= failures) throw RuntimeException(message)
                    "saved"
                }
            }.getOrElse { "failed" }
        }
        assertEquals(calls - 1, cleared)
        return calls to result
    }

    @Test fun aDeadLinkIsFetchedAgain() {
        assertEquals(2 to "saved", run(1, "ERROR: unable to download video data: HTTP Error 410: Gone"))
    }

    @Test fun itGivesUpAfterThreeTries() {
        assertEquals(3 to "failed", run(9, "ERROR: unable to download video data: HTTP Error 410: Gone"))
    }

    @Test fun otherErrorsAreNotRetried() {
        // A 410 warning before a different error must not count.
        assertEquals(1 to "failed", run(9, "WARNING: m3u8: HTTP Error 410: Gone\nERROR: Video unavailable"))
    }

    @Test fun aSpentSignedLinkIsFetchedAgain() {
        assertEquals(2 to "saved", run(1, "HTTP Error 403"))
    }

    @Test fun aBotCheckIsNotRetried() {
        assertEquals(1 to "failed", run(9, "HTTP Error 403: Sign in to confirm you're not a bot"))
    }
}
