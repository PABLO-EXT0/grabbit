package com.grabbit.android.engine

import com.grabbit.android.core.Categories
import com.grabbit.android.core.Torrents
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.libtorrent4j.AlertListener
import org.libtorrent4j.AnnounceEntry
import org.libtorrent4j.Sha1Hash
import org.libtorrent4j.Priority
import org.libtorrent4j.SessionManager
import org.libtorrent4j.SessionParams
import org.libtorrent4j.SettingsPack
import org.libtorrent4j.TcpEndpoint
import org.libtorrent4j.TorrentFlags
import org.libtorrent4j.TorrentHandle
import org.libtorrent4j.TorrentInfo
import org.libtorrent4j.TorrentStatus
import org.libtorrent4j.alerts.Alert
import org.libtorrent4j.alerts.AlertType
import org.libtorrent4j.alerts.TorrentAlert
import org.libtorrent4j.swig.error_code
import org.libtorrent4j.swig.ip_filter
import org.libtorrent4j.swig.libtorrent
import org.libtorrent4j.swig.settings_pack
import java.io.File

/** A torrent that can't be read or downloaded; the message is for the user. */
open class TorrentException(message: String) : Exception(message)

/** The tunnel went away. */
class TunnelGone : TorrentException("Underpass disconnected.")

data class TorrentFile(val index: Int, val path: String, val size: Long)

data class TorrentContents(val hash: String, val name: String, val files: List<TorrentFile>) {
    /** A magnet link for a torrent that came as a file. */
    val magnet: String get() = "magnet:?xt=urn:btih:$hash&dn=${java.net.URLEncoder.encode(name, "UTF-8")}"
}

/** The .torrent file and the chosen files of each torrent in the list, so resuming asks nobody again. */
class TorrentStore(private val folder: File) {
    fun load(hash: String): ByteArray? = File(folder, "$hash.torrent").takeIf { it.isFile }?.readBytes()

    fun save(hash: String, data: ByteArray) = write("$hash.torrent", data)

    /** The numbers of the files to fetch; null means all of them. */
    fun chosen(hash: String): Set<Int>? = File(folder, "$hash.files").takeIf { it.isFile }
        ?.readText()?.split(',')?.mapNotNullTo(HashSet()) { it.toIntOrNull() }

    fun choose(hash: String, files: Set<Int>?) {
        if (files == null) File(folder, "$hash.files").delete()
        else write("$hash.files", files.joinToString(",").toByteArray())
    }

    fun forget(hash: String) {
        File(folder, "$hash.torrent").delete()
        File(folder, "$hash.files").delete()
    }

    private fun write(name: String, data: ByteArray) {
        folder.mkdirs()
        val temporary = File(folder, "$name.new")
        temporary.writeBytes(data)
        check(temporary.renameTo(File(folder, name))) { "Could not save the torrent" }
    }
}

/**
 * Torrents, through libtorrent, only ever from one address: this phone's end of Underpass's tunnel.
 * One session, there only while something uses it. Nothing is seeded: a finished torrent leaves at once.
 */
class TorrentEngine(private val store: TorrentStore, private val scratch: File) {
    private val lock = Mutex()
    private var session: SessionManager? = null
    private var boundTo = ""
    private var users = 0

    @Volatile
    private var halted = false

    /** Stops all torrent traffic now; whoever is using the session gets [TunnelGone]. */
    fun halt() {
        halted = true
        val running = session ?: return
        runCatching {
            running.pause()
            running.stopDht()
        }
    }

    /** Reads a .torrent file's content. */
    fun read(data: ByteArray): TorrentContents {
        if (data.size > Torrents.MAX_FILE) throw TorrentException("That .torrent file is too large.")
        val info = load(data)
        return synchronized(info) {
            val storage = info.files()
            val files = (0 until storage.numFiles()).filterNot { skipped(info, it) }
                .map { TorrentFile(it, storage.filePath(it), storage.fileSize(it)) }
            if (files.isEmpty()) throw TorrentException("That torrent holds no files.")
            TorrentContents(info.infoHash().toHex(), info.name(), files)
        }
    }

    /** Asks the swarm what a magnet link holds, downloading none of it. Kept in the store. */
    suspend fun metadata(address: String, magnet: String): TorrentContents {
        val hash = Torrents.hashOf(magnet) ?: throw TorrentException("That magnet link can't be read.")
        store.load(hash)?.let { return read(it) }
        return use(address) { session ->
            val folder = File(scratch, "$hash.metadata")
            var handle: TorrentHandle? = null
            try {
                folder.mkdirs()
                // Upload mode asks for the file list and fetches none of the files.
                session.download(magnet, folder, TorrentFlags.APPLY_IP_FILTER.or_(TorrentFlags.UPLOAD_MODE))
                val key = Sha1Hash.parseHex(hash)
                val found = withTimeoutOrNull(METADATA_MS) {
                    while (true) {
                        if (halted) throw TunnelGone()
                        handle = handle ?: session.find(key)
                        handle?.takeIf { it.status().hasMetadata() }?.let { break }
                        delay(POLL_MS)
                    }
                    torrentFileOf(handle!!)
                } ?: throw TorrentException("Nobody sharing this torrent answered. Try again later.")
                read(found).also { store.save(it.hash, found) }
            } finally {
                handle?.let { runCatching { session.remove(it) } }
                folder.deleteRecursively()
            }
        }
    }

    /** A .torrent file made of what the swarm sent: the info section, as it came. */
    private fun torrentFileOf(handle: TorrentHandle): ByteArray {
        val owner = handle.torrentFile()
        val info = synchronized(owner) {
            val section = owner.swig().get_info_section()
            val size = section.size().toInt()
            if (size > Torrents.MAX_FILE) throw TorrentException("That torrent's file list is too large.")
            ByteArray(size) { section.at(it.toLong()) }
        }
        return "d4:info".toByteArray() + info + "e".toByteArray()
    }

    /**
     * Downloads the chosen files of [magnet] into [into] and returns them in the order of the torrent.
     * [alive] says whether the tunnel is still the one the session is bound to.
     */
    suspend fun download(
        address: String,
        magnet: String,
        into: File,
        limit: () -> Long,
        alive: () -> Boolean,
        report: suspend (done: Long, total: Long, speed: Long) -> Unit
    ): Pair<String, List<File>> {
        val contents = metadata(address, magnet)
        val data = store.load(contents.hash) ?: throw TorrentException("The torrent's file list is gone. Add it again.")
        val info = load(data)
        val chosen = store.chosen(contents.hash)
        val wanted = contents.files.filter { chosen == null || it.index in chosen }
        into.mkdirs()
        val missing = wanted.sumOf { it.size } - into.walk().filter { it.isFile }.sumOf { it.length() }
        if (missing > into.usableSpace) throw TorrentException("Not enough free space for this torrent.")
        use(address) { session ->
            val priorities = Array(info.files().numFiles()) { i ->
                if (wanted.any { it.index == i }) Priority.DEFAULT else Priority.IGNORE
            }
            session.download(info, into, null, priorities, peers(magnet), TorrentFlags.APPLY_IP_FILTER)
            var handle: TorrentHandle? = null
            var checks = 0
            try {
                while (true) {
                    if (halted || !alive()) throw TunnelGone()
                    if (handle == null) {
                        handle = session.find(info.infoHash())
                        // The file list from the swarm names no trackers; the magnet link does.
                        handle?.let { added -> trackers(magnet).forEach { added.addTracker(AnnounceEntry(it)) } }
                    }
                    val status = handle?.status()
                    if (status != null) {
                        if (status.errorCode().value != 0) {
                            throw TorrentException("The torrent stopped: ${status.errorCode().message}")
                        }
                        handle!!.setDownloadLimit(limit().coerceIn(0L, Int.MAX_VALUE.toLong()).toInt())
                        val done = status.totalWantedDone()
                        val total = status.totalWanted()
                        report(done, total, status.downloadPayloadRate().toLong())
                        val checking = status.state() == TorrentStatus.State.CHECKING_FILES ||
                            status.state() == TorrentStatus.State.CHECKING_RESUME_DATA
                        if (status.isFinished && !checking && done >= total) {
                            flush(session, handle!!)
                            if (intact(session, handle!!, alive)) break
                            // What was on disk did not match: those parts are fetched again.
                            if (++checks == MAX_CHECKS) throw TorrentException("The files kept arriving damaged.")
                        }
                    }
                    delay(POLL_MS)
                }
            } finally {
                // No seeding.
                handle?.let { runCatching { session.remove(it) } }
            }
        }
        return synchronized(info) {
            val storage = info.files()
            contents.name to wanted.map { File(into, storage.filePath(it.index)) }
        }
    }

    /** Waits until what was downloaded is on disk, so it can be moved. */
    private suspend fun flush(session: SessionManager, handle: TorrentHandle) {
        val written = kotlinx.coroutines.CompletableDeferred<Unit>()
        val listener = object : AlertListener {
            override fun types() = intArrayOf(AlertType.CACHE_FLUSHED.swig())
            override fun alert(alert: Alert<*>) {
                written.complete(Unit)
            }
        }
        session.addListener(listener)
        try {
            handle.flushCache()
            withTimeoutOrNull(FLUSH_MS) { written.await() }
        } finally {
            session.removeListener(listener)
        }
    }

    /** Reads everything back and compares it with the torrent's own checksums before it is handed over. */
    private suspend fun intact(session: SessionManager, handle: TorrentHandle, alive: () -> Boolean): Boolean {
        val checked = kotlinx.coroutines.CompletableDeferred<Unit>()
        val listener = object : AlertListener {
            override fun types() = intArrayOf(AlertType.TORRENT_CHECKED.swig())
            override fun alert(alert: Alert<*>) {
                if ((alert as TorrentAlert<*>).handle().infoHash() == handle.infoHash()) checked.complete(Unit)
            }
        }
        session.addListener(listener)
        try {
            handle.forceRecheck()
            while (!checked.isCompleted) {
                if (halted || !alive()) throw TunnelGone()
                delay(POLL_MS)
            }
        } finally {
            session.removeListener(listener)
        }
        val status = handle.status()
        return status.isFinished && status.totalWantedDone() >= status.totalWanted()
    }

    private suspend fun <T> use(address: String, block: suspend (SessionManager) -> T): T {
        val joined = lock.withLock {
            val running = session
            if (running != null && (halted || boundTo != address)) {
                if (users > 0) throw TunnelGone()
                close()
            }
            (session ?: open(address)).also { users++ }
        }
        try {
            return withContext(Dispatchers.IO) { block(joined) }
        } finally {
            withContext(NonCancellable + Dispatchers.IO) {
                lock.withLock {
                    users--
                    if (users == 0) close()
                }
            }
        }
    }

    private fun open(address: String): SessionManager {
        val text = settings_pack.string_types.outgoing_interfaces.swigValue()
        val flag = { which: settings_pack.bool_types -> which.swigValue() }
        val settings = SettingsPack(settings_pack())
            .listenInterfaces("$address:6881")
            .setString(text, address)
            // Both of these talk past the tunnel.
            .setBoolean(flag(settings_pack.bool_types.enable_upnp), false)
            .setBoolean(flag(settings_pack.bool_types.enable_natpmp), false)
            .setBoolean(flag(settings_pack.bool_types.enable_lsd), false)
            .setBoolean(flag(settings_pack.bool_types.enable_dht), true)
            .setString(
                settings_pack.string_types.dht_bootstrap_nodes.swigValue(),
                "dht.libtorrent.org:25401,router.bittorrent.com:6881,dht.transmissionbt.com:6881"
            )
            .connectionsLimit(100)
            .stopTrackerTimeout(1)
        val opened = SessionManager(false)
        // The usual way of writing maps files into memory, which Android's shared storage does not keep reliably.
        opened.start(SessionParams(settings).apply { setPosixDiskIO() })
        val blocked = ip_filter()
        for ((first, last) in LOCAL) blocked.add_rule(parse(first), parse(last), 1)
        opened.swig().set_ip_filter(blocked)
        halted = false
        boundTo = address
        session = opened
        return opened
    }

    private fun close() {
        val running = session ?: return
        session = null
        runCatching { running.stop() }
        halted = false
    }

    private fun parse(text: String) = org.libtorrent4j.swig.address.from_string(text, error_code())

    // libtorrent's Java objects free their memory as soon as Java lets go of them, also while a part of
    // one is still being read, which crashes the app. synchronized(owner) holds on until the reading is done.

    /** Peers that the magnet link names itself. */
    private fun peers(magnet: String): List<TcpEndpoint> {
        val params = libtorrent.parse_magnet_uri(magnet, error_code())
        return synchronized(params) {
            val found = params.peers
            (0 until found.size).map { TcpEndpoint(found[it]) }
        }
    }

    private fun trackers(magnet: String): List<String> {
        val params = libtorrent.parse_magnet_uri(magnet, error_code())
        return synchronized(params) {
            val found = params.trackers
            (0 until found.size).map { found[it] }
        }
    }

    private fun load(data: ByteArray): TorrentInfo = try {
        TorrentInfo.bdecode(data).also { require(it.isValid) }
    } catch (e: Exception) {
        throw TorrentException("That .torrent file can't be read.")
    }

    /** Padding is not a file, and a link could point anywhere. */
    private fun skipped(info: TorrentInfo, index: Int): Boolean {
        val odd = org.libtorrent4j.FileStorage.FLAG_PAD_FILE.or_(org.libtorrent4j.FileStorage.FLAG_SYMLINK)
        return info.files().fileFlags(index).and_(odd).non_zero()
    }

    companion object {
        private const val POLL_MS = 500L
        private const val MAX_CHECKS = 3
        private const val FLUSH_MS = 20_000L
        private const val METADATA_MS = 180_000L

        /** Home and carrier networks: Underpass sends these around the tunnel, so no peer may be there. */
        val LOCAL = listOf(
            "0.0.0.0" to "0.255.255.255",
            "10.0.0.0" to "10.255.255.255",
            "100.64.0.0" to "100.127.255.255",
            "127.0.0.0" to "127.255.255.255",
            "169.254.0.0" to "169.254.255.255",
            "172.16.0.0" to "172.31.255.255",
            "192.168.0.0" to "192.168.255.255",
            "224.0.0.0" to "255.255.255.255",
            "::" to "::1",
            "fc00::" to "fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
            "fe80::" to "febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff"
        )

        /** A folder name for a torrent with several files. */
        fun folderName(name: String) = Categories.safeFileName(name, "Torrent")
    }
}
