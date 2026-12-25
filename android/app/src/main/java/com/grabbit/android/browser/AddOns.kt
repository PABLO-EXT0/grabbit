package com.grabbit.android.browser

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.mozilla.geckoview.AllowOrDeny
import org.mozilla.geckoview.GeckoResult
import org.mozilla.geckoview.GeckoRuntime
import org.mozilla.geckoview.GeckoSession
import org.mozilla.geckoview.WebExtension
import org.mozilla.geckoview.WebExtensionController

/** The add-ons the user installed from addons.mozilla.org: list, install, remove, popup and settings page. */
class AddOns internal constructor(private val engine: GeckoEngine, private val runtime: GeckoRuntime) {
    var installed by mutableStateOf<List<WebExtension>>(emptyList())
        private set

    /** Ids whose toolbar button has arrived, so there is a popup to open. */
    var withButton by mutableStateOf<Set<String>>(emptySet())
        private set

    /** The popup of an add-on while it is open. */
    var popup by mutableStateOf<GeckoSession?>(null)
        private set

    var busy by mutableStateOf(false)
        private set

    private val defaults = HashMap<String, WebExtension.Action>()
    private val perTab = HashMap<Pair<String, Long>, WebExtension.Action>()

    private val controller: WebExtensionController get() = runtime.webExtensionController

    init {
        controller.promptDelegate = object : WebExtensionController.PromptDelegate {
            override fun onInstallPromptRequest(
                extension: WebExtension,
                permissions: Array<String>,
                origins: Array<String>,
                dataCollectionPermissions: Array<String>
            ): GeckoResult<WebExtension.PermissionPromptResponse> {
                val result = GeckoResult<WebExtension.PermissionPromptResponse>()
                ask(
                    BrowserPrompt.AddOn(extension, permissions.toList(), origins.toList(), dataCollectionPermissions.toList(), false) {
                        result.complete(WebExtension.PermissionPromptResponse(it, false, false))
                    }
                )
                return result
            }

            override fun onUpdatePrompt(
                extension: WebExtension,
                newPermissions: Array<String>,
                newOrigins: Array<String>,
                newDataCollectionPermissions: Array<String>
            ) = askMore(extension, newPermissions, newOrigins, newDataCollectionPermissions)

            override fun onOptionalPrompt(
                extension: WebExtension,
                permissions: Array<String>,
                origins: Array<String>,
                dataCollectionPermissions: Array<String>
            ) = askMore(extension, permissions, origins, dataCollectionPermissions)
        }
        controller.setAddonManagerDelegate(object : WebExtensionController.AddonManagerDelegate {
            override fun onReady(extension: WebExtension) = refresh()
            override fun onInstalled(extension: WebExtension) {
                busy = false
                engine.toast("${extension.metaData.name ?: "Add-on"} installed")
                refresh()
            }

            override fun onUninstalled(extension: WebExtension) = refresh()
            override fun onInstallationFailed(extension: WebExtension?, installException: WebExtension.InstallException) {
                failed(installException)
            }
        })
        controller.setExtensionProcessDelegate(object : WebExtensionController.ExtensionProcessDelegate {
            override fun onDisabledProcessSpawning() = controller.enableExtensionProcessSpawning()
        })
    }

    private fun askMore(
        extension: WebExtension,
        permissions: Array<String>,
        origins: Array<String>,
        data: Array<String>
    ): GeckoResult<AllowOrDeny> {
        val result = GeckoResult<AllowOrDeny>()
        ask(
            BrowserPrompt.AddOn(extension, permissions.toList(), origins.toList(), data.toList(), true) {
                result.complete(if (it) AllowOrDeny.ALLOW else AllowOrDeny.DENY)
            }
        )
        return result
    }

    fun install(url: String) {
        if (!url.startsWith("https://")) return engine.toast("Add-ons install over https only.")
        busy = true
        engine.toast("Fetching add-on…")
        controller.install(url, WebExtensionController.INSTALLATION_METHOD_MANAGER).accept(
            { busy = false; refresh() },
            { error -> failed(error) }
        )
    }

    private fun failed(error: Throwable?) {
        busy = false
        val code = (error as? WebExtension.InstallException)?.code
        engine.diagnostics.log("addons", "install failed code=$code ${error?.message}")
        if (code != WebExtension.InstallException.ErrorCodes.ERROR_USER_CANCELED) {
            engine.toast("Could not install the add-on" + (code?.let { " (error $it)" } ?: ""))
        }
    }

    fun remove(extension: WebExtension) {
        controller.uninstall(extension).accept(
            {
                defaults.remove(extension.id)
                perTab.keys.removeAll { it.first == extension.id }
                withButton = withButton - extension.id
                refresh()
            },
            { error -> engine.toast("Could not remove it: ${error?.message}") }
        )
    }

    fun refresh() {
        controller.list().accept { all ->
            val own = all.orEmpty().filterNot { it.isBuiltIn }
            installed = own.sortedBy { it.metaData.name?.lowercase() }
            own.forEach { extension ->
                extension.setTabDelegate(tabDelegate)
                extension.setActionDelegate(actions(null))
                engine.tabs.tabs.forEach { tab -> engine.session(tab.id)?.let { wire(extension, tab.id, it) } }
            }
        }
    }

    internal fun wire(tab: Long, session: GeckoSession) {
        installed.forEach { wire(it, tab, session) }
    }

    private fun wire(extension: WebExtension, tab: Long, session: GeckoSession) {
        session.webExtensionController.setActionDelegate(extension, actions(tab))
        session.webExtensionController.setTabDelegate(extension, object : WebExtension.SessionTabDelegate {
            override fun onCloseTab(source: WebExtension?, session: GeckoSession): GeckoResult<AllowOrDeny> {
                engine.tabOf(session)?.let(engine::close)
                return GeckoResult.allow()
            }

            override fun onUpdateTab(
                extension: WebExtension,
                session: GeckoSession,
                details: WebExtension.UpdateTabDetails
            ): GeckoResult<AllowOrDeny> = GeckoResult.allow()
        })
    }

    internal fun forget(tab: Long) {
        perTab.keys.removeAll { it.second == tab }
    }

    private val tabDelegate = object : WebExtension.TabDelegate {
        override fun onNewTab(source: WebExtension, createDetails: WebExtension.CreateTabDetails): GeckoResult<GeckoSession> {
            closePopup()
            return GeckoResult.fromValue(engine.adoptTab(createDetails.url.orEmpty()))
        }

        override fun onOpenOptionsPage(source: WebExtension) {
            openSettings(source)
        }
    }

    private fun actions(tab: Long?) = object : WebExtension.ActionDelegate {
        override fun onBrowserAction(extension: WebExtension, session: GeckoSession?, action: WebExtension.Action) =
            remember(extension, action)

        override fun onPageAction(extension: WebExtension, session: GeckoSession?, action: WebExtension.Action) =
            remember(extension, action)

        private fun remember(extension: WebExtension, action: WebExtension.Action) {
            if (tab == null) defaults[extension.id] = action else perTab[extension.id to tab] = action
            withButton = withButton + extension.id
        }

        override fun onTogglePopup(extension: WebExtension, action: WebExtension.Action) = newPopup()
        override fun onOpenPopup(extension: WebExtension, action: WebExtension.Action) = newPopup()
    }

    private fun newPopup(): GeckoResult<GeckoSession> {
        closePopup()
        val session = GeckoSession()
        session.promptDelegate = PagePrompts
        session.contentDelegate = object : GeckoSession.ContentDelegate {
            override fun onCloseRequest(session: GeckoSession) = closePopup()
            // A popup whose page is gone would stay blank.
            override fun onCrash(session: GeckoSession) = closePopup()
            override fun onKill(session: GeckoSession) = closePopup()
        }
        session.open(runtime)
        popup = session
        return GeckoResult.fromValue(session)
    }

    fun closePopup() {
        val session = popup ?: return
        popup = null
        android.os.Handler(android.os.Looper.getMainLooper()).post { if (session.isOpen) session.close() }
    }

    fun openPopup(extension: WebExtension) {
        val fallback = defaults[extension.id]
        val own = perTab[extension.id to engine.tabs.activeId]
        val action = if (own != null && fallback != null) own.withDefault(fallback) else own ?: fallback
        action?.click() ?: engine.toast("This add-on has no popup.")
    }

    fun openSettings(extension: WebExtension) {
        closePopup()
        extension.metaData.optionsPageUrl?.let { engine.newTab(it) }
    }

    companion object {
        const val UBLOCK_URL = "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi"
        const val STORE_URL = "https://addons.mozilla.org/android/"
    }
}
