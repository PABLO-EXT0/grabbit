import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { classify, listed, MAX_REFS, pickItem, references } from "../detect.js";

const fixture = (name) => readFileSync(new URL(`fixtures/${name}`, import.meta.url), "utf8");
const BASE = "https://a.test/v/";

/** What the extension stores after a response: the item, with its refs if it is a manifest. */
function detected(name, type, text) {
  const url = new URL(name, BASE).href;
  const item = classify({
    url,
    statusCode: 200,
    responseHeaders: [{ name: "Content-Type", value: type }, { name: "Content-Length", value: "500000" }],
  });
  return text ? { ...item, refs: references(fixture(text), url, item.kind) } : item;
}
const urls = (items) => items.map((i) => i.url.replace(BASE, ""));
const hls = (name, text) => detected(name, "application/vnd.apple.mpegurl", text);

test("an HLS page lists the master and separate media only", () => {
  const items = [
    hls("master.m3u8", "master.m3u8"),
    hls("playlist_v-144p.m3u8", "video.m3u8"),
    hls("playlist_a-eng.m3u8", "audio.m3u8"),
    hls("playlist_s-el.webvtt.m3u8"),
    detected("v-144p.mp4", "video/mp4"),
    detected("a-eng.mp4", "video/mp4"),
    detected("trailer.mp4", "video/mp4"),
    detected("https://b.test/other.m3u8", "application/x-mpegurl"),
  ];
  assert.deepEqual(urls(listed(items)), ["master.m3u8", "trailer.mp4", "https://b.test/other.m3u8"]);
});

test("a DASH page lists the manifest, not its video and audio files", () => {
  const items = [
    detected("stream.mpd", "application/dash+xml", "stream.mpd"),
    detected("v-144p-vp9.webm", "video/webm"),
    detected("a-eng-opus.webm?x=1&y=2", "video/webm"),
    detected("clip.webm", "video/webm"),
  ];
  assert.deepEqual(urls(listed(items)), ["stream.mpd", "clip.webm"]);
});

test("nothing is hidden without a manifest that names it", () => {
  const plain = [detected("a.mp4", "video/mp4"), detected("b.webm", "video/webm")];
  assert.deepEqual(listed(plain), plain);
  // an unread manifest (the fetch failed) hides nothing
  const unread = [hls("master.m3u8"), ...plain, hls("playlist_v-144p.m3u8")];
  assert.deepEqual(listed(unread), unread);
});

test("references follow BaseURL directories", () => {
  const mpd = "<MPD><BaseURL>https://cdn.test/f/</BaseURL><Period><BaseURL>p/</BaseURL>" +
    "<BaseURL>v.mp4</BaseURL></Period></MPD>";
  assert.ok(references(mpd, `${BASE}m.mpd`, "dash").includes("https://cdn.test/f/p/v.mp4"));
});

test("references skip segments, itself, junk and non-playlists, and are capped", () => {
  const url = `${BASE}m.m3u8`;
  const text = "#EXTM3U\nm.m3u8\n1.ts\n2.m4s?t=1\ndata:video/mp4,x\nhttp://[bad\nok.mp4#t=1\nok.mp4";
  assert.deepEqual(references(text, url, "hls"), [`${BASE}ok.mp4`]);
  assert.deepEqual(references("Not Found", url, "hls"), []);
  const many = "#EXTM3U\n" + Array.from({ length: 900 }, (_, i) => `${i}.mp4`).join("\n");
  assert.equal(references(many, url, "hls").length, MAX_REFS);
});

test("the video button skips hidden files unless one is the video's own source", () => {
  const items = [
    detected("v-144p.mp4", "video/mp4"),
    hls("playlist_v-144p.m3u8", "video.m3u8"),
    hls("master.m3u8", "master.m3u8"),
  ];
  assert.equal(pickItem(items, "blob:x").url, `${BASE}master.m3u8`);
  assert.equal(pickItem(items, `${BASE}v-144p.mp4`).url, `${BASE}v-144p.mp4`);
});
