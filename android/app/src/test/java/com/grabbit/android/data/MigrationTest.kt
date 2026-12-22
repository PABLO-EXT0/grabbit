package com.grabbit.android.data

import androidx.sqlite.db.SupportSQLiteDatabase
import com.grabbit.android.data.db.MIGRATION_1_2
import com.grabbit.android.data.db.MIGRATION_2_3
import com.grabbit.android.data.db.REQUEUE_INTERRUPTED
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.lang.reflect.Proxy
import java.sql.Connection
import java.sql.DriverManager

/** Runs the real migrations on a real SQLite database holding rows in the old shape. */
class MigrationTest {
    /** A migration only calls execSQL; anything else fails the test. */
    private fun support(db: Connection) = Proxy.newProxyInstance(
        javaClass.classLoader, arrayOf(SupportSQLiteDatabase::class.java)
    ) { _, method, args ->
        check(method.name == "execSQL") { "unexpected call ${method.name}" }
        db.createStatement().use { it.execute(args[0] as String) }
        null
    } as SupportSQLiteDatabase

    private fun Connection.exec(sql: String) = createStatement().use { it.execute(sql) }

    private fun Connection.rows(sql: String): List<List<String?>> = createStatement().use { st ->
        st.executeQuery(sql).use { r ->
            buildList { while (r.next()) add((1..r.metaData.columnCount).map { r.getString(it) }) }
        }
    }

    /** The version 1 schema as Room created it. */
    private fun version1() = DriverManager.getConnection("jdbc:sqlite::memory:").apply {
        exec(
            "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL, " +
                "headersJson TEXT NOT NULL, destDir TEXT NOT NULL, filePath TEXT, kind TEXT NOT NULL, status TEXT NOT NULL, " +
                "segments INTEGER NOT NULL, totalBytes INTEGER NOT NULL, downloadedBytes INTEGER NOT NULL, " +
                "progressPercent REAL NOT NULL, speedBytesPerSec INTEGER NOT NULL, maxHeight INTEGER, pageUrl TEXT, " +
                "categorize INTEGER NOT NULL, error TEXT, createdAt INTEGER NOT NULL)"
        )
        exec(
            "CREATE TABLE segments (jobId INTEGER NOT NULL, idx INTEGER NOT NULL, startByte INTEGER NOT NULL, " +
                "stopByte INTEGER, doneBytes INTEGER NOT NULL, PRIMARY KEY(jobId, idx), " +
                "FOREIGN KEY(jobId) REFERENCES jobs(id) ON DELETE CASCADE)"
        )
        exec(
            "INSERT INTO jobs VALUES (7,'https://h/a.mp4','A','{}','Downloads/Grabbit',NULL,'FILE','PAUSED',8,1000,400," +
                "40.0,0,NULL,NULL,1,NULL,123)"
        )
        exec("INSERT INTO segments VALUES (7,0,0,1000,400)")
    }

    @Test fun upgradingKeepsEveryRowAndAddsAnEmptyResumeTag() {
        version1().use { db ->
            MIGRATION_1_2.migrate(support(db))
            val before = db.rows("SELECT * FROM jobs")
            val segments = db.rows("SELECT * FROM segments")

            MIGRATION_2_3.migrate(support(db))

            val after = db.rows("SELECT * FROM jobs")
            assertEquals(before.map { it + null }, after)
            assertEquals(segments, db.rows("SELECT * FROM segments"))
            assertNull(db.rows("SELECT resumeTag FROM jobs").single().single())
            // What Room expects of `val resumeTag: String?`: TEXT, nullable, no default.
            val column = db.rows("PRAGMA table_info(jobs)").single { it[1] == "resumeTag" }
            assertEquals(listOf("TEXT", "0", null), column.subList(2, 5))
        }
    }

    @Test fun aJobCutOffByAProcessKillGoesBackInTheQueueAndAPausedOneStaysPaused() {
        version1().use { db ->
            db.exec("INSERT INTO jobs SELECT 8,url,title,headersJson,destDir,filePath,kind,'RUNNING',segments,totalBytes," +
                "downloadedBytes,progressPercent,speedBytesPerSec,maxHeight,pageUrl,categorize,'x',createdAt FROM jobs")

            db.exec(REQUEUE_INTERRUPTED)

            assertEquals(
                listOf(listOf("7", "PAUSED", null), listOf("8", "QUEUED", null)),
                db.rows("SELECT id, status, error FROM jobs ORDER BY id")
            )
        }
    }

    @Test fun versionsFollowOn() {
        assertEquals(1 to 2, MIGRATION_1_2.startVersion to MIGRATION_1_2.endVersion)
        assertEquals(2 to 3, MIGRATION_2_3.startVersion to MIGRATION_2_3.endVersion)
    }
}
