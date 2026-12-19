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
  const html = fixture("real_site.html");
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
