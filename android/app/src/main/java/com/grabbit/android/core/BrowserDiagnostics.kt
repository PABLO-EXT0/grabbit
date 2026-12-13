package com.grabbit.android.core

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Thread-safe ring buffer of browser diagnostic lines (WebView callbacks arrive on several threads).
 * Plain JVM code so it can be unit tested.
 */
class BrowserDiagnostics(
    private val capacity: Int = 200,
    private val clock: () -> Long = { System.currentTimeMillis() },
    private val maxHttpErrors: Int = 30
) {
    private val lines = ArrayDeque<String>()
    private var httpErrorCount = 0

    fun log(tag: String, message: String) {
        val time = SimpleDateFormat("HH:mm:ss.SSS", Locale.US).format(Date(clock()))
        val line = "$time [$tag] ${message.take(MAX_LINE)}"
        synchronized(lines) {
            lines.addLast(line)
            while (lines.size > capacity) lines.removeFirst()
        }
    }

    fun console(level: String, message: String, source: String?, line: Int) =
        log("console.$level", "$message (${source.orEmpty()}:$line)")

    fun receivedError(mainFrame: Boolean, url: String?, code: Int, description: String?) =
        log(if (mainFrame) "error.main" else "error.sub", "$code $description $url")

    /** Logs HTTP errors, but only the first [maxHttpErrors] so a noisy page cannot flush the buffer. */
    fun httpError(mainFrame: Boolean, status: Int, url: String?) {
        val n = synchronized(lines) { ++httpErrorCount }
        if (n <= maxHttpErrors) log(if (mainFrame) "http.main" else "http.sub", "$status $url")
        else if (n == maxHttpErrors + 1) log("http", "further HTTP errors suppressed")
    }

    fun renderProcessGone(didCrash: Boolean, priorityAtExit: Int) =
        log("renderer", "gone didCrash=$didCrash priority=$priorityAtExit")

    fun createWindow(isDialog: Boolean, isUserGesture: Boolean) =
        log("window", "onCreateWindow isDialog=$isDialog userGesture=$isUserGesture")

    fun navigation(url: String?, decision: String) = log("nav", "$decision $url")

    fun scriptError(what: String, detail: String?) = log("script", "$what ${detail.orEmpty()}")

    fun clear() = synchronized(lines) {
        lines.clear()
        httpErrorCount = 0
    }

    fun size(): Int = synchronized(lines) { lines.size }

    fun snapshot(): List<String> = synchronized(lines) { lines.toList() }

    /** Full text for the clipboard or a share intent: header lines first, then the buffer. */
    fun dump(header: String): String = header + "\n" + snapshot().joinToString("\n")

    companion object {
        private const val MAX_LINE = 600

        /** Page summary script. Evaluates to a single-line JSON string; never throws. */
        const val SUMMARY_SCRIPT = """(function(){try{var b=document.body;var d=document.documentElement;
return JSON.stringify({href:location.href,title:document.title,readyState:document.readyState,
dark:window.matchMedia('(prefers-color-scheme:dark)').matches,
bodyBg:b?getComputedStyle(b).backgroundColor:null,
scrollHeight:d?d.scrollHeight:null,
textLen:b?b.innerText.length:null,
bodyChildren:b?b.childElementCount:null,
videos:document.getElementsByTagName('video').length,
ua:navigator.userAgent});}catch(e){return 'summary-error: '+e;}})()"""
    }
}
