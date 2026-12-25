package com.grabbit.android.browser

import android.os.Handler
import android.os.Looper
import com.grabbit.android.core.ExtensionMessage
import com.grabbit.android.core.NavDecision
import com.grabbit.android.core.NavigationPolicy
import com.grabbit.android.core.PageCalls
import org.mozilla.geckoview.AllowOrDeny
import org.mozilla.geckoview.GeckoResult
import org.mozilla.geckoview.GeckoSession
import org.mozilla.geckoview.WebExtension
import org.mozilla.geckoview.WebRequestError

/** What reading a page's qualities needs of the page. [HiddenPage] is the real one. */
interface ReadablePage {
    val url: String?
    val loaded: Boolean
    val failed: Boolean
    val userAgent: String?
    fun open()
    fun close()

    suspend fun ask(fn: String): Any?
}

/**
 * A page outside the tabs, read by the built-in extension. It has no view until the user has to answer
 * something on it. It opens no windows, plays nothing and gets no permissions. Main thread only; [close] it.
 */
class HiddenPage(private val address: String) : ReadablePage {
    val session = GeckoSession(GeckoEngine.sessionSettings())

    /** The address the page is at, which may not be the one asked for. */
    override var url: String? = null
        private set
    override var loaded = false
        private set
    override var failed = false
        private set
    override var userAgent: String? = null
        private set

    private var calls: PageCalls? = null
    private var closed = false
    private val main = Handler(Looper.getMainLooper())

    /** [GeckoEngine.runtime] must have been called. */
    override fun open() {
        wire()
        live.add(this)
        session.open(GeckoEngine.started())
        GeckoEngine.whenReady {
            if (closed) return@whenReady
            GeckoEngine.finder?.let { session.webExtensionController.setMessageDelegate(it, messages, GeckoEngine.APP) }
            session.setActive(true)
            session.loadUri(address)
        }
    }

    /** The page's answer to a call in bridge.js, or null while it has none. */
    override suspend fun ask(fn: String): Any? = calls?.call(fn, emptyArray())

    override fun close() {
        if (closed) return
        closed = true
        live.remove(this)
        calls?.close()
        // A view still holding the session lets go of it first.
        main.postDelayed({ if (session.isOpen) session.close() }, 500)
    }

    private val messages = object : WebExtension.MessageDelegate {
        override fun onConnect(port: WebExtension.Port) {
            if (!port.sender.isTopLevel) return
            calls?.close()
            val mine = PageCalls { message -> main.post { if (!closed) runCatching { port.postMessage(message) } } }
            calls = mine
            port.setDelegate(object : WebExtension.PortDelegate {
                override fun onPortMessage(message: Any, port: WebExtension.Port) {
                    val answer = ExtensionMessage.parse(message) as? ExtensionMessage.Answer ?: return
                    mine.answer(answer.id, answer.value)
                }

                override fun onDisconnect(port: WebExtension.Port) = mine.close()
            })
        }

        // Grabbit's own buttons stay off this page.
        override fun onMessage(nativeApp: String, message: Any, sender: WebExtension.MessageSender): GeckoResult<Any>? =
            if (ExtensionMessage.parse(message) is ExtensionMessage.Hello) {
                GeckoResult.fromValue(org.json.JSONObject().put("videoButtons", false))
            } else null
    }

    private fun wire() {
        session.permissionDelegate = PagePermissions.NoAutoplay
        session.navigationDelegate = object : GeckoSession.NavigationDelegate {
            override fun onLocationChange(
                session: GeckoSession,
                url: String?,
                perms: List<GeckoSession.PermissionDelegate.ContentPermission>,
                hasUserGesture: Boolean
            ) {
                if (url != null && url != GeckoEngine.BLANK) this@HiddenPage.url = url
            }

            override fun onLoadRequest(
                session: GeckoSession,
                request: GeckoSession.NavigationDelegate.LoadRequest
            ): GeckoResult<AllowOrDeny> = when (val decision = NavigationPolicy.decide(request.uri)) {
                NavDecision.Allow -> GeckoResult.allow()
                NavDecision.Block -> GeckoResult.deny()
                is NavDecision.Redirect -> {
                    main.post { if (!closed) session.loadUri(decision.url) }
                    GeckoResult.deny()
                }
            }

            override fun onLoadError(session: GeckoSession, uri: String?, error: WebRequestError): GeckoResult<String>? {
                failed = true
                return null
            }
        }
        session.progressDelegate = object : GeckoSession.ProgressDelegate {
            override fun onPageStart(session: GeckoSession, url: String) {
                loaded = false
                failed = false
                session.userAgent.accept { agent -> agent?.let { userAgent = it } }
            }

            override fun onPageStop(session: GeckoSession, success: Boolean) {
                loaded = true
            }
        }
        session.contentDelegate = object : GeckoSession.ContentDelegate {
            override fun onCrash(session: GeckoSession) {
                failed = true
            }

            override fun onKill(session: GeckoSession) {
                failed = true
            }
        }
    }

    companion object {
        private val live = mutableListOf<HiddenPage>()

        /** Whether [pageUrl] is a page read out of sight: its requests are not the Browser tab's. */
        fun owns(pageUrl: String): Boolean = live.any { it.url == pageUrl }
    }
}
