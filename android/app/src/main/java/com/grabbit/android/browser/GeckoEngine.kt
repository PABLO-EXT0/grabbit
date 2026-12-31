package com.grabbit.android.browser

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.grabbit.android.BuildConfig
import com.grabbit.android.core.Torrents
import com.grabbit.android.core.BrowserCookies
import com.grabbit.android.core.BrowserDiagnostics
import com.grabbit.android.core.BrowserOptions
import com.grabbit.android.core.BrowserUa
import com.grabbit.android.core.ExtensionMessage
import com.grabbit.android.core.HeldElement
import com.grabbit.android.core.PageFile
import com.grabbit.android.core.PageLinks
import com.grabbit.android.core.KvsDiagnostics
import com.grabbit.android.core.NavDecision
import com.grabbit.android.core.NavigationPolicy
import com.grabbit.android.core.PageCalls
import com.grabbit.android.core.PageMediaLog
import com.grabbit.android.core.PageVideos
import com.grabbit.android.core.Revivals
import com.grabbit.android.core.TabInfo
import com.grabbit.android.core.TabList
import com.grabbit.android.engine.BrowserHandle
import com.grabbit.android.engine.Followed
import com.grabbit.android.engine.InBrowserDownloader
import java.util.concurrent.Executors
import kotlin.coroutines.resume
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.mozilla.geckoview.AllowOrDeny
import org.mozilla.geckoview.GeckoResult
import org.mozilla.geckoview.GeckoRuntime
import org.mozilla.geckoview.GeckoRuntimeSettings
import org.mozilla.geckoview.GeckoSession
import org.mozilla.geckoview.GeckoSessionSettings
import org.mozilla.geckoview.GeckoWebExecutor
import org.mozilla.geckoview.StorageController
import org.mozilla.geckoview.WebExtension
import org.mozilla.geckoview.WebRequest
import org.mozilla.geckoview.WebRequestError
import org.mozilla.geckoview.WebResponse

/** What the Browser screen does with things the pages report. Called on the main thread. */
interface BrowserEvents {
    fun onVisit(url: String, title: String)
    fun onMedia(media: ExtensionMessage.Media, userAgent: String?)
    fun onTap(tap: ExtensionMessage.Tap, pageUrl: String, pageTitle: String, userAgent: String?)

    /** Videos the page's own scripts found (kvs_page.js), in tab [tab]. */
    fun onKvs(tab: Long, json: String, pageUrl: String, pageTitle: String, userAgent: String?)

    /** A link in tab [tab] led to a file; [pageUrl] is the page it was on. */
    fun onFile(tab: Long, file: PageFile, pageUrl: String?, userAgent: String?)

    /** Whether a real tap just led to a file in tab [tab]; one tap answers once. */
    fun tappedForFile(tab: Long): Boolean

    /** A page started loading in tab [tab]. */
    fun onPageStart(tab: Long)
}

/**
 * The one GeckoView runtime and everything that lives as long as the process: the tabs and their
 * sessions, the built-in video finder extension and the user's own add-ons. Main thread only.
 * Holds no Activity: what needs the screen is state the screen reads.
 */
object GeckoEngine {
    private const val BUILT_IN = "resource://android/assets/extensions/grabbit/"
    private const val BUILT_IN_ID = "videos@grabbit.android"
    internal const val APP = "grabbit"

    val diagnostics = BrowserDiagnostics()

    /** Media requests per page, for the Download button over a video. */
    val pageMedia = PageMediaLog()

    val kvsDiagnostics = KvsDiagnostics()

    var tabs by mutableStateOf(TabList())
        private set

    /** The tab showing a video full screen, or null. */
    var fullscreenTab by mutableStateOf<Long?>(null)
        private set

    /** A question from a page or from installing an add-on, waiting for the user. */
    var prompt by mutableStateOf<BrowserPrompt?>(null)
        internal set

    /** What a finger is held on, while its menu is open. */
    var held by mutableStateOf<HeldElement?>(null)

    var events: BrowserEvents? = null
    /** A magnet link or a .torrent file's content, met in the browser. */
    var onTorrent: ((magnet: String?, data: ByteArray?) -> Unit)? = null

    /** Tabs whose page draws its own download buttons, and which ("video listing"): the app adds none of its own. */
    var pageButtons by mutableStateOf<Map<Long, String>>(emptyMap())
        private set

    /** The page each tab is showing (not one it is still asked to load). */
    private val shownUrls = HashMap<Long, String>()

    /** Tabs a page opened that have shown nothing yet, and the tab they came from. */
    private val openers = HashMap<Long, Long>()

    /** Tabs loading an address the user chose, until it shows. */
    private val chosen = HashSet<Long>()

    private lateinit var appContext: Context
    private var runtime: GeckoRuntime? = null
    internal var finder: WebExtension? = null
        private set
    private var finderSettled = false
    /** Cookies of the old WebView browser on their way in; no page loads until they arrive. */
    private var oldCookies = emptyList<org.json.JSONObject>()
    private var cookiesSettled = true
    private val revivals = Revivals()
    /** Background tabs whose page process is gone; each is loaded again when it is looked at. */
    private val dead = HashSet<Long>()
    private val waiting = mutableListOf<() -> Unit>()
    private val sessions = HashMap<Long, GeckoSession>()
    private val userAgents = HashMap<Long, String>()
    private val main = Handler(Looper.getMainLooper())

    /** The connected page of each tab. */
    private val pages = HashMap<Long, GeckoPage>()

    /** The download code's messages in order, off the main thread: chunks are decoded and written to disk. */
    private val downloads = Executors.newSingleThreadExecutor()

    lateinit var addOns: AddOns
        private set

    fun runtime(context: Context): GeckoRuntime {
        runtime?.let { return it }
        appContext = context.applicationContext
        val created = GeckoRuntime.create(
            appContext,
            GeckoRuntimeSettings.Builder()
                // Lets addons.mozilla.org install an add-on from its own button.
                .extensionsWebAPIEnabled(true)
                .extensionsProcessEnabled(true)
                // chrome://inspect from a PC; never in a shipped build: the pages are signed in.
                .remoteDebuggingEnabled(BuildConfig.DEBUG)
                .consoleOutput(BuildConfig.DEBUG)
                .preferredColorScheme(colorScheme())
                .build()
        )
        runtime = created
        addOns = AddOns(this, created)
        diagnostics.log("gecko", "runtime created")
        oldCookies = OldWebViewData.pendingCookies(appContext)
        if (oldCookies.isNotEmpty()) {
            cookiesSettled = false
            // Never leave the browser waiting; what did not arrive is tried again at the next start.
            main.postDelayed({ cookiesArrived() }, COOKIE_WAIT_MS)
        }
        installFinder(created).accept(
            { extension -> extension?.let(::attachFinder); finderReady() },
            { error ->
                diagnostics.log("gecko", "video finder failed: ${error?.message}")
                toast("Video finder failed to start: ${error?.message}")
                finderReady()
            }
        )
        return created
    }

    /**
     * ensureBuiltIn keeps the installed copy while the manifest's version is the same, so after an app
     * update the built-in extension is installed again to get the new scripts.
     */
    private fun installFinder(runtime: GeckoRuntime): GeckoResult<WebExtension> {
        val prefs = appContext.getSharedPreferences("browser_engine", Context.MODE_PRIVATE)
        val controller = runtime.webExtensionController
        if (prefs.getInt("finder_of", 0) == BuildConfig.VERSION_CODE) {
            return controller.ensureBuiltIn(BUILT_IN, BUILT_IN_ID)
        }
        return controller.installBuiltIn(BUILT_IN).then { extension ->
            prefs.edit().putInt("finder_of", BuildConfig.VERSION_CODE).apply()
            GeckoResult.fromValue(extension)
        }
    }

    // --- tabs -------------------------------------------------------------------------------------

    fun session(id: Long): GeckoSession? = sessions[id]

    /** The connected page in the tab on screen, or null while it loads. */
    val activePage: BrowserHandle? get() = pages[tabs.activeId]?.takeIf { it.alive }

    val activeSession: GeckoSession? get() = sessions[tabs.activeId]

    fun tabOf(session: GeckoSession?): Long? = sessions.entries.firstOrNull { it.value === session }?.key

    /** Opens a tab and loads [url] once the video finder is in place, so no first request is missed. */
    fun newTab(url: String, select: Boolean = true, opener: Long? = null): Long {
        val (id, session) = addTab(url, select)
        if (opener != null) openers[id] = opener
        session.open(checkNotNull(runtime))
        whenReady { if (sessions[id] === session) load(id, url) }
        return id
    }

    /** A tab GeckoView opens and loads itself (window.open, an add-on's tabs.create). */
    internal fun adoptTab(url: String, opener: Long? = null): GeckoSession {
        val (id, session) = addTab(url, select = false)
        if (opener != null) openers[id] = opener
        main.post { select(id) }
        return session
    }

    private fun addTab(url: String, select: Boolean): Pair<Long, GeckoSession> {
        val previous = tabs.activeId
        tabs = tabs.open(url, select)
        val id = tabs.tabs.last().id
        val session = GeckoSession(sessionSettings())
        sessions[id] = session
        wire(id, session)
        if (tabs.activeId == id) activeChanged(previous, id)
        return id to session
    }

    fun select(id: Long) {
        if (!tabs.has(id) || tabs.activeId == id) return
        val previous = tabs.activeId
        tabs = tabs.select(id)
        activeChanged(previous, id)
    }

    fun close(id: Long) {
        if (!tabs.has(id)) return
        val wasActive = tabs.activeId
        tabs = tabs.close(id)
        val session = sessions.remove(id)
        userAgents.remove(id)
        shownUrls.remove(id)
        pageButtons = pageButtons - id
        openers.remove(id)
        revivals.forget(id)
        dead.remove(id)
        chosen.remove(id)
        session?.let(::dropPromptOf)
        pages.remove(id)?.gone()
        if (fullscreenTab == id) fullscreenTab = null
        addOns.forget(id)
        // The view lets go of the session before it is closed.
        session?.let { main.postDelayed({ if (it.isOpen) it.close() }, 500) }
        if (tabs.tabs.isEmpty()) newTab(BLANK) else if (tabs.activeId != wasActive) activeChanged(wasActive, tabs.activeId)
    }

    private fun activeChanged(from: Long, to: Long) {
        val controller = runtime?.webExtensionController ?: return
        sessions[from]?.let { controller.setTabActive(it, false) }
        fullscreenTab?.let { sessions[it]?.exitFullScreen() }
        if (dead.remove(to)) sessions[to]?.let { reload(to, it) }
        main.post { sessions[to]?.takeIf { it.isOpen }?.let { controller.setTabActive(it, true) } }
    }

    fun load(id: Long, url: String) {
        tabs = tabs.update(id) { it.copy(url = url, title = "") }
        chosen.add(id)
        sessions[id]?.loadUri(url)
    }

    internal fun sessionSettings(): GeckoSessionSettings {
        val desktop = BrowserOptions.desktopSite
        return GeckoSessionSettings.Builder()
            .userAgentMode(if (desktop) GeckoSessionSettings.USER_AGENT_MODE_DESKTOP else GeckoSessionSettings.USER_AGENT_MODE_MOBILE)
            .viewportMode(if (desktop) GeckoSessionSettings.VIEWPORT_MODE_DESKTOP else GeckoSessionSettings.VIEWPORT_MODE_MOBILE)
            .build()
    }

    /** Applies the page switches to every tab and reloads the one on screen. */
    fun settingsChanged() {
        runtime?.settings?.preferredColorScheme = colorScheme()
        val desktop = BrowserOptions.desktopSite
        sessions.values.forEach {
            it.settings.userAgentMode =
                if (desktop) GeckoSessionSettings.USER_AGENT_MODE_DESKTOP else GeckoSessionSettings.USER_AGENT_MODE_MOBILE
            it.settings.viewportMode =
                if (desktop) GeckoSessionSettings.VIEWPORT_MODE_DESKTOP else GeckoSessionSettings.VIEWPORT_MODE_MOBILE
        }
        userAgents.clear()
        activeSession?.reload()
    }

    private fun colorScheme(): Int =
        if (BrowserOptions.darkPageTheme) GeckoRuntimeSettings.COLOR_SCHEME_DARK else GeckoRuntimeSettings.COLOR_SCHEME_LIGHT

    /** The User-Agent the tab on screen sends, or null until its first page has started. */
    fun userAgent(): String? = userAgents[tabs.activeId]

    /** Signs out of everything: cookies, site data, caches and the tabs. Add-ons and their settings stay. */
    fun clearData() {
        val runtime = runtime ?: return
        val old = tabs.tabs.map { it.id }
        newTab(BLANK)
        old.forEach(::close)
        pageMedia.clear()
        runtime.storageController.clearData(
            StorageController.ClearFlags.COOKIES or StorageController.ClearFlags.ALL_CACHES or
                StorageController.ClearFlags.AUTH_SESSIONS or StorageController.ClearFlags.PERMISSIONS or
                StorageController.ClearFlags.DOM_STORAGES
        )
        BrowserCookies.clear()
        oldCookies = emptyList()
        OldWebViewData.delete(appContext)
    }

    // --- the built-in video finder ----------------------------------------------------------------

    private fun finderReady() {
        finderSettled = true
        if (cookiesSettled) {
            waiting.toList().forEach { it() }
            waiting.clear()
        }
        addOns.refresh()
    }

    internal fun started(): GeckoRuntime = checkNotNull(runtime)

    internal fun whenReady(action: () -> Unit) {
        if (finderSettled && cookiesSettled) action() else waiting += action
    }

    private fun cookiesArrived() {
        if (cookiesSettled) return
        cookiesSettled = true
        if (finderSettled) finderReady()
    }

    private fun attachFinder(extension: WebExtension) {
        finder = extension
        extension.setMessageDelegate(background, APP)
        sessions.values.forEach { it.webExtensionController.setMessageDelegate(extension, content, APP) }
    }

    private val port = object : WebExtension.PortDelegate {
        override fun onPortMessage(message: Any, port: WebExtension.Port) {
            when (val parsed = ExtensionMessage.parse(message)) {
                is ExtensionMessage.Media -> {
                    pageMedia.record(parsed.pageUrl, parsed.url)
                    InBrowserDownloader.onRequestSeen(parsed.url)
                    // The User-Agent the browser really sent with this request.
                    parsed.header("User-Agent")?.let { BrowserUa.seen = it }
                    if (!HiddenPage.owns(parsed.pageUrl)) events?.onMedia(parsed, parsed.header("User-Agent"))
                }
                is ExtensionMessage.Request -> InBrowserDownloader.onRequestSeen(parsed.url)
                is ExtensionMessage.AllCookies -> BrowserCookies.replace(parsed.cookies)
                is ExtensionMessage.CookieChange ->
                    if (parsed.removed) BrowserCookies.remove(parsed.cookie) else BrowserCookies.put(parsed.cookie)
                is ExtensionMessage.CookiesImported -> {
                    diagnostics.log("gecko", "old sign-ins moved=${parsed.count} failed=${parsed.failed}")
                    oldCookies = emptyList()
                    OldWebViewData.done(appContext)
                    cookiesArrived()
                }
                else -> Unit
            }
        }
    }

    private val background = object : WebExtension.MessageDelegate {
        override fun onConnect(connected: WebExtension.Port) {
            connected.setDelegate(port)
            if (oldCookies.isNotEmpty()) {
                connected.postMessage(
                    org.json.JSONObject().put("type", "importCookies").put("cookies", org.json.JSONArray(oldCookies))
                )
            }
        }
    }

    /** One page's connection: what the app asks of it, and what its download code reports. */
    private class GeckoPage(
        private val tab: Long,
        private val session: GeckoSession,
        private val port: WebExtension.Port
    ) : BrowserHandle, WebExtension.PortDelegate {
        private val calls = PageCalls { message -> main.post { if (alive) runCatching { port.postMessage(message) } } }

        @Volatile override var alive = true
            private set

        override fun topUrl(): String? = tabs.tabs.firstOrNull { it.id == tab }?.url

        override suspend fun call(fn: String, vararg args: Any?): Any? = if (alive) calls.call(fn, args) else null

        override suspend fun follow(url: String, referer: String, userAgent: String?): Followed? {
            val runtime = runtime ?: return null
            // GeckoResult needs a thread with a Looper.
            return withTimeoutOrNull(FOLLOW_TIMEOUT_MS) {
                withContext(Dispatchers.Main) {
                    suspendCancellableCoroutine { done ->
                        val request = WebRequest.Builder(url).referrer(referer).addHeader("Range", "bytes=0-0")
                        userAgent?.let { request.header("User-Agent", it) }
                        GeckoWebExecutor(runtime).fetch(request.build()).accept(
                            { response ->
                                runCatching { response?.body?.close() }
                                val retry = response?.headers?.entries?.firstOrNull { it.key.equals("retry-after", true) }?.value
                                if (done.isActive) done.resume(response?.let { Followed(it.statusCode, it.uri, retry) })
                            },
                            { error ->
                                diagnostics.log("dl", "follow failed: ${error?.message}")
                                if (done.isActive) done.resume(null)
                            }
                        )
                    }
                }
            }
        }

        override fun keepRunning() {
            main.post { if (alive && session.isOpen) session.setActive(true) }
        }

        fun gone() {
            alive = false
            calls.close()
            InBrowserDownloader.unregister(this)
        }

        override fun onPortMessage(message: Any, port: WebExtension.Port) {
            when (val parsed = ExtensionMessage.parse(message)) {
                is ExtensionMessage.Answer -> calls.answer(parsed.id, parsed.value)
                is ExtensionMessage.Download -> downloads.execute {
                    runCatching {
                        InBrowserDownloader.onPageMessage(parsed.body) { id, value ->
                            val reply = org.json.JSONObject().put("type", "reply").put("id", id).put("value", value)
                            main.post { if (alive) runCatching { port.postMessage(reply) } }
                        }
                    }.onFailure { diagnostics.log("dl", "page message failed: ${it.message}") }
                }
                else -> Unit
            }
        }

        override fun onDisconnect(port: WebExtension.Port) = gone()
    }

    /** Messages from the content script of one tab. */
    private val content = object : WebExtension.MessageDelegate {
        override fun onConnect(connected: WebExtension.Port) {
            val sender = connected.sender
            val session = sender.session ?: return
            val id = tabOf(session) ?: return
            if (!sender.isTopLevel) return
            pages.remove(id)?.gone()
            val page = GeckoPage(id, session, connected)
            pages[id] = page
            connected.setDelegate(page)
            InBrowserDownloader.register(page)
        }

        override fun onMessage(nativeApp: String, message: Any, sender: WebExtension.MessageSender): GeckoResult<Any>? {
            val id = tabOf(sender.session) ?: return null
            when (val parsed = ExtensionMessage.parse(message)) {
                is ExtensionMessage.Hello ->
                    return GeckoResult.fromValue(org.json.JSONObject().put("videoButtons", BrowserOptions.videoButtons))
                is ExtensionMessage.Tap -> {
                    // Only the page on screen can have been tapped.
                    if (id != tabs.activeId || !sender.isTopLevel) return null
                    val tab = tabs.active ?: return null
                    events?.onTap(parsed, tab.url, tab.title, userAgent())
                }
                is ExtensionMessage.Kvs -> {
                    if (!sender.isTopLevel) return null
                    val tab = tabs.tabs.firstOrNull { it.id == id } ?: return null
                    events?.onKvs(id, parsed.json, tab.url, tab.title, userAgents[id])
                }
                is ExtensionMessage.KvsState -> {
                    if (sender.isTopLevel) PageVideos.buttons(parsed.json)?.let {
                        pageButtons = if (it.isEmpty()) pageButtons - id else pageButtons + (id to it)
                    }
                    if (id == tabs.activeId) kvsDiagnostics.updatePage(parsed.json)
                }
                is ExtensionMessage.Report -> diagnostics.log("videobtn", "js: ${parsed.text}")
                else -> Unit
            }
            return null
        }
    }

    // --- one tab's session ------------------------------------------------------------------------

    private fun update(id: Long, change: (TabInfo) -> TabInfo) {
        tabs = tabs.update(id, change)
    }

    private fun wire(id: Long, session: GeckoSession) {
        finder?.let { session.webExtensionController.setMessageDelegate(it, content, APP) }
        addOns.wire(id, session)
        session.promptDelegate = PagePrompts
        session.permissionDelegate = PagePermissions

        session.navigationDelegate = object : GeckoSession.NavigationDelegate {
            override fun onLocationChange(
                session: GeckoSession,
                url: String?,
                perms: List<GeckoSession.PermissionDelegate.ContentPermission>,
                hasUserGesture: Boolean
            ) {
                if (url == null || url == BLANK) return
                diagnostics.log("nav", "location $url")
                update(id) { it.copy(url = url) }
                shownUrls[id] = url
                chosen.remove(id)
                openers.remove(id)
                if (NavigationPolicy.isWebUrl(url)) events?.onVisit(url, "")
            }

            override fun onCanGoBack(session: GeckoSession, canGoBack: Boolean) = update(id) { it.copy(canGoBack = canGoBack) }

            override fun onCanGoForward(session: GeckoSession, canGoForward: Boolean) =
                update(id) { it.copy(canGoForward = canGoForward) }

            override fun onLoadRequest(
                session: GeckoSession,
                request: GeckoSession.NavigationDelegate.LoadRequest
            ): GeckoResult<AllowOrDeny>? {
                // An add-on's own pages.
                if (request.uri.startsWith("moz-extension:")) return GeckoResult.allow()
                if (request.uri.startsWith("magnet:", ignoreCase = true)) {
                    // A page must not start this by itself.
                    if (request.hasUserGesture || request.isRedirect) onTorrent?.invoke(request.uri, null)
                    return GeckoResult.deny()
                }
                return when (val decision = NavigationPolicy.decide(request.uri)) {
                    NavDecision.Allow -> GeckoResult.allow()
                    NavDecision.Block -> GeckoResult.deny()
                    is NavDecision.Redirect -> {
                        main.post { session.loadUri(decision.url) }
                        GeckoResult.deny()
                    }
                }
            }

            override fun onNewSession(session: GeckoSession, uri: String): GeckoResult<GeckoSession> =
                GeckoResult.fromValue(adoptTab(uri, id))

            override fun onLoadError(session: GeckoSession, uri: String?, error: WebRequestError): GeckoResult<String> {
                diagnostics.log("page", "error ${error.code} $uri")
                return GeckoResult.fromValue(errorPage(uri.orEmpty()))
            }
        }

        session.contentDelegate = object : GeckoSession.ContentDelegate {
            override fun onTitleChange(session: GeckoSession, title: String?) {
                if (title.isNullOrBlank()) return
                update(id) { it.copy(title = title) }
                val url = tabs.tabs.firstOrNull { it.id == id }?.url.orEmpty()
                if (NavigationPolicy.isWebUrl(url)) events?.onVisit(url, title)
            }

            override fun onCloseRequest(session: GeckoSession) = close(id)

            override fun onFullScreen(session: GeckoSession, fullScreen: Boolean) {
                fullscreenTab = if (fullScreen) id else null
            }

            override fun onExternalResponse(session: GeckoSession, response: WebResponse) {
                fun header(name: String) = response.headers.entries.firstOrNull { it.key.equals(name, true) }?.value
                val kind = header("content-type").orEmpty().substringBefore(';').trim()
                val torrent = onTorrent
                if (torrent != null && (kind.equals(Torrents.MIME, ignoreCase = true) ||
                        PageLinks.fileName(response.uri, header("content-disposition")).endsWith(".torrent", ignoreCase = true))
                ) {
                    val body = response.body ?: return
                    // The page's own request is the one that has the file, so it is read here.
                    Thread {
                        val data = runCatching { body.use { Torrents.readCapped(it) } }.getOrNull()
                        main.post { if (data != null) torrent(null, data) else toast("That .torrent file can't be read.") }
                    }.start()
                    return
                }
                // The queue fetches the address itself, with the same cookies, so this copy is dropped.
                runCatching { response.body?.close() }
                external(id, response.uri, header("content-type").orEmpty(), header("content-disposition"))
            }

            override fun onContextMenu(
                session: GeckoSession,
                screenX: Int,
                screenY: Int,
                element: GeckoSession.ContentDelegate.ContextElement
            ) {
                val kind = when (element.type) {
                    GeckoSession.ContentDelegate.ContextElement.TYPE_IMAGE -> "image"
                    GeckoSession.ContentDelegate.ContextElement.TYPE_VIDEO -> "video"
                    GeckoSession.ContentDelegate.ContextElement.TYPE_AUDIO -> "audio"
                    else -> "media"
                }
                val found = HeldElement(element.linkUri, element.srcUri, kind)
                if (id == tabs.activeId && PageLinks.actions(found).isNotEmpty()) held = found
            }

            override fun onCrash(session: GeckoSession) = revive(id, session, "crashed")

            override fun onKill(session: GeckoSession) = revive(id, session, "was stopped by Android")
        }

        session.progressDelegate = object : GeckoSession.ProgressDelegate {
            override fun onPageStart(session: GeckoSession, url: String) {
                diagnostics.log("page", "started $url")
                pageButtons = pageButtons - id
                events?.onPageStart(id)
                session.userAgent.accept { agent ->
                    agent?.let {
                        userAgents[id] = it
                        BrowserUa.seen = it
                    }
                }
                update(id) { it.copy(progress = 5) }
            }

            override fun onProgressChange(session: GeckoSession, progress: Int) = update(id) { it.copy(progress = progress) }

            override fun onPageStop(session: GeckoSession, success: Boolean) {
                diagnostics.log("page", "stopped success=$success")
                update(id) { it.copy(progress = 100) }
            }
        }
    }

    private fun external(id: Long, url: String, type: String, disposition: String?) {
        val opener = openers[id]
        val source = opener ?: id
        val pageUrl = shownUrls[source]
        val agent = userAgents[id] ?: userAgents[source] ?: BrowserUa.current()
        // The tab goes back to what it shows: the file's address was never a page.
        update(id) { it.copy(url = shownUrls[id] ?: BLANK, progress = 100) }
        // A link that opened a tab of its own only to hand over a file leaves no tab behind.
        if (opener != null) {
            main.post {
                if (tabs.activeId == id) select(opener)
                close(id)
            }
        }
        when {
            // A page must not raise the install question by itself: a tap or the user's own address does.
            PageLinks.isAddOn(url, type) ->
                if (chosen.remove(id) || events?.tappedForFile(source) == true) addOns.install(url)
                else diagnostics.log("addons", "ignored: no tap led to $url")
            NavigationPolicy.isWebUrl(url) ->
                events?.onFile(source, PageFile(url, PageLinks.fileName(url, disposition)), pageUrl, agent)
            else -> toast("This download is made inside the page and cannot be queued.")
        }
    }

    private fun revive(id: Long, session: GeckoSession, what: String) {
        diagnostics.log("gecko", "tab $what")
        if (sessions[id] !== session) return
        dropPromptOf(session)
        pages.remove(id)?.gone()
        if (fullscreenTab == id) fullscreenTab = null
        // Android stops background pages to free memory; loading them all again at once would undo that.
        if (tabs.activeId != id) {
            dead.add(id)
            return
        }
        main.post { if (sessions[id] === session) reload(id, session) }
    }

    private fun reload(id: Long, session: GeckoSession) {
        val runtime = runtime ?: return
        val url = tabs.tabs.firstOrNull { it.id == id }?.url.orEmpty().ifBlank { BLANK }
        if (!session.isOpen) session.open(runtime)
        if (revivals.allow(id, android.os.SystemClock.elapsedRealtime())) {
            session.loadUri(url)
        } else {
            update(id) { it.copy(progress = 100) }
            session.loadUri(errorPage(url))
        }
        if (tabs.activeId == id) runtime.webExtensionController.setTabActive(session, true)
    }

    private fun errorPage(url: String): String {
        val safe = android.text.Html.escapeHtml(url)
        val page = "<meta name=viewport content='width=device-width'><body style='font-family:sans-serif;padding:24px'>" +
            "<h2>This page did not load</h2><p style='word-break:break-all'>$safe</p>"
        return "data:text/html;charset=utf-8," + android.net.Uri.encode(page)
    }

    internal fun toast(message: String) {
        if (::appContext.isInitialized) Toast.makeText(appContext, message, Toast.LENGTH_LONG).show()
    }

    private const val COOKIE_WAIT_MS = 8_000L
    private const val FOLLOW_TIMEOUT_MS = 20_000L

    const val BLANK = "about:blank"
}
