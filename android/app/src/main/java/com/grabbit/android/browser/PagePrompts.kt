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
        val answer: (ok: Boolean, text: String) -> Unit
    ) : BrowserPrompt()

    /** A drop-down list. */
    class Choose(
        val title: String,
        val choices: List<Choice>,
        val multiple: Boolean,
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

/** Only one question is on screen; a new one answers the one before with "no". */
internal fun ask(next: BrowserPrompt) {
    when (val old = GeckoEngine.prompt) {
        is BrowserPrompt.Page -> old.answer(false, "")
        is BrowserPrompt.Choose -> old.answer(null)
        is BrowserPrompt.AddOn -> old.answer(false)
        null -> Unit
    }
    GeckoEngine.prompt = next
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
            BrowserPrompt.Page(prompt.message.orEmpty(), canCancel = false) { _, _ -> result.complete(prompt.dismiss()) }
        }

    override fun onButtonPrompt(session: GeckoSession, prompt: PromptDelegate.ButtonPrompt) =
        question<PromptDelegate.ButtonPrompt> { result ->
            BrowserPrompt.Page(prompt.message.orEmpty()) { ok, _ ->
                val button = if (ok) PromptDelegate.ButtonPrompt.Type.POSITIVE else PromptDelegate.ButtonPrompt.Type.NEGATIVE
                result.complete(prompt.confirm(button))
            }
        }

    override fun onTextPrompt(session: GeckoSession, prompt: PromptDelegate.TextPrompt) =
        question<PromptDelegate.TextPrompt> { result ->
            BrowserPrompt.Page(prompt.message.orEmpty(), initial = prompt.defaultValue.orEmpty()) { ok, text ->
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
                prompt.type == PromptDelegate.ChoicePrompt.Type.MULTIPLE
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
