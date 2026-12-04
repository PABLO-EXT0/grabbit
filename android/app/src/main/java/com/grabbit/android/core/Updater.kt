package com.grabbit.android.core

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** Why there is no update; the installed app is as it was. */
class UpdateException(message: String, cause: Throwable? = null) : Exception(message, cause)

data class Release(val version: String, val assets: Map<String, String>)

/**
 * Finds and downloads the app's APK in the latest GitHub release, with the rules of
 * grabbit/core/update.py. Calls block: use them off the main thread.
 */
class Updater(
    private val url: String,
    private val httpsOnly: Boolean = true,
    private val maxSize: Long = 1L shl 30 // far above any release
) {
    // Its own client: no cookies, and never redirected from HTTPS to plain HTTP.
    private val http = OkHttpClient.Builder()
        .followSslRedirects(false)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    /** The latest release if it is newer than [current], else null. */
    fun check(current: String): Release? = guard("Could not check for updates") {
        get(url).use { response ->
            if (response.code == 404) return@guard null // nothing released yet
            val latest = JSONObject(response.require().body!!.string())
            val tag = latest.getString("tag_name")
            val list = latest.getJSONArray("assets")
            val assets = (0 until list.length()).map { list.getJSONObject(it) }
                .associate { it.getString("name") to it.getString("browser_download_url") }
            Release(tag.removePrefix("v"), assets).takeIf { newer(tag, current) }
        }
    }

    /** Downloads the APK into [folder]; it is kept only if SHA256SUMS matches. */
    fun fetch(release: Release, folder: File, report: (done: Long, total: Long) -> Unit = { _, _ -> }): File {
        val missing = listOf(SUMS, ASSET).filter { it !in release.assets }
        if (missing.isNotEmpty()) {
            throw UpdateException("Release ${release.version} has no ${missing.joinToString(" or ")}.")
        }
        val target = File(folder, ASSET)
        var verified = false
        try {
            guard("The download failed") {
                val sums = get(release.assets.getValue(SUMS)).use { it.require().body!!.string() }
                val wanted = SUM_LINE.findAll(sums).firstOrNull { it.groupValues[2] == ASSET }?.groupValues?.get(1)
                    ?: throw UpdateException("$SUMS does not list $ASSET.")
                val digest = MessageDigest.getInstance("SHA-256")
                folder.mkdirs()
                get(release.assets.getValue(ASSET)).use { response ->
                    val body = response.require().body!!
                    val total = body.contentLength().coerceAtLeast(0)
                    var done = 0L
                    target.outputStream().use { out ->
                        val input = body.byteStream()
                        val buffer = ByteArray(64 * 1024)
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            done += count
                            if (done > maxSize) throw UpdateException("$ASSET is implausibly large.")
                            digest.update(buffer, 0, count)
                            out.write(buffer, 0, count)
                            report(done, total)
                        }
                    }
                }
                val actual = digest.digest().joinToString("") { "%02x".format(it) }
                if (!actual.equals(wanted, ignoreCase = true)) {
                    throw UpdateException("$ASSET does not match $SUMS: it is damaged or not the original.")
                }
            }
            verified = true
            return target
        } finally {
            if (!verified) target.delete()
        }
    }

    private fun get(address: String): Response {
        val parsed = address.toHttpUrlOrNull()
        if (parsed == null || (httpsOnly && !parsed.isHttps)) {
            throw UpdateException("Refusing an update that is not over HTTPS.")
        }
        // Says nothing about the user.
        return http.newCall(Request.Builder().url(parsed).header("User-Agent", "Grabbit").build()).execute()
    }

    private fun Response.require(): Response =
        if (isSuccessful) this else throw UpdateException("The server answered $code.")

    private inline fun <T> guard(what: String, block: () -> T): T = try {
        block()
    } catch (e: UpdateException) {
        throw e
    } catch (e: Exception) {
        throw UpdateException("$what: ${e.message ?: e::class.simpleName}", e)
    }

    companion object {
        const val ASSET = "Grabbit-android-arm64.apk"
        const val SUMS = "SHA256SUMS"
        private val SUM_LINE = Regex("""(?m)^([0-9a-fA-F]{64}) [ *](.+?)\r?$""")
        private val VERSION = Regex("""v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})""")

        /** Only a plain, higher version counts: never a downgrade, never a pre-release. */
        fun newer(candidate: String, current: String): Boolean {
            fun parts(version: String) = VERSION.matchEntire(version)?.groupValues?.drop(1)?.map { it.toInt() }
            val a = parts(candidate) ?: return false
            val b = parts(current) ?: return false
            val i = a.indices.firstOrNull { a[it] != b[it] } ?: return false
            return a[i] > b[i]
        }
    }
}
