package com.grabbit.android.core

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException

/** Compressing must never put the video at risk, whichever step is killed or fails. */
class SafeReplaceTest {
    @get:Rule val temp = TemporaryFolder()

    private class Kill : Error()

    /** A folder that, like MediaStore, numbers a name that is taken. [at] names the step that goes wrong. */
    private class Folder(val dir: File, val at: String = "", val error: () -> Throwable = { Kill() }) : Files.Shelf<File> {
        private fun step(name: String) { if (at == name) throw error() }
        private fun free(name: String) =
            generateSequence(0) { it + 1 }.map { File(dir, if (it == 0) name else name.replace(".mp4", " ($it).mp4")) }
                .first { !it.exists() }

        override fun add(name: String): File = free(".pending-$name").also { step("add"); it.createNewFile() }
        override fun write(entry: File, file: File) {
            entry.writeText(file.readText().take(3))
            step("write")
            entry.writeText(file.readText())
        }
        override fun publish(entry: File): String {
            step("publish")
            val target = free(entry.name.removePrefix(".pending-"))
            entry.renameTo(target)
            published = target
            return target.name
        }
        var published: File? = null
        override fun rename(entry: File, name: String): String? {
            step("rename")
            val target = File(dir, name)
            return if (!target.exists() && published!!.renameTo(target)) name else null
        }
        override fun remove(entry: File): Boolean {
            step("remove")
            if (at == "refuse" && entry.name == "a.mp4") return false
            // The entry published under a new name is removed through the handle it was added with.
            val real = if (entry.exists()) entry else published
            return real == null || !real.exists() || real.delete()
        }
    }

    private fun run(at: String, name: String = "a.mp4", error: () -> Throwable = { Kill() }): Pair<File, List<String>> {
        val dir = temp.newFolder()
        val old = File(dir, name).apply { writeText("original") }
        val small = temp.newFile().apply { writeText("smaller") }
        val records = mutableListOf<String>()
        runCatching {
            runBlocking { Files.swap(Folder(dir, at, error), old, name, small) { records += it } }
        }
        return dir to records
    }

    private fun whole(dir: File) = dir.listFiles().orEmpty()
        .filter { !it.name.startsWith(".pending-") && it.readText() in setOf("original", "smaller") }

    @Test fun theOriginalSurvivesAKillOrAWriteErrorAtEveryStep() {
        for (at in listOf("add", "write", "publish", "remove", "rename")) {
            for (error in listOf<() -> Throwable>({ Kill() }, { IOException("No space left on device") })) {
                val (dir, records) = run(at, error = error)
                assertTrue("$at: a whole video is left", whole(dir).isNotEmpty())
                // Whatever the job was last told to point at is there and whole.
                val pointsAt = File(dir, records.lastOrNull() ?: "a.mp4")
                assertTrue("$at: ${pointsAt.name}", pointsAt.readText() in setOf("original", "smaller"))
                if (at in listOf("add", "write", "publish")) assertEquals("original", File(dir, "a.mp4").readText())
            }
        }
    }

    @Test fun aSuccessfulReplacementLeavesOneFileUnderTheOldName() {
        val (dir, records) = run("")
        assertEquals(listOf("a.mp4"), dir.list()!!.toList())
        assertEquals("smaller", File(dir, "a.mp4").readText())
        assertEquals(listOf("a (1).mp4", "a.mp4"), records)
    }

    @Test fun anOtherFormatBecomesAnMp4() {
        val (dir, _) = run("", name = "a.mkv")
        assertEquals(listOf("a.mp4"), dir.list()!!.toList())
    }

    @Test fun whenTheOriginalCannotBeRemovedItStaysAndTheCopyGoes() {
        val dir = temp.newFolder()
        val old = File(dir, "a.mp4").apply { writeText("original") }
        val small = temp.newFile().apply { writeText("smaller") }
        val records = mutableListOf<String>()
        assertNull(runBlocking { Files.swap(Folder(dir, "refuse"), old, "a.mp4", small) { records += it } })
        assertEquals(listOf("a.mp4"), dir.list()!!.toList())
        assertEquals("original", old.readText())
        assertEquals("a.mp4", records.last())
    }
}
