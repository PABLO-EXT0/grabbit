package com.grabbit.android.browser

import org.mozilla.geckoview.GeckoResult
import org.mozilla.geckoview.GeckoSession
import org.mozilla.geckoview.GeckoSession.PermissionDelegate
import org.mozilla.geckoview.GeckoSession.PromptDelegate
import org.mozilla.geckoview.WebExtension
import com.grabbit.android.core.BrowserOptions

/** A question waiting for the user. Every one must be answered, or the page waits for ever. */
sealed class BrowserPrompt {
    /** A message, a yes/no, or a line of text a page asked for. */
    class Page(
        val message: String,
        val initial: String? = null,
        val canCancel: Boolean = true,
        /** The page that asked; its question goes away with it. */
        val owner: GeckoSession? = null,
        val answer: (ok: Boolean, text: String) -> Unit
    ) : BrowserPrompt()

    /** A drop-down list. */
    class Choose(
        val title: String,
        val choices: List<Choice>,
        val multiple: Boolean,
        val owner: GeckoSession? = null,
        val answer: (List<String>?) -> Unit
    ) : BrowserPrompt()

    class Choice(val id: String, val label: String, val selected: Boolean, val enabled: Boolean)

    /** An add-on asks to be installed, or for more permissions. */
    class AddOn(
        val extension: WebExtension,
        val permissions: List<String>,
        val origins: List<String>,
        val data: List<String>,
        val update: Boolean,
        val answer: (Boolean) -> Unit
    ) : BrowserPrompt()
}

/** Answers a question with "no". */
private fun BrowserPrompt.refuse() = when (this) {
    is BrowserPrompt.Page -> answer(false, "")
    is BrowserPrompt.Choose -> answer(null)
    is BrowserPrompt.AddOn -> answer(false)
}

/** A page cannot take the place of the question about an add-on; only another such question can. */
internal fun takesPlace(addOnWaiting: Boolean, nextIsAddOn: Boolean): Boolean = nextIsAddOn || !addOnWaiting

/** Only one question is on screen; the one that does not get the place is answered "no". */
internal fun ask(next: BrowserPrompt) {
    val old = GeckoEngine.prompt
    if (!takesPlace(old is BrowserPrompt.AddOn, next is BrowserPrompt.AddOn)) return next.refuse()
    old?.refuse()
    GeckoEngine.prompt = next
}

/** The page is gone: answers and removes what it was asking. */
internal fun dropPromptOf(session: GeckoSession) {
    val old = GeckoEngine.prompt
    val owner = when (old) {
        is BrowserPrompt.Page -> old.owner
        is BrowserPrompt.Choose -> old.owner
        else -> null
    }
    if (owner !== session) return
    GeckoEngine.prompt = null
    old?.refuse()
}

internal object PagePrompts : PromptDelegate {
    private fun <P : PromptDelegate.BasePrompt> question(
        build: (GeckoResult<PromptDelegate.PromptResponse>) -> BrowserPrompt
    ): GeckoResult<PromptDelegate.PromptResponse> {
        val result = GeckoResult<PromptDelegate.PromptResponse>()
        ask(build(result))
        return result
    }

    override fun onAlertPrompt(session: GeckoSession, prompt: PromptDelegate.AlertPrompt) =
        question<PromptDelegate.AlertPrompt> { result ->
            BrowserPrompt.Page(prompt.message.orEmpty(), canCancel = false, owner = session) { _, _ -> result.complete(prompt.dismiss()) }
        }

    override fun onButtonPrompt(session: GeckoSession, prompt: PromptDelegate.ButtonPrompt) =
        question<PromptDelegate.ButtonPrompt> { result ->
            BrowserPrompt.Page(prompt.message.orEmpty(), owner = session) { ok, _ ->
                val button = if (ok) PromptDelegate.ButtonPrompt.Type.POSITIVE else PromptDelegate.ButtonPrompt.Type.NEGATIVE
                result.complete(prompt.confirm(button))
            }
        }

    override fun onTextPrompt(session: GeckoSession, prompt: PromptDelegate.TextPrompt) =
        question<PromptDelegate.TextPrompt> { result ->
            BrowserPrompt.Page(prompt.message.orEmpty(), initial = prompt.defaultValue.orEmpty(), owner = session) { ok, text ->
                result.complete(if (ok) prompt.confirm(text) else prompt.dismiss())
            }
        }

    override fun onChoicePrompt(session: GeckoSession, prompt: PromptDelegate.ChoicePrompt) =
        question<PromptDelegate.ChoicePrompt> { result ->
            // Option groups are flattened into one list.
            fun flatten(list: Array<PromptDelegate.ChoicePrompt.Choice>): List<BrowserPrompt.Choice> = list.flatMap { c ->
                val inner = c.items
                if (inner != null) flatten(inner)
                else if (c.separator) emptyList()
                else listOf(BrowserPrompt.Choice(c.id, c.label, c.selected, !c.disabled))
            }
            BrowserPrompt.Choose(
                prompt.title ?: prompt.message.orEmpty(),
                flatten(prompt.choices),
                prompt.type == PromptDelegate.ChoicePrompt.Type.MULTIPLE,
                session
            ) { ids ->
                result.complete(
                    when {
                        ids == null -> prompt.dismiss()
                        prompt.type == PromptDelegate.ChoicePrompt.Type.MULTIPLE -> prompt.confirm(ids.toTypedArray())
                        else -> ids.firstOrNull()?.let { prompt.confirm(it) } ?: prompt.dismiss()
                    }
                )
            }
        }
}

/** The browser gives pages no location, camera, microphone, notifications or DRM. */
internal object PagePermissions : PermissionDelegate {
    override fun onContentPermissionRequest(
        session: GeckoSession,
        perm: PermissionDelegate.ContentPermission
    ): GeckoResult<Int> {
        val autoplay = perm.permission == PermissionDelegate.PERMISSION_AUTOPLAY_AUDIBLE ||
            perm.permission == PermissionDelegate.PERMISSION_AUTOPLAY_INAUDIBLE
        val value = if (autoplay && !BrowserOptions.autoplayNeedsTap) {
            PermissionDelegate.ContentPermission.VALUE_ALLOW
        } else PermissionDelegate.ContentPermission.VALUE_DENY
        return GeckoResult.fromValue(value)
    }

    /** For a page nobody is looking at: nothing at all, not even a video starting by itself. */
    val NoAutoplay = object : PermissionDelegate {
        override fun onContentPermissionRequest(session: GeckoSession, perm: PermissionDelegate.ContentPermission) =
            GeckoResult.fromValue(PermissionDelegate.ContentPermission.VALUE_DENY)

        override fun onAndroidPermissionsRequest(
            session: GeckoSession, permissions: Array<String>?, callback: PermissionDelegate.Callback
        ) = callback.reject()

        override fun onMediaPermissionRequest(
            session: GeckoSession, uri: String, video: Array<PermissionDelegate.MediaSource>?,
            audio: Array<PermissionDelegate.MediaSource>?, callback: PermissionDelegate.MediaCallback
        ) = callback.reject()
    }

    override fun onAndroidPermissionsRequest(
        session: GeckoSession,
        permissions: Array<String>?,
        callback: PermissionDelegate.Callback
    ) = callback.reject()

    override fun onMediaPermissionRequest(
        session: GeckoSession,
        uri: String,
        video: Array<PermissionDelegate.MediaSource>?,
        audio: Array<PermissionDelegate.MediaSource>?,
        callback: PermissionDelegate.MediaCallback
    ) = callback.reject()
}
