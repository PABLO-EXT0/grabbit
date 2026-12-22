package com.grabbit.android.service

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.util.concurrent.ConcurrentHashMap

/** The running download tasks, and who may change a job's state when. */
internal class TaskBook(private val scope: CoroutineScope) {
    /**
     * Held while the queue picks what to start, while a job is paused or cancelled, and while a task records how
     * it ended, so none of them overwrites another.
     */
    val mutex = Mutex()
    private val active = ConcurrentHashMap<Long, Job>()
    private val turns = ConcurrentHashMap<Long, Mutex>()

    val size: Int get() = active.size
    val ids: Set<Long> get() = active.keys.toSet()
    fun isActive(id: Long) = active.containsKey(id)

    /** Call with [mutex] held. [block] waits until an earlier, stopped task of this job has really ended. */
    fun start(id: Long, block: suspend () -> Unit) {
        val task = scope.launch(start = CoroutineStart.LAZY) { turn(id, block) }
        active[id] = task
        task.start()
    }

    /** Cancels the job's task. It may still be winding down; [turn] waits for it. */
    fun stop(id: Long) {
        active.remove(id)?.cancel()
    }

    /** A resumed job may already have a newer task under this id; only the caller's own is removed. */
    fun done(id: Long, task: Job) {
        active.remove(id, task)
    }

    /** One at a time per job: its staging folder and yt-dlp process id belong to whoever holds this. */
    suspend fun <T> turn(id: Long, block: suspend () -> T): T =
        turns.computeIfAbsent(id) { Mutex() }.withLock { block() }
}

/**
 * Deletes staging folders that nothing will come back for: those of jobs that are gone, and the copies a killed
 * compression left (the original is still in Downloads).
 */
internal suspend fun sweepStagingDir(root: File, jobExists: suspend (Long) -> Boolean) {
    for (dir in root.listFiles().orEmpty()) {
        if (!dir.isDirectory) continue
        val id = dir.name.removePrefix("job_").takeIf { dir.name.startsWith("job_") }?.toLongOrNull()
        if (dir.name.startsWith("compress-") || (id != null && !jobExists(id))) dir.deleteRecursively()
    }
}
