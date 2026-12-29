import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import "../kvs.js";

const K = globalThis.GrabbitKVS;
const fixture = (name) => readFileSync(new URL(`./fixtures/kvs/${name}`, import.meta.url), "utf8");
const LICENSE = "$518744617311584";
const SCRAMBLED =
  "function/0/https://st1.example.com/get_file/7/0123456789abcdef0123456789abcdef/12000/12345/12345_720p.mp4/";

test("decodeUrl matches the reference vector", () => {
  assert.equal(
    K.decodeUrl(SCRAMBLED, LICENSE),
    "https://st1.example.com/get_file/7/69a8f4564fd83dcb773c12be1509ae20/12000/12345/12345_720p.mp4/",
  );
});

test("decodeUrl leaves plain URLs alone", () => {
  assert.equal(K.decodeUrl("https://a.example/x.mp4", LICENSE), "https://a.example/x.mp4");
});

test("parseFlashvars reads single, double and bare keys and escapes", () => {
  const f = K.parseFlashvars(fixture("video.html"));
  assert.equal(f.video_id, "12345");
  assert.equal(f.video_title, 'It\'s a "test"');
  assert.equal(f.video_alt_url_text, "480p");
  assert.equal(f.video_alt_url2, "https://st1.example.com/get_file/1080.mp4/");
  assert.equal(f.preview_url, "x.jpg");
  assert.equal(K.parseFlashvars("<html>none</html>"), null);
});

test("variants are decoded and sorted best first", () => {
  const v = K.variants(K.parseFlashvars(fixture("video.html")));
  assert.deepEqual(v.map((x) => x.height), [1080, 720, 480]);
  assert.equal(v[1].url, "https://st1.example.com/get_file/7/69a8f4564fd83dcb773c12be1509ae20/12000/12345/12345_720p.mp4/");
  assert.equal(v[0].label, "1080p HD");
});

test("height falls back to the URL", () => {
  const v = K.variants({ video_url: "https://a.example/get_file/x_360p.mp4/" });
  assert.equal(v[0].height, 360);
});

test("isVideoPage needs the path and the player", () => {
  assert.ok(K.isVideoPage("https://k.example/de/videos/12345/slug/", fixture("video.html")));
  assert.ok(!K.isVideoPage("https://k.example/de/creators/anna/", fixture("video.html")));
  assert.ok(!K.isVideoPage("https://k.example/videos/1/x/", "<html></html>"));
});

test("videoLinks: order, dedupe by id, titles", () => {
  const links = K.videoLinks(fixture("listing.html"), "https://kvs.example/de/creators/anna/?per_page=128");
  assert.deepEqual(links.map((l) => l.id), ["101", "102", "103"]);
  assert.equal(links[0].title, "First & Clip");
  assert.equal(links[0].url, "https://kvs.example/de/videos/101/first-clip/");
  assert.equal(links[1].title, "Second clip");
  assert.equal(links[2].title, "Third");
});

test("isListing on a creators page", () => {
  assert.ok(K.isListing("https://kvs.example/de/creators/anna/?per_page=128", fixture("listing.html")));
  assert.ok(!K.isListing("https://kvs.example/de/creators/anna/", "<html></html>"));
});

test("pagers: rel=next, pagination links and the ajax URL", () => {
  const base = "https://kvs.example/de/creators/anna/?per_page=128";
  const urls = K.pagers(fixture("listing.html"), base);
  assert.equal(urls[0], "https://kvs.example/de/creators/anna/?per_page=128&from=2");
  assert.ok(urls.includes("https://kvs.example/de/creators/anna/?per_page=128"));
  const ajax = new URL(urls.find((u) => u.includes("mode=async")));
  assert.equal(ajax.pathname, "/de/creators/anna/");
  assert.equal(ajax.searchParams.get("function"), "get_block");
  assert.equal(ajax.searchParams.get("block_id"), "list_videos_common");
  assert.equal(ajax.searchParams.get("sort_by"), "post_date");
  assert.equal(ajax.searchParams.get("from"), "2");
});

test("pagers treats + as a separator", () => {
  const html = '<a data-action="ajax" data-block-id="b" data-parameters="sort_by:title+from_videos:3">n</a>';
  const [url] = K.pagers(html, "https://k.example/categories/x/");
  assert.equal(new URL(url).searchParams.get("from_videos"), "3");
  assert.equal(new URL(url).searchParams.get("sort_by"), "title");
});

test("isChallenge", () => {
  assert.ok(K.isChallenge("<html><title>Just a moment...</title></html>", 200));
  assert.ok(!K.isChallenge("<html></html>", 403)); // a bare 403 is not a browser check
  assert.ok(!K.isChallenge("<p>Our weekly challenge</p>", 200));
  assert.ok(!K.isChallenge("<p>challenge</p>" + "x".repeat(60000), 403));
  assert.ok(K.isChallenge("<p>Please solve the challenge</p>", 403));
  assert.ok(K.isChallenge('<link href="/.bunny-shield/a.css">', 200));
  assert.ok(K.isChallenge("<noscript>enable js</noscript>", 403));
  assert.ok(!K.isChallenge(fixture("listing.html"), 200));
  assert.ok(!K.isChallenge("<html>" + "x".repeat(5000) + "</html>", 200));
});

test("fileName strips unsafe characters", () => {
  assert.equal(K.fileName('a/b:c?"d'), "a b c d.mp4");
  assert.equal(K.fileName(""), "video.mp4");
});

// --- real pages (kvs-demo.com; playlist-site.example is a Bunny Shield challenge) ---
const VIDEO_URL = "https://www.kvs-demo.com/video/2188/easy/";
const LIST_URL = "https://www.kvs-demo.com/playlists/1/pop/";
const FRAGMENT_URL = `${LIST_URL}?mode=async&function=get_block&block_id=playlist_view_playlist_view&sort_by=added2fav_date&from=2`;

test("real video page: random flashvars name gives 480/720/1080", () => {
  const html = fixture("real_video.html");
  assert.ok(K.isVideoPage(VIDEO_URL, html));
  assert.ok(!K.isListing(VIDEO_URL, html), "related links must not make it a listing");
  const flash = K.parseFlashvars(html);
  assert.equal(flash.video_title, "Easy");
  assert.deepEqual(K.variants(flash, VIDEO_URL).map((v) => v.height), [1080, 720, 480]);
});

test("flashvars: fallbacks when the player call or var name differ", () => {
  assert.equal(K.parseFlashvars("var flashvars = { video_url: 'https://a.example/x_360p.mp4/' };").video_url, "https://a.example/x_360p.mp4/");
  assert.equal(K.parseFlashvars("var q = { video_url: 'https://a.example/y.mp4/' };").video_url, "https://a.example/y.mp4/");
  assert.equal(K.parseFlashvars("var other = { a: 'b' }; kt_player('x', 'y', '1', '2', other);").a, "b");
});

test("real playlist page: real titles and a correct ajax pager", () => {
  const html = fixture("real_playlist.html");
  const links = K.videoLinks(html, LIST_URL);
  assert.ok(links.length >= 6);
  assert.deepEqual(links.slice(0, 3).map((l) => l.title), ["Easy", "Attention", "Ciara - Speechless"]);
  assert.ok(links.every((l) => !/^(?:image|thumb)$/i.test(l.title)));
  assert.deepEqual(K.pagers(html, LIST_URL), [
    `${LIST_URL}?mode=async&function=get_block&block_id=playlist_view_playlist_view&sort_by=added2fav_date&from=2`,
  ]);
});

test("real playlist page 2 fragment: no duplicates, back, login or member links", () => {
  const html = fixture("real_playlist_p2.html");
  assert.equal(K.currentPage(FRAGMENT_URL), 2);
  assert.deepEqual(K.pagers(html, LIST_URL, FRAGMENT_URL), []);
  // even if the caller passes the fragment URL as the base, no params are duplicated
  for (const url of K.pagers(html.replace(/from:1\b/g, "from:3"), FRAGMENT_URL)) {
    const q = new URL(url).searchParams;
    for (const k of ["mode", "function", "block_id", "from"]) assert.equal(q.getAll(k).length, 1, k);
    assert.equal(q.get("from"), "3");
  }
  assert.ok(K.videoLinks(html, LIST_URL).every((l) => l.title.length > 5));
});

test("pagers: zero-padded numbers are normalised, other hosts and login links dropped", () => {
  const html =
    '<a data-action="ajax" data-block-id="b" data-parameters="from:03">3</a>' +
    '<ul class="pagination"><a href="/login-required/">x</a><a href="https://evil.example/p/2/">y</a><a href="/members/9/">m</a><a href="/playlists/1/pop/2/">2</a></ul>';
  assert.deepEqual(K.pagers(html, LIST_URL), [
    "https://www.kvs-demo.com/playlists/1/pop/2/",
    `${LIST_URL}?mode=async&function=get_block&block_id=b&from=3`,
  ]);
});

test("real model page: nine videos with titles, no pager", () => {
  const html = fixture("real_model.html");
  const url = "https://www.kvs-demo.com/models/beyonce/";
  const links = K.videoLinks(html, url);
  assert.equal(links.length, 9);
  assert.ok(links.every((l) => l.url.startsWith("https://www.kvs-demo.com/video/") && l.title !== "image"));
  assert.ok(K.isListing(url, html));
  assert.deepEqual(K.pagers(html, url), []);
});

test("real playlist-site page is a bot challenge", () => {
  const html = fixture("real_playlist_site.html");
  assert.ok(K.isChallenge(html, 403));
  assert.ok(K.isChallenge(html, 200));
  assert.ok(!K.isVideoPage("https://playlist-site.example/videos/1/x/", html));
});

test("back and first links are not pagers", () => {
  const html =
    '<div class="pagination"><a class="first" href="/de/creators/a/?from=1">1</a>' +
    '<a rel="prev" href="/de/creators/a/?from=2">2</a><a class="prev" href="/de/creators/a/?from=2">p</a>' +
    '<a href="/de/creators/a/?from=4">4</a></div>';
  const url = "https://s.test/de/creators/a/?from=3";
  assert.deepEqual(K.pagers(html, url, url), ["https://s.test/de/creators/a/?from=4"]);
});

test("playlist ?video= links are videos, ?page= and video= are never mixed up", () => {
  const base = "https://kvs.test/playlists/10001/some-list/?video=first-clip";
  const html = `<a href="/playlists/10001/some-list/?video=first-clip" title="First clip">x</a>
    <a href="https://kvs.test/playlists/10001/some-list/?video=second-clip&utm=1"><strong class="title">Second clip</strong></a>
    <a href="/playlists/10001/some-list/?video=first-clip">again</a>
    <a href="/playlists/999/other/?video=elsewhere">o</a>
    <a rel="next" href="/playlists/10001/some-list/?page=2">n</a>
    <a class="next" href="/playlists/10001/some-list/?video=third-clip"></a>
    <div class="pagination"><a href="/playlists/10001/some-list/?page=3">3</a></div>`;
  const links = globalThis.GrabbitKVS.videoLinks(html, base);
  assert.deepEqual(links.map((l) => l.url), [
    "https://kvs.test/playlists/10001/some-list/?video=first-clip",
    "https://kvs.test/playlists/10001/some-list/?video=second-clip",
    "https://kvs.test/playlists/10001/some-list/?video=third-clip",
  ]);
  assert.deepEqual(links.map((l) => l.title), ["First clip", "Second clip", "third clip"]);
  assert.deepEqual(globalThis.GrabbitKVS.pagers(html, base), [
    "https://kvs.test/playlists/10001/some-list/?page=2",
    "https://kvs.test/playlists/10001/some-list/?page=3",
  ]);
  assert.equal(globalThis.GrabbitKVS.playlistVideo(base), "first-clip");
  assert.equal(globalThis.GrabbitKVS.playlistVideo("https://kvs.test/playlists/10001/some-list/"), "");
});

// ---- Astro OpenPlayer pages (synthetic fixtures mirroring the playlist site's structure) ----------------------

const PB = "https://kvs.example.com/de/playlists/21297/example-list/";

test("openPlayerSources decodes Astro tuples and HTML escapes, best first, never the vast link", () => {
  const found = K.openPlayerSources(fixture("openplayer_video.html"), PB);
  assert.deepEqual(found.map((v) => v.height), [1080, 720, 480, 360]);
  assert.deepEqual(found.map((v) => v.label), ["1080p", "720p", "480p", "360p"]);
  assert.ok(found.every((v) => v.url.startsWith("https://kvs.example.com/get_video/28/")));
  assert.ok(found.every((v) => !/vast|vesexihutunujo/.test(v.url)));
  assert.match(found[0].url, /484231_1080p\.mp4\/\?v-acctoken=FAKE1080&v-exp=1$/); // &amp; unescaped
  assert.match(found[2].url, /\/484231\.mp4\//); // bare name: height from the label
});

test("openPlayerSources falls back to initialSource, ignores other islands and bad JSON", () => {
  const props = JSON.stringify({ initialSource: [0, "https://kvs.example.com/get_video/1/a/b/c/c_720p.mp4/?t=1"], vastUrl: [0, "https://x.vesexihutunujo.com/v"] });
  const tag = (name, p) => `<astro-island component-url="/_astro/${name}.js" props='${p}'></astro-island>`;
  assert.deepEqual(K.openPlayerSources(tag("OpenPlayer.x", props)).map((v) => v.height), [720]);
  assert.deepEqual(K.openPlayerSources(tag("Other.x", props)), []);
  assert.deepEqual(K.openPlayerSources(tag("OpenPlayer.x", "{not json")), []);
  const onlyVast = JSON.stringify({ sources: [1, [[0, { src: [0, "https://ads.vesexihutunujo.com/a.mp4"] }]]] });
  assert.deepEqual(K.openPlayerSources(tag("OpenPlayer.x", onlyVast)), []);
});

test("resolve: flashvars first, then OpenPlayer, then the <video> tag", () => {
  const op = K.resolve(fixture("openplayer_video.html"), PB);
  assert.equal(op.via, "openplayer");
  assert.equal(op.title, "Example Clip & More");
  assert.equal(op.variants.length, 4);
  const flash = K.resolve(fixture("video.html"), "https://site.test/videos/2/x/");
  assert.equal(flash.via, "flashvars");
  const tag = K.resolve(`<video id="videoplayer" src="https://kvs.example.com/get_video/1/a/b/c/c_480p.mp4/?t=1"></video>
    <video src="https://ads.vesexihutunujo.com/ad.mp4"></video>`, PB);
  assert.equal(tag.via, "videotag");
  assert.deepEqual(tag.variants.map((v) => v.height), [480]);
  assert.equal(K.resolve("<html></html>", PB).variants.length, 0);
});

test("isVideoPage accepts an OpenPlayer ?video= page; the playlist is also a listing", () => {
  const html = fixture("openplayer_playlist.html");
  assert.equal(K.isVideoPage(`${PB}?video=clip-1`, html), true);
  assert.equal(K.isListing(`${PB}?video=clip-1`, html), true);
  assert.equal(K.isVideoPage("https://kvs.example.com/de/models/x/", "<html></html>"), false);
});

test("isMainMedia: same site and /get_video/, /get_file/ or .mp4 only; ad hosts never", () => {
  const page = "https://www.kvs.example.com/de/playlists/1/x/";
  assert.equal(K.isMainMedia("https://kvs.example.com/get_video/1/a/b/c/c.mp4/?t=1", page), true);
  assert.equal(K.isMainMedia("https://cdn.kvs.example.com/get_file/1/a/b.mp4", page), true);
  assert.equal(K.isMainMedia("https://kvs.example.com/files/clip.mp4", page), true);
  assert.equal(K.isMainMedia("https://kvs.example.com/files/clip.jpg", page), false);
  assert.equal(K.isMainMedia("https://other.test/get_video/1/a.mp4", page), false);
  assert.equal(K.isMainMedia("https://vesexihutunujo.com/get_video/a.mp4", page), false);
  assert.equal(K.siteOf("https://a.b.example.co.uk/x"), "example.co.uk");
});

test("videoLinks on an Astro playlist: all 12 items incl. the active one, titles from span or img alt", () => {
  const html = fixture("openplayer_playlist.html");
  const links = K.videoLinks(html, `${PB}?video=clip-1`);
  assert.equal(links.length, 12);
  assert.equal(links[0].url, `https://kvs.example.com/de/playlists/21297/example-list/?video=clip-1`);
  assert.equal(links[0].title, "Example Clip 1");
  assert.equal(links[11].title, "Example Clip 12");
  // the same list under another locale prefix is still the same playlist
  assert.equal(K.videoLinks(html, "https://kvs.example.com/playlists/21297/example-list/").length, 12);
  const alt = K.videoLinks(`<a href="/playlists/1/x/?video=s"><img alt="From alt"></a>`, "https://kvs.example.com/playlists/1/x/");
  assert.equal(alt[0].title, "From alt");
});

test("pagers: Go to page N links go forward only, keep per_page, drop ?video=", () => {
  const html = fixture("openplayer_playlist.html");
  const url = `${PB}?video=clip-1`;
  assert.deepEqual(K.pagers(html, url, url), [
    `${PB}?page=2&per_page=12`,
    `${PB}?page=3&per_page=12`,
  ]);
  // on page 2, page 2 itself and earlier are not followed
  const p2 = `${PB}?page=2&per_page=12`;
  assert.deepEqual(K.pagers(html, p2, p2), [`${PB}?page=3&per_page=12`]);
  assert.ok(K.pagers(html, url, url).every((u) => !u.includes("video=")));
});

// ---- Astro-like profile pages: slug-only video links, pagers ----

const PROFILE = "https://kvs.example.com/de/onlyfans-creators/jane-doe/";
const card = (slug, title) => `<a class="_card_x" href="/de/videos/${slug}/"><img alt="${title}"><span class="_title_x">${title}</span></a>`;
const profileHtml = (extra = "", page = 1) => `<html><body>
  <astro-island component-url="/_astro/Header.js" props="{}"></astro-island>
  <a href="${PROFILE}">Profile</a>
  <a href="/de/videos/">All videos</a><a href="/de/videos/page/2/">p2</a><a href="/de/videos/popular/">Popular</a>
  <a href="/de/categories/amateur/">Amateur</a>
  ${card("first-clip", "First clip")}${card("second-clip", "Second clip")}${card("first-clip", "First clip again")}
  <a href="https://other.test/de/videos/foreign/">x</a>
  <nav><a aria-label="Go to page 1" href="${PROFILE}">1</a>
  <a aria-label="Go to page 2" href="${PROFILE}?page=2">2</a><a aria-label="Go to page 3" href="${PROFILE}?page=3">3</a></nav>
  ${extra}</body></html>`;

test("onlyfans-creators and users are listing paths", () => {
  assert.equal(K.isListingPath("/de/onlyfans-creators/jane-doe/"), true);
  assert.equal(K.isListingPath("/users/jane/"), true);
  assert.equal(K.isListingPath("/de/videos/some-slug/"), false);
});

test("videoLinks: slug-only links on a profile page, deduped, current page and non-video links excluded", () => {
  const links = K.videoLinks(profileHtml(), PROFILE);
  assert.deepEqual(links.map((l) => l.id), ["slug:first-clip", "slug:second-clip"]);
  assert.equal(links[0].url, "https://kvs.example.com/de/videos/first-clip/");
  assert.equal(links[1].title, "Second clip");
  assert.ok(K.isListing(PROFILE, profileHtml()));
});

test("slug links need a listing path or a player/KVS marker, and never count on a video page", () => {
  const html = `<a href="/videos/a-1/">A</a><a href="/videos/b-2/">B</a>`;
  assert.equal(K.videoLinks(html, "https://s.test/about/").length, 0);
  const island = `<astro-island component-url="/_astro/OpenPlayer.x.js" props="{}"></astro-island>`;
  assert.equal(K.videoLinks(island + html, "https://s.test/about/").length, 2);
  assert.equal(K.videoLinks(html, "https://s.test/tags/x/").length, 2);
  assert.equal(K.videoLinks(island + html, "https://s.test/de/videos/current-clip/").length, 0);
});

test("pagers: Go to page N, ?page=N, /page/N/ and rel=next, forward only", () => {
  assert.deepEqual(K.pagers(profileHtml(), PROFILE), [`${PROFILE}?page=2`, `${PROFILE}?page=3`]);
  assert.deepEqual(K.pagers(profileHtml(), PROFILE, `${PROFILE}?page=2`), [`${PROFILE}?page=3`]);
  const plain = `<a href="/de/onlyfans-creators/jane-doe/page/2/">2</a><a href="/de/onlyfans-creators/jane-doe/page/3/">3</a><a href="/de/onlyfans-creators/other/page/2/">o</a>`;
  assert.deepEqual(K.pagers(plain, PROFILE), [`${PROFILE}page/2/`, `${PROFILE}page/3/`]);
  assert.deepEqual(K.pagers(plain, PROFILE, `${PROFILE}page/2/`), [`${PROFILE}page/3/`]);
  assert.deepEqual(K.pagers(`<link rel="next" href="${PROFILE}?page=2">`, PROFILE), [`${PROFILE}?page=2`]);
});

// ---- previews are never the video -------------------------------------------------------------------

const PREVIEW_URL = "https://kvs.example.com/get_video/12/0123456789abcdef0123456789abcdef/205000/205555/205555_preview.mp4/";
const island = (props) =>
  `<astro-island component-url="/_astro/OpenPlayer.x.js" props='${JSON.stringify(props).replace(/'/g, "&#39;")}'></astro-island>`;
const src = (name, url) => [0, { name: [0, name], src: [0, url] }];
const full = (h) => `https://kvs.example.com/get_video/12/0123456789abcdef0123456789abcdef/205000/205555/205555_${h}p.mp4/`;

test("isPreviewUrl spots preview/trailer/thumb clips by name, not full videos", () => {
  assert.ok(K.isPreviewUrl(PREVIEW_URL));
  assert.ok(K.isPreviewUrl("https://x.test/a/clip-trailer.mp4"));
  assert.ok(!K.isPreviewUrl(full(1080)));
  assert.ok(!K.isPreviewUrl("https://x.test/get_video/1/2/3/4/4.mp4/?ref=preview"));
});

test("a page with a preview and full sources picks the full video", () => {
  const html = island({
    initialSource: src("preview", PREVIEW_URL),
    sources: [1, [src("preview", PREVIEW_URL), src("360p", full(360)), src("1080p", full(1080)), src("720p", full(720))]],
  });
  const found = K.openPlayerSources(html, PB);
  assert.deepEqual(found.map((v) => v.height), [1080, 720, 360]);
  assert.ok(found.every((v) => !K.isPreviewUrl(v.url)));
  assert.equal(K.resolve(html, PB).variants[0].url, full(1080));
});

test("a preview that is listed with a high-looking height still loses", () => {
  const html = island({ sources: [1, [src("1080p", PREVIEW_URL), src("480p", full(480))]] });
  assert.equal(K.resolve(html, PB).variants[0].url, full(480));
});

test("only a preview: nothing to download, and it says so", () => {
  const html = island({ initialSource: src("preview", PREVIEW_URL) });
  const r = K.resolve(html, PB);
  assert.deepEqual(r.variants, []);
  assert.equal(r.onlyPreview, true);
  assert.match(K.PREVIEW_MESSAGE, /preview clip/i);
  assert.equal(K.resolve("<html></html>", PB).onlyPreview, false);
});

test("a <video> tag pointing at the preview is not used", () => {
  const tag = `<video id="videoplayer" src="${PREVIEW_URL}"></video>`;
  assert.deepEqual(K.videoTagSources(tag, PB), []);
  assert.equal(K.resolve(tag, PB).onlyPreview, true);
});

test("a live player with an empty source list offers its storage link, never the page", () => {
  const page = "https://kvs.example.com/videos/a/";
  const html =
    '<astro-island component-url="/VideoPlayer.js" props="{&quot;sources&quot;:[1,[[0,{&quot;src&quot;:[0,&quot;&quot;]}]]]}"></astro-island>';
  assert.deepEqual(K.resolve(html, page).variants, []);
  const live = `${html}<video id="videoplayer" src="https://st1.other.test/remote_control.php?file=a"></video>`;
  assert.deepEqual(K.resolve(live, page).variants.map((v) => v.url), ["https://st1.other.test/remote_control.php?file=a"]);
});
