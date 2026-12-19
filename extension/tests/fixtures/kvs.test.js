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
  assert.ok(K.isChallenge("<html></html>", 403));
  assert.ok(K.isChallenge("<noscript>enable js</noscript>", 200));
  assert.ok(!K.isChallenge(fixture("listing.html"), 200));
  assert.ok(!K.isChallenge("<html>" + "x".repeat(5000) + "</html>", 200));
});

test("fileName strips unsafe characters", () => {
  assert.equal(K.fileName('a/b:c?"d'), "a b c d.mp4");
  assert.equal(K.fileName(""), "video.mp4");
});
