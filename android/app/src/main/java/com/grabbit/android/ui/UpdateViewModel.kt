package com.grabbit.android.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.grabbit.android.BuildConfig
import com.grabbit.android.GrabbitApp
import com.grabbit.android.core.Release
import com.grabbit.android.core.UpdateException
import com.grabbit.android.core.Updater
import com.grabbit.android.service.InstallReceiver
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

data class UpdateState(
    val release: Release? = null,
    val status: String? = null,
    val busy: Boolean = false,
    val prompt: Boolean = false
)

class UpdateViewModel(application: Application) : AndroidViewModel(application) {
    private val updater = Updater(
        BuildConfig.UPDATE_URL,
        // Only a debug build pointed at a server on this device (adb reverse) may use HTTP.
        httpsOnly = !(BuildConfig.DEBUG && BuildConfig.UPDATE_URL.startsWith("http://127.0.0.1:"))
    )
    private val folder = File(application.cacheDir, "update")

    private val _state = MutableStateFlow(UpdateState())
    val state = _state.asStateFlow()

    init {
        viewModelScope.launch {
            if (BuildConfig.UPDATES_ENABLED &&
                (getApplication<Application>() as GrabbitApp).settingsRepository.settings.first().checkUpdates
            ) {
                check(manual = false)
            }
        }
    }

    /** At startup only a newer version is worth a word; a manual check always answers. */
    fun check(manual: Boolean = true) {
        if (!BuildConfig.UPDATES_ENABLED || _state.value.busy) return
        _state.value = UpdateState(busy = true, status = if (manual) "Checking…" else null)
        viewModelScope.launch {
            _state.value = try {
                val release = withContext(Dispatchers.IO) { updater.check(BuildConfig.VERSION_NAME) }
                UpdateState(
                    release = release,
                    status = release?.let { "Grabbit ${it.version} is available." }
                        ?: "Grabbit is up to date.".takeIf { manual },
                    prompt = release != null && !manual
                )
            } catch (e: UpdateException) {
                UpdateState(status = e.message.takeIf { manual })
            }
        }
    }

    fun install() {
        val release = _state.value.release ?: return
        if (!BuildConfig.UPDATES_ENABLED) return
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, prompt = false, status = "Downloading…") }
        viewModelScope.launch {
            val status = installStatus {
                withContext(Dispatchers.IO) {
                    folder.deleteRecursively()
                    var shown = -1L
                    val apk = updater.fetch(release, folder) { done, total ->
                        val percent = if (total > 0) done * 100 / total else -1L
                        if (percent != shown) {
                            shown = percent
                            _state.update { it.copy(status = "Downloading… $percent%") }
                        }
                    }
                    InstallReceiver.install(getApplication(), apk, release.version)
                    folder.deleteRecursively() // the installer has its own copy
                }
            }
            _state.update { it.copy(busy = false, status = status) }
        }
    }

    fun dismiss() = _state.update { it.copy(prompt = false) }
}

/** Runs an update install and says how it went. The installer also throws runtime errors, which must not crash. */
internal suspend fun installStatus(install: suspend () -> Unit): String? = try {
    install()
    "Confirm the installation to finish."
} catch (e: CancellationException) {
    throw e
} catch (e: UpdateException) {
    e.message
} catch (e: Exception) {
    "The update failed: ${e.message ?: e.javaClass.simpleName}"
}
