package com.grabbit.android.core

import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class KvsResolverTest {
    private val client = OkHttpClient()

    private fun card(id: Int) =
        """<a href="/videos/$id/clip-$id/" title="Clip $id"><img src="/t/$id.jpg" alt="Clip $id"></a>"""

    private fun player(vars: String) =
        "<html><script>kt_player('kt_player', 'x.swf', '100%', '100%', flashvars);</script>" +
            "<script>var flashvars = { $vars };</script></html>"

    @Test fun decodesScrambledLinks() {
        val scrambled = "function/0/https://st1.example.com/get_file/7/0123456789abcdef0123456789abcdef/12000/12345/12345_720p.mp4/"
        assertEquals(
            "https://st1.example.com/get_file/7/69a8f4564fd83dcb773c12be1509ae20/12000/12345/12345_720p.mp4/",
            KvsResolver.decodeUrl(scrambled, "\$518744617311584")
        )
        val plain = "https://st1.example.com/get_file/7/abc/1.mp4/"
        assertEquals(plain, KvsResolver.decodeUrl(plain, "\$518744617311584"))
    }

    @Test fun flashvarsAndVariants() {
        val html = player(
            "video_title: 'A \\'quoted\\' title', license_code: '\$518744617311584', " +
                "video_url: 'https:\\/\\/st1.example.com/get_file/1/a/1/2/2_480p.mp4/', video_url_text: '480p', " +
                "video_alt_url: \"https://st1.example.com/get_file/1/b/1/2/2_1080p.mp4/\", video_alt_url_text: '1080p HD', " +
                "video_alt_url2: '/get_file/1/c/1/2/2.mp4/'"
        )
        val vars = KvsResolver.parseFlashvars(html)
        assertEquals("A 'quoted' title", vars["video_title"])
        assertTrue(KvsResolver.isVideoPage(html))
        val variants = KvsResolver.variants(vars, "https://site.test/videos/2/x/")
        assertEquals(listOf(1080, 480, null), variants.map { it.height })
        assertEquals("https://site.test/get_file/1/c/1/2/2.mp4/", variants.last().url)
        assertEquals(480, KvsResolver.pick(variants, 720)?.height)
        assertEquals(1080, KvsResolver.pick(variants, null)?.height)
        assertEquals(480, KvsResolver.pick(variants.filter { it.height != null }, 240)?.height)
        assertTrue(KvsResolver.parseFlashvars("<html>none</html>").isEmpty())
    }

    @Test fun videoLinksAreDeduplicatedInOrder() {
        val html = card(5) + card(3) + card(5) + """<a href="/de/videos/9/x/">German</a><a href="https://other.test/videos/1/a/">no</a>"""
        val links = KvsResolver.videoLinks(html, "https://site.test/models/anna/")
        assertEquals(
            listOf("https://site.test/videos/5/clip-5/", "https://site.test/videos/3/clip-3/", "https://site.test/de/videos/9/x/"),
            links.map { it.url }
        )
        assertEquals("Clip 5", links[0].title)
        assertEquals("German", links[2].title)
    }

    @Test fun pagers() {
        val html = """<a rel="next" href="/models/anna/2/">2</a>
            <div data-action="ajax" data-block-id="list_videos" data-parameters="sort_by:post_date;from:3">3</div>
            <a data-action="ajax" data-block-id="list_videos" data-parameters="sort_by:post_date">sort</a>"""
        val pagers = KvsResolver.pagers(html, "https://site.test/models/anna/")
        assertEquals(2, pagers.size)
        assertEquals("https://site.test/models/anna/2/", pagers[0].url)
        assertEquals(3, pagers[1].page)
        val ajax = pagers[1].url
        assertTrue(ajax, "mode=async" in ajax && "function=get_block" in ajax && "block_id=list_videos" in ajax)
        assertTrue(ajax, "sort_by=post_date" in ajax && "from=3" in ajax)
    }

    @Test fun challengePages() {
        assertFalse(KvsResolver.isChallenge(403, "<html>blocked</html>"))
        assertFalse(KvsResolver.isChallenge(200, "<p>Our weekly challenge</p>"))
        assertFalse(KvsResolver.isChallenge(403, "<p>challenge</p>" + "x".repeat(60_000)))
        assertTrue(KvsResolver.isChallenge(403, "<p>Please solve the challenge</p>"))
        assertTrue(KvsResolver.isChallenge(200, "<link href=\"/.bunny-shield/a.css\">"))
        assertTrue(KvsResolver.isChallenge(200, "<html><title>Just a moment...</title></html>"))
        assertTrue(KvsResolver.isChallenge(403, "<noscript>enable js</noscript>"))
        assertFalse(KvsResolver.isChallenge(200, card(1)))
        assertFalse(KvsResolver.isChallenge(403, player("video_url: 'x'")))
    }

    private class Site(val log: MutableList<RecordedRequest> = mutableListOf(), val pages: (RecordedRequest) -> MockResponse) :
        Dispatcher() {
        override fun dispatch(request: RecordedRequest): MockResponse {
            synchronized(log) { log += request }
            return pages(request)
        }
    }

    @Test fun listingCrawlsRelNextAndAjaxPages() {
        val site = Site { req ->
            val path = req.path.orEmpty()
            val body = when {
                "from=3" in path -> card(5) + card(6)
                path.startsWith("/models/anna/2/") ->
                    card(3) + card(4) + """<div data-action="ajax" data-block-id="vids" data-parameters="from:3">3</div>"""
                else -> card(1) + card(2) + """<a rel="next" href="/models/anna/2/">next</a>"""
            }
            MockResponse().setBody("<html>$body</html>")
        }
        MockWebServer().use { server ->
            server.dispatcher = site
            server.start()
            val url = server.url("/models/anna/").toString()
            val entries = KvsResolver.listListing(url, 50, "a=1", "TestAgent/1", client, pause = {})
            assertEquals(listOf(1, 2, 3, 4, 5, 6), entries.map { it.url.trimEnd('/').substringBeforeLast('/').substringAfterLast('/').toInt() })
            assertEquals(3, site.log.size)
            assertTrue(site.log.all { it.getHeader("Cookie") == "a=1" && it.getHeader("User-Agent") == "TestAgent/1" })
            assertEquals(3, KvsResolver.listListing(url, 3, null, null, client, pause = {}).size)
        }
    }

    @Test fun resolveSendsCookieAndUserAgent() {
        val site = Site {
            MockResponse().setBody(player("video_url: 'https://st.test/get_file/1/a/1/2/2_720p.mp4/', video_url_text: '720p'"))
        }
        MockWebServer().use { server ->
            server.dispatcher = site
            server.start()
            val variants = KvsResolver.resolve(server.url("/videos/2/x/").toString(), "cf=ok", "WebView/9", client)
            assertEquals(listOf(720), variants.map { it.height })
            val request = site.log.single()
            assertEquals("cf=ok", request.getHeader("Cookie"))
            assertEquals("WebView/9", request.getHeader("User-Agent"))
        }
    }

    @Test fun resolveReportsChallengeAndNonKvsPages() {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(403).setBody("<html>Checking your browser</html>"))
            server.enqueue(MockResponse().setResponseCode(403).setBody("<html>Forbidden</html>"))
            server.enqueue(MockResponse().setBody("<html>plain page</html>"))
            server.start()
            val url = server.url("/videos/2/x/").toString()
            try {
                KvsResolver.resolve(url, null, null, client); error("expected challenge")
            } catch (e: KvsResolver.ChallengeException) {
                assertTrue(e.message!!.contains("GrabBit's Browser tab"))
            }
            try {
                KvsResolver.resolve(url, null, null, client); error("expected no video (bare 403)")
            } catch (e: KvsResolver.NoVideoException) {
                assertNull(null)
            }
            try {
                KvsResolver.resolve(url, null, null, client); error("expected no video")
            } catch (e: KvsResolver.NoVideoException) {
                assertNull(null)
            }
        }
    }

    // ---- real pages (kvs-demo.com fixtures, the playlist site challenge) ----------------------------------------

    private fun fixture(name: String): String =
        javaClass.classLoader!!.getResourceAsStream("kvs/$name")!!.bufferedReader().use { it.readText() }

    private val demoPlaylist = "https://www.kvs-demo.com/playlists/78/pop/"

    @Test fun realVideoPageHasThreeQualities() {
        val html = fixture("real_video.html")
        assertTrue(KvsResolver.isVideoPage(html))
        val vars = KvsResolver.parseFlashvars(html)
        assertEquals("Easy", vars["video_title"])
        val variants = KvsResolver.variants(vars, "https://www.kvs-demo.com/video/2188/easy/")
        assertEquals(listOf(1080, 720, 480), variants.map { it.height })
        assertTrue(variants.all { it.url.startsWith("https://") && "/get_file/" in it.url })
        assertEquals(720, KvsResolver.pick(variants, 720)?.height)
    }

    @Test fun flashvarsFallbacks() {
        val renamed = "<script>var abc = { video_url: 'https://x.test/get_file/1/a/1/2/2_360p.mp4/' };</script>"
        assertEquals(listOf(360), KvsResolver.variants(KvsResolver.parseFlashvars(renamed)).map { it.height })
        val named = "<script>var flashvars = { video_url: 'https://x.test/a_240p.mp4' };</script>"
        assertTrue(KvsResolver.isVideoPage(named))
    }

    @Test fun realPlaylistHasRealTitlesAndAjaxPager() {
        val html = fixture("real_playlist.html")
        assertFalse(KvsResolver.isVideoPage(html))
        val links = KvsResolver.videoLinks(html, demoPlaylist)
        assertTrue(links.size > 5)
        assertTrue(links.map { it.title }.toString(), links.none { it.title.lowercase() in setOf("image", "thumb", "") })
        assertEquals("Easy", links.first { "/2188/" in it.url }.title)
        val pagers = KvsResolver.pagers(html, demoPlaylist)
        assertEquals(1, pagers.size)
        assertEquals(2, pagers[0].page)
        assertEquals(
            "https://www.kvs-demo.com/playlists/78/pop/?mode=async&function=get_block" +
                "&block_id=playlist_view_playlist_view&sort_by=added2fav_date&from=2",
            pagers[0].url
        )
    }

    @Test fun realPlaylistPageTwoFragmentHasCleanPagers() {
        val fragment = fixture("real_playlist_p2.html")
        val listing = "$demoPlaylist?mode=async&function=get_block&block_id=playlist_view_playlist_view&sort_by=added2fav_date&from=2"
        assertTrue(KvsResolver.videoLinks(fragment, listing).isNotEmpty())
        // The last page: back/first/1 links are all behind the current page, nothing to follow.
        assertTrue(KvsResolver.pagers(fragment, listing).isEmpty())
        // A middle page of the same listing: one clean next link, no duplicated parameters.
        val middle = """<li class="page-current"><span>2</span></li>
            <li class="page"><a href="#v" data-action="ajax" data-block-id="b" data-parameters="sort_by:x;from:01">1</a></li>
            <li class="next"><a href="#v" data-action="ajax" data-block-id="b" data-parameters="sort_by:x;from:03">Next</a></li>
            <a class="next" href="/login-required/">x</a><a class="next" href="javascript:void(0)">y</a>"""
        val pagers = KvsResolver.pagers(middle, listing)
        assertEquals(1, pagers.size)
        val url = pagers[0].url.toHttpUrl()
        assertEquals(3, pagers[0].page)
        for (name in listOf("mode", "function", "block_id", "from", "sort_by")) assertEquals(name, 1, url.queryParameterValues(name).size)
        assertEquals("3", url.queryParameter("from"))
        assertEquals("b", url.queryParameter("block_id"))
    }

    @Test fun realModelPageHasVideosAndNoPager() {
        val html = fixture("real_model.html")
        val base = "https://www.kvs-demo.com/models/beyonce/"
        assertFalse(KvsResolver.isVideoPage(html))
        assertEquals(9, KvsResolver.videoLinks(html, base).size)
        assertTrue(KvsResolver.pagers(html, base).none { it.page != null })
    }

    @Test fun playlistSiteChallengeIsDetected() {
        val html = fixture("real_site_challenge.html")
        assertTrue(KvsResolver.isChallenge(200, html))
        assertTrue(KvsResolver.isChallenge(403, html))
        assertFalse(KvsResolver.isVideoPage(html))
        assertTrue(KvsResolver.videoLinks(html, "https://playlist-site.example/models/x/").isEmpty())
    }

    @Test fun mediaRequestCarriesSessionCookiesAcrossRedirect() {
        MockWebServer().use { storage ->
            storage.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest) = MockResponse().setBody("MP4")
            }
            storage.start()
            val storageUrl = storage.url("/file.mp4").toString()
            MockWebServer().use { site ->
                site.dispatcher = object : Dispatcher() {
                    override fun dispatch(request: RecordedRequest) =
                        if (request.path!!.startsWith("/get_file")) MockResponse().setResponseCode(302).setHeader("Location", storageUrl)
                        else MockResponse().setBody("<html>x</html>").addHeader("Set-Cookie", "sess=abc; Path=/")
                }
                site.start()
                val pageUrl = site.url("/videos/1/x/").toString()
                val page = KvsResolver.fetch(pageUrl, null, "UA/1", client)!!
                assertEquals(listOf("sess=abc; Path=/"), page.setCookies)
                val session = KvsResolver.withSession(client, page.url, page.setCookies) { u ->
                    if (u.startsWith(storage.url("/").toString())) "store=1" else "page=1"
                }
                val request = Request.Builder().url(site.url("/get_file/1").toString())
                    .header("Referer", pageUrl).header("Range", "bytes=0-").header("User-Agent", "UA/1").build()
                session.newCall(request).execute().use { assertEquals("MP4", it.body!!.string()) }
                val first = site.takeRequest(); val second = site.takeRequest()
                val hop = storage.takeRequest()
                assertEquals("page=1; sess=abc", second.getHeader("Cookie"))
                assertTrue(hop.getHeader("Cookie")!!.startsWith("store=1"))  // same test host: sess also matches
                assertEquals(pageUrl, hop.getHeader("Referer"))
                assertEquals("bytes=0-", hop.getHeader("Range"))
                assertEquals("UA/1", hop.getHeader("User-Agent"))
                assertNull(first.getHeader("Range"))
            }
        }
    }

    @Test fun backAndFirstLinksAreNotPagers() {
        val html = """<div class="pagination"><a class="first next" href="/x/?from=1">1</a>
            <a rel="prev next" href="/x/?from=2">2</a><a class="next" href="/x/?from=4">4</a></div>"""
        val urls = KvsResolver.pagers(html, "https://s.test/models/a/?from=3").map { it.url }
        assertEquals(listOf("https://s.test/x/?from=4"), urls)
    }

    @Test fun onlyBlockLikeYtDlpErrorsAreBlamedOnTheCheck() {
        assertTrue(KvsResolver.looksBlocked("ERROR: HTTP Error 403: Forbidden"))
        assertFalse(KvsResolver.looksBlocked("ERROR: Sign in to confirm you're not a bot"))
        assertFalse(KvsResolver.looksBlocked("ERROR: Unsupported URL: https://x.test/videos/1/"))
        assertFalse(KvsResolver.looksBlocked(null))
    }

    private val playlistUrl = "https://kvs.test/playlists/10001/some-list/"
    private val playlistPage = """
        <html><a href="/playlists/10001/some-list/?video=first-clip" title="First clip"><img alt="x"></a>
        <a href="https://kvs.test/playlists/10001/some-list/?video=second-clip&utm=1"><strong class="title">Second clip</strong></a>
        <a href="/playlists/10001/some-list/?video=first-clip">again</a>
        <a href="/playlists/999/other/?video=elsewhere">other playlist</a>
        <a href="/playlists/10001/some-list/?page=2" rel="next">next</a>
        <a href="/playlists/10001/some-list/?video=third-clip" class="next"></a>
        <div class="pagination"><a href="/playlists/10001/some-list/?page=3">3</a></div></html>
    """

    @Test fun playlistVideoQueryIsAVideoPageAndPlainPlaylistIsAListing() {
        assertTrue(KvsResolver.isVideoUrl("${playlistUrl}?video=first-clip"))
        assertFalse(KvsResolver.isVideoUrl(playlistUrl))
        assertFalse(KvsResolver.isVideoUrl("${playlistUrl}?page=2"))
        assertTrue(KvsResolver.isListingUrl("${playlistUrl}?video=first-clip"))
        assertTrue(KvsResolver.isListingUrl(playlistUrl))
    }

    @Test fun playlistVideoLinksAreVideosNotPagers() {
        val links = KvsResolver.videoLinks(playlistPage, "${playlistUrl}?video=first-clip")
        assertEquals(
            listOf("${playlistUrl}?video=first-clip", "${playlistUrl}?video=second-clip", "${playlistUrl}?video=third-clip"),
            links.map { it.url }
        )
        assertEquals(listOf("First clip", "Second clip", "third clip"), links.map { it.title })
        val pagers = KvsResolver.pagers(playlistPage, "${playlistUrl}?video=first-clip").map { it.url }
        assertEquals(listOf("${playlistUrl}?page=2"), pagers)
    }

    // ---- Astro OpenPlayer pages (synthetic fixtures mirroring the playlist site) -------------------------------

    private fun fx(name: String): String =
        javaClass.classLoader!!.getResourceAsStream("kvs/$name")!!.bufferedReader().use { it.readText() }

    private val pb = "https://kvs.example.com/de/playlists/21297/example-list/"

    @Test fun openPlayerSourcesDecodeTuplesAndEscapes() {
        val found = KvsResolver.openPlayerSources(fx("openplayer_video.html"), pb)
        assertEquals(listOf(1080, 720, 480, 360), found.map { it.height })
        assertTrue(found.all { it.url.startsWith("https://kvs.example.com/get_video/28/") })
        assertTrue(found.none { "vast" in it.url || "vesexihutunujo" in it.url })
        assertTrue(found[0].url.endsWith("484231_1080p.mp4/?v-acctoken=FAKE1080&v-exp=1"))
        assertTrue("/484231.mp4/" in found[2].url)
        assertEquals("Example Clip & More", KvsResolver.openPlayerTitle(fx("openplayer_video.html")))
    }

    @Test fun openPlayerFallbacksAndAdFiltering() {
        fun island(name: String, props: String) = "<astro-island component-url=\"/_astro/$name.js\" props='$props'></astro-island>"
        val initial = """{"initialSource":[0,"https://kvs.example.com/get_video/1/a/b/c/c_720p.mp4/?t=1"],"vastUrl":[0,"https://x.vesexihutunujo.com/v"]}"""
        assertEquals(listOf(720), KvsResolver.openPlayerSources(island("OpenPlayer.x", initial)).map { it.height })
        assertTrue(KvsResolver.openPlayerSources(island("Other.x", initial)).isEmpty())
        assertTrue(KvsResolver.openPlayerSources(island("OpenPlayer.x", "{not json")).isEmpty())
        val ad = """{"sources":[1,[[0,{"src":[0,"https://ads.vesexihutunujo.com/a.mp4"]}]]]}"""
        assertTrue(KvsResolver.openPlayerSources(island("OpenPlayer.x", ad)).isEmpty())
    }

    @Test fun previewClipsAreNeverPickedWhenAFullVideoExists() {
        val preview = "https://kvs.example.com/get_video/12/0123456789abcdef0123456789abcdef/205000/205555/205555_preview.mp4/"
        fun full(h: Int) = "https://kvs.example.com/get_video/12/0123456789abcdef0123456789abcdef/205000/205555/205555_${h}p.mp4/"
        fun src(n: String, u: String) = """[0,{"name":[0,"$n"],"src":[0,"$u"]}]"""
        fun island(props: String) = "<astro-island component-url=\"/_astro/OpenPlayer.x.js\" props='$props'></astro-island>"
        val both = island("""{"initialSource":${src("preview", preview)},"sources":[1,[${src("1080p", preview)},${src("360p", full(360))},${src("720p", full(720))}]]}""")
        val found = KvsResolver.openPlayerSources(both, pb)
        assertEquals(listOf(720, 360), found.map { it.height })
        assertTrue(found.none { "_preview" in it.url })
        assertEquals(full(720), KvsResolver.pick(found, null)?.url)
        assertFalse(KvsResolver.onlyPreview(both, pb))
        // only a preview: nothing to download, and the reason is named
        val only = island("""{"initialSource":${src("preview", preview)}}""")
        assertTrue(KvsResolver.pageVariants(only, pb).isEmpty())
        assertTrue(KvsResolver.onlyPreview(only, pb))
        assertFalse(KvsResolver.onlyPreview("<html></html>", pb))
        val tag = """<video id="videoplayer" src="$preview"></video>"""
        assertTrue(KvsResolver.videoTagSources(tag, pb).isEmpty())
    }

    @Test fun pageVariantsOrderFlashvarsThenOpenPlayerThenVideoTag() {
        assertEquals(4, KvsResolver.pageVariants(fx("openplayer_video.html"), pb).size)
        val tag = """<video id="videoplayer" src="https://kvs.example.com/get_video/1/a/b/c/c_480p.mp4/?t=1"></video>
            <video src="https://ads.vesexihutunujo.com/ad.mp4"></video>"""
        assertEquals(listOf(480), KvsResolver.pageVariants(tag, pb).map { it.height })
        assertTrue(KvsResolver.pageVariants("<html></html>", pb).isEmpty())
    }

    @Test fun astroPlaylistLinksTitlesAndForwardPagers() {
        val html = fx("openplayer_playlist.html")
        val links = KvsResolver.videoLinks(html, "${pb}?video=clip-1")
        assertEquals(12, links.size)
        assertEquals("${pb}?video=clip-1", links[0].url)
        assertEquals("Example Clip 1", links[0].title)
        assertEquals("Example Clip 12", links[11].title)
        assertEquals(12, KvsResolver.videoLinks(html, "https://kvs.example.com/playlists/21297/example-list/").size)
        val pagers = KvsResolver.pagers(html, "${pb}?video=clip-1")
        assertEquals(listOf("${pb}?page=2&per_page=12", "${pb}?page=3&per_page=12"), pagers.map { it.url })
        assertEquals(listOf(2, 3), pagers.map { it.page })
        assertEquals(listOf("${pb}?page=3&per_page=12"), KvsResolver.pagers(html, "${pb}?page=2&per_page=12", current = 2).map { it.url })
    }

    @Test fun mainMediaFilter() {
        val page = "https://www.kvs.example.com/de/playlists/1/x/"
        val own = "https://kvs.example.com/get_video/1/a/b/c_720p.mp4/?t=1"
        val ad = "https://vesexihutunujo.com/ad.mp4"
        val cdn = "https://cdn.other.test/clip.mp4"
        assertEquals(listOf(own), SniffFilter.mainCandidates(listOf(ad, cdn, own), page))
        assertEquals(listOf(cdn), SniffFilter.mainCandidates(listOf(ad, cdn), page))
        assertTrue(SniffFilter.isMediaUrl(own))
        assertEquals(own, BrowserCompat.chooseRecorded(listOf(ad, cdn, own), pageUrl = page))
        assertEquals("example.co.uk", SniffFilter.siteOf("https://a.b.example.co.uk/x"))
    }
}
