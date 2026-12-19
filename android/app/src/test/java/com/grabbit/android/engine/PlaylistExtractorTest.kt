package com.grabbit.android.engine

import com.grabbit.android.data.model.JobKind
import org.junit.Assert.assertEquals
import org.junit.Test

class PlaylistExtractorTest {

    private fun parse(json: String, limit: Int = 50) =
        PlaylistExtractor.parseMetadata(json, "https://example.com/channel/x", limit, emptySet())

    @Test
    fun flatPlaylistUsesWebpageUrls() {
        val json = """
            {"_type":"playlist","title":"My list","entries":[
              {"title":"One","webpage_url":"https://example.com/watch/1","ext":"mp4"},
              {"title":"Two","webpage_url":"https://example.com/watch/2"}
            ]}
        """.trimIndent()
        val result = parse(json)
        assertEquals(listOf("https://example.com/watch/1", "https://example.com/watch/2"), result.entries.map { it.url })
        assertEquals("My list", result.title)
        assertEquals(false, result.single)
    }

    @Test
    fun nestedPlaylistsAreFlattened() {
        // A channel page lists its tabs (videos, shorts) as playlists of their own.
        val json = """
            {"_type":"playlist","title":"Channel","entries":[
              {"_type":"playlist","title":"Videos","entries":[
                {"_type":"url","url":"https://example.com/watch/a","ie_key":"Example"},
                {"_type":"url","url":"https://example.com/watch/b","ie_key":"Example"}
              ]},
              {"_type":"playlist","title":"Shorts","entries":[
                {"_type":"url","url":"https://example.com/shorts/c","ie_key":"Example"}
              ]}
            ]}
        """.trimIndent()
        val result = parse(json)
        assertEquals(
            listOf("https://example.com/watch/a", "https://example.com/watch/b", "https://example.com/shorts/c"),
            result.entries.map { it.url }
        )
        assertEquals(listOf(1, 2, 3), result.entries.map { it.number })
    }

    @Test
    fun bareIdsWithoutAddressAreSkippedAndDrmEntriesToo() {
        val json = """
            {"_type":"playlist","title":"Mixed","entries":[
              {"_type":"url","url":"dQw4w9WgXcQ","id":"dQw4w9WgXcQ"},
              {"title":"Locked","webpage_url":"https://example.com/watch/locked","_has_drm":true},
              {"title":"Open","webpage_url":"https://example.com/watch/open"}
            ]}
        """.trimIndent()
        val result = parse(json)
        assertEquals(listOf("https://example.com/watch/open"), result.entries.map { it.url })
    }

    @Test
    fun limitCountsVideosAcrossNestedPlaylists() {
        val json = """
            {"_type":"playlist","entries":[
              {"_type":"playlist","entries":[
                {"_type":"url","url":"https://example.com/watch/1"},
                {"_type":"url","url":"https://example.com/watch/2"}
              ]},
              {"_type":"url","url":"https://example.com/watch/3"}
            ]}
        """.trimIndent()
        assertEquals(2, parse(json, limit = 2).entries.size)
    }

    @Test
    fun singleVideoIsReturnedAsOneEntry() {
        val json = """{"_type":"video","title":"Clip","webpage_url":"https://example.com/watch/9","ext":"webm"}"""
        val result = parse(json)
        assertEquals(true, result.single)
        assertEquals("https://example.com/watch/9", result.entries.single().url)
        assertEquals("webm", result.entries.single().ext)
    }
    @Test
    fun sharedListingPageDoesNotOverrideEachMediaUrl() {
        val json = """
            {"_type":"playlist","webpage_url":"https://example.com/channel/x","entries":[
              {"title":"Clip","webpage_url":"https://example.com/channel/x",
                "url":"https://example.com/video.webm?source=playlist"},
              {"title":"Stream","webpage_url":"https://example.com/channel/x",
                "url":"https://example.com/episode.m3u8"},
              {"_type":"url","url":"bare-id","webpage_url":"https://example.com/watch/3"}
            ]}
        """.trimIndent()
        val entries = parse(json).entries
        assertEquals(listOf(JobKind.FILE, JobKind.STREAM, JobKind.YTDLP), entries.map { it.kind })
        assertEquals("https://example.com/video.webm?source=playlist", entries.first().url)
    }

    @Test(expected = IllegalStateException::class)
    fun drmOnlyFormatsDoNotBecomePlaylistEntries() {
        parse("""{"_type":"playlist","entries":[
            {"webpage_url":"https://example.com/watch/locked","formats":[{"has_drm":true}]}
        ]}""")
    }
    @Test
    fun sharedListingKeepsClearWholeFileButNotProtectedOrSplitChoices() {
        val json = """
            {"_type":"playlist","entries":[
              {"title":"Both","url":"https://example.com/protected.mp4","formats":[
                {"url":"https://example.com/clear.mp4","vcodec":"avc1","acodec":"aac"},
                {"url":"https://example.com/protected.mp4","has_drm":true}
              ]},
              {"title":"Split","url":"https://example.com/only-video.mp4","formats":[
                {"url":"https://example.com/only-video.mp4","vcodec":"avc1","acodec":"none"}
              ]}
            ]}
        """.trimIndent()
        assertEquals(listOf("https://example.com/clear.mp4"), parse(json).entries.map { it.url })
    }

    @Test
    fun sheetShowsBrowserTabMessageForBlockedKvsPlaylists() {
        val list = "https://kvs.test/playlists/10001/some-list/"
        val msg = com.grabbit.android.core.KvsResolver.PLAYLIST_CHALLENGE
        // the pre-fetch met a check
        assertEquals(msg, PlaylistExtractor.sheetBlockMessage(list, true, "ERROR: Unsupported URL: $list"))
        // yt-dlp alone says Unsupported URL for a KVS listing path
        assertEquals(msg, PlaylistExtractor.sheetBlockMessage(list, false, "ERROR: Unsupported URL: $list"))
        // not KVS-shaped: yt-dlp's message stays
        assertEquals(null, PlaylistExtractor.sheetBlockMessage("https://x.test/some/page", false, "ERROR: Unsupported URL: x"))
        assertEquals(null, PlaylistExtractor.sheetBlockMessage(list, false, "ERROR: Sign in to confirm"))
        assertEquals(true, msg.contains("tap \u201cDownload all videos\u201d."))
    }
}
