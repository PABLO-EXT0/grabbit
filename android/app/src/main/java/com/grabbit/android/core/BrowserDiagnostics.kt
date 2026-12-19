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

    fun log(tag: String, message: String, maxLine: Int = MAX_LINE) {
        val time = SimpleDateFormat("HH:mm:ss.SSS", Locale.US).format(Date(clock()))
        val line = "$time [$tag] ${message.take(maxLine)}"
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

    /** Logs which URL a Facebook video tap chose (null = none) and the candidates, without query strings. */
    fun videoPick(chosen: String?, candidates: List<String>) =
        log(
            "videobtn",
            "fb pick chosen=${chosen?.let { hostPath(it) } ?: "none"} candidates=" +
                candidates.take(40).joinToString(" ") { hostPath(it) }
        )

    fun clear() = synchronized(lines) {
        lines.clear()
        httpErrorCount = 0
    }

    fun size(): Int = synchronized(lines) { lines.size }

    fun snapshot(): List<String> = synchronized(lines) { lines.toList() }

    /** Full text for the clipboard or a share intent: header lines first, then the buffer. */
    fun dump(header: String, extra: String = ""): String =
        header + "\n" + (if (extra.isBlank()) "" else extra.trimEnd() + "\n") + snapshot().joinToString("\n")

    companion object {
        /** `host/path` of a URL: no scheme, query or fragment. */
        fun hostPath(url: String): String {
            val rest = url.substringAfter("://", url).substringBefore('#').substringBefore('?')
            return rest.take(120)
        }

        private const val MAX_LINE = 600

        /** Page summary lines carry the paint probe, which is much longer than an ordinary line. */
        const val MAX_SUMMARY_LINE = 6000

        /**
         * Page summary and paint probe. Evaluates to a single-line JSON string; never throws.
         * Probes what is painted at 5 viewport points, big fixed/absolute overlays and each video.
         */
        const val SUMMARY_SCRIPT = """(function(){try{var b=document.body;var d=document.documentElement;
var W=window.innerWidth,H=window.innerHeight;
function rc(e){var q=e.getBoundingClientRect();return [Math.round(q.left),Math.round(q.top),Math.round(q.width),Math.round(q.height)];}
function cl(e){var c=e.className;if(c&&typeof c!=='string')c=c.baseVal;return String(c||'').slice(0,60);}
function info(e){if(!e)return null;var s=getComputedStyle(e);
return {tag:e.tagName,id:String(e.id||'').slice(0,40),cls:cl(e),bg:s.backgroundColor,op:s.opacity,pos:s.position,z:s.zIndex,rect:rc(e)};}
var pts=[[0.5,0.5],[0.25,0.25],[0.75,0.25],[0.25,0.75],[0.75,0.75]];
var points=pts.map(function(p){try{return info(document.elementFromPoint(W*p[0],H*p[1]));}catch(e){return 'err';}});
var covers=[];var all=document.querySelectorAll('*');var lim=Math.min(all.length,6000);
for(var i=0;i<lim&&covers.length<8;i++){var el=all[i];var s=getComputedStyle(el);
if(s.position!=='fixed'&&s.position!=='absolute')continue;
var q=el.getBoundingClientRect();
var w=Math.min(q.right,W)-Math.max(q.left,0);var h=Math.min(q.bottom,H)-Math.max(q.top,0);
if(w>0&&h>0&&w*h>0.6*W*H){covers.push({tag:el.tagName,cls:cl(el),bg:s.backgroundColor,op:s.opacity,z:s.zIndex,display:s.display,vis:s.visibility,pos:s.position});}}
var vids=[];var vs=document.getElementsByTagName('video');
for(var j=0;j<vs.length&&j<4;j++){var v=vs[j];var host='';
try{var u=new URL(v.currentSrc);host=u.host||u.protocol;}catch(e){}
vids.push({ready:v.readyState,net:v.networkState,paused:v.paused,err:v.error?v.error.code:null,host:host,
vw:v.videoWidth,vh:v.videoHeight,rect:rc(v)});}
return JSON.stringify({href:location.href,title:document.title,readyState:document.readyState,
dark:window.matchMedia('(prefers-color-scheme:dark)').matches,
viewport:[W,H,window.devicePixelRatio],
bodyBg:b?getComputedStyle(b).backgroundColor:null,
scrollHeight:d?d.scrollHeight:null,
textLen:b?b.innerText.length:null,
bodyChildren:b?b.childElementCount:null,
videos:vs.length,
points:points,covers:covers,videoInfo:vids,
ua:navigator.userAgent});}catch(e){return 'summary-error: '+e;}})()"""
    }
}
