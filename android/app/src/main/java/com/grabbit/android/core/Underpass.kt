package com.grabbit.android.core

import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.os.Bundle
import java.net.Inet4Address

/**
 * Whether Underpass is connected, so that torrents only ever run through it. Underpass answers
 * Grabbit alone, and Grabbit believes only an app signed with Underpass's certificate. The torrent
 * engine is bound to the tunnel's own address as well, so a tunnel that drops between two looks
 * still leaks nothing: without that address there is no way out.
 */
object Underpass {
    const val APP = "space.vortexmc.underpass"

    /** SHA-256 of the certificate that Underpass is signed with. */
    const val CERTIFICATE = "c2c31d96e1a6df19a58a2f07fa6a1c318102c1c4f0dd97c963acf905b68d1f76"

    sealed class State {
        /** [address] is this phone's end of the tunnel, the only place torrent traffic may leave from. */
        data class On(val address: String) : State()
        data class Off(val why: String) : State()
    }

    const val NOT_CONNECTED = "Connect Underpass"
    const val NOT_INSTALLED = "Install Underpass"
    const val OUTDATED = "Update Underpass"
    const val AROUND = "Take Grabbit out of Underpass's Exceptions, then reconnect"

    fun ask(context: Context): State {
        if (!genuine(context)) return State.Off(NOT_INSTALLED)
        val answer = try {
            context.contentResolver.call(Uri.parse("content://$APP.pause"), "connected", null, null)
        } catch (e: SecurityException) {
            return State.Off(OUTDATED)
        } catch (e: RuntimeException) {
            return State.Off(NOT_CONNECTED)
        }
        return read(answer, tunnelAddress(context))
    }

    internal fun read(answer: Bundle?, address: String?): State =
        if (answer == null) State.Off(NOT_CONNECTED)
        else judge(answer.getBoolean("connected"), answer.getBoolean("inside"), address)

    internal fun judge(connected: Boolean, inside: Boolean, address: String?): State = when {
        !connected -> State.Off(NOT_CONNECTED)
        !inside -> State.Off(AROUND)
        address == null -> State.Off(NOT_CONNECTED)
        else -> State.On(address)
    }

    private fun genuine(context: Context): Boolean {
        val certificate = CERTIFICATE.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        // Android 8 cannot check a certificate this way, and Underpass needs Android 13 anyway.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return false
        return runCatching {
            context.packageManager.hasSigningCertificate(APP, certificate, PackageManager.CERT_INPUT_SHA256)
        }.getOrDefault(false)
    }

    /** The IPv4 address of the VPN that this app's traffic goes into, or null when it goes into none. */
    private fun tunnelAddress(context: Context): String? {
        val manager = context.getSystemService(ConnectivityManager::class.java) ?: return null
        val network = manager.activeNetwork ?: return null
        if (manager.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) != true) return null
        return manager.getLinkProperties(network)?.linkAddresses
            ?.firstOrNull { it.address is Inet4Address }?.address?.hostAddress
    }
}
