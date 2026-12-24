package com.grabbit.android.core

import com.grabbit.android.engine.LinkLook
import org.json.JSONObject

/**
 * The decisions behind reading a pasted link's qualities from its page, loaded out of sight: whether to
 * load it at all, whether the page is asking the user for something, and when to stop waiting.
 * Nothing here answers a check or a sign-in; the page is shown so the user can.
 */
object PageProbe {
    /** Seconds after the page has loaded in which its player may still appear. */
    const val SETTLE = 25
    /** Seconds in all without a video, not counting while the page is on screen. */
    const val PATIENCE = 90
    /** A check that passes by itself is gone within these seconds. */
    const val ASK_AFTER = 4
    /** As long as the computer app waits for an answer. */
    const val GIVE_UP = 600

    /** [LOUD]: nothing else could read the link. [QUIET]: it downloads as it is; the page only adds choices. */
    enum class Want { LOUD, QUIET }

    enum class Step { READING, ASKS, NOTHING, TIMED_OUT, FAILED }

    /** Should [url]'s page be read, given what [look] found? Links that answer for themselves are left alone. */
    fun wanted(url: String, look: LinkLook?): Want? = when {
        !NavigationPolicy.isWebUrl(url) || SniffFilter.isMediaUrl(url) -> null
        BrowserCompat.isFacebookFamilyHost(BrowserCompat.hostOf(url)) -> null // has its own way in
        look == null -> Want.LOUD
        look.bytes != null || look.qualities.isNotEmpty() -> null
        else -> Want.QUIET
    }

    private val SIGN_IN = Regex("/(login|log-in|signin|sign-in|login-required|checkpoint)(/|\\.php|$)", RegexOption.IGNORE_CASE)

    /** Cloudflare adds this script to ordinary pages too. */
    private const val EVERY_PAGE_SCRIPT = "challenge-platform/scripts/jsd"

    /** Is the page a browser check or a sign-in? [json] is bridge.js's answer to "page". */
    fun asks(url: String?, json: String?): Boolean {
        if (url != null && SIGN_IN.containsMatchIn(url.substringBefore('?').substringBefore('#'))) return true
        val page = runCatching { JSONObject(json.orEmpty()) }.getOrNull() ?: return false
        if (page.optBoolean("password") && !page.optBoolean("video")) return true
        return KvsResolver.isChallenge(403, page.optString("html").replace(EVERY_PAGE_SCRIPT, ""))
    }

    /**
     * [total] seconds since the start; [hidden] of them with the page out of sight, and [sinceLoad] of
     * those after it finished loading (null while loading); [asking] seconds in a row that [asks] was true.
     */
    fun step(total: Int, hidden: Int, sinceLoad: Int?, asking: Int, failed: Boolean): Step = when {
        failed -> Step.FAILED
        total >= GIVE_UP -> Step.TIMED_OUT
        asking >= ASK_AFTER -> Step.ASKS
        hidden >= PATIENCE || (sinceLoad != null && sinceLoad >= SETTLE) -> Step.NOTHING
        else -> Step.READING
    }

    /** One entry per height, best first, as the computer app lists them. */
    fun choices(item: KvsPage.Item): List<KvsResolver.Variant> =
        item.variants.distinctBy { it.height }.sortedByDescending { it.height ?: 0 }

    /** [item] with the one quality [chosen], its link read again ([fresh]) when the page still has it. */
    fun picked(item: KvsPage.Item, chosen: KvsResolver.Variant, fresh: KvsPage.Item?): KvsPage.Item {
        val again = fresh?.variants?.firstOrNull { it.height == chosen.height }
        return if (fresh != null && again != null) fresh.copy(variants = listOf(again)) else item.copy(variants = listOf(chosen))
    }
}
