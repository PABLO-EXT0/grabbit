import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pickItem } from "../detect.js";

const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");

test("manifest.json injects content scripts into all frames including about:blank and origin fallback", () => {
  const manifest = JSON.parse(read("../manifest.json"));
  const cs = manifest.content_scripts[0];
  assert.equal(cs.all_frames, true);
  assert.equal(cs.match_about_blank, true);
  assert.equal(cs.match_origin_as_fallback, true);
});

test("content.js collects videos across open Shadow DOM and relaxes visibility check", () => {
  const content = read("../content.js");
  assert.match(content, /function collectVideos\(/);
  assert.match(content, /\.shadowRoot/);
  assert.match(content, /getComputedStyle\(/);
  assert.match(content, /display\s*===\s*"none"/);
  assert.match(content, /visibility\s*===\s*"hidden"/);
});

test("content.js coordinates child frames and shows universal fallback button on mediaDetected", () => {
  const content = read("../content.js");
  assert.match(content, /__grabbitFrameVideo/);
  assert.match(content, /childFrameActive/);
  assert.match(content, /mediaDetected/);
  assert.match(content, /type:\s*"downloadVideo",\s*src:\s*""/);
  for (const sel of [
    "iframe",
    "#video-player",
    ".responsive-player",
    ".video-player",
    ".video-js",
    ".jwplayer",
    ".plyr",
    ".fp-player",
    '[id*="player"]',
    '[class*="player"]',
  ]) {
    assert.ok(content.includes(sel), `expected fallback selector ${sel}`);
  }
});

test("background.js safely notifies top frame when media is detected", () => {
  const bg = read("../background.js");
  assert.match(bg, /chrome\.tabs\?\.sendMessage\?\.\(tabId,\s*\{\s*type:\s*"mediaDetected",\s*count\s*\},\s*\{\s*frameId:\s*0\s*\}\)/);
});

test("pickItem selects the best non-ad detected stream when src is empty", () => {
  const items = [
    { url: "https://cdn.magsrv.com/ad.mp4", kind: "video", size: 50_000_000 },
    { url: "https://cdn.example.net/small.mp4", kind: "video", size: 2_000_000 },
    { url: "https://cdn.example.net/main.mp4", kind: "video", size: 80_000_000 },
    { url: "https://cdn.example.net/master.m3u8", kind: "hls", size: 1024 },
  ];
  const picked = pickItem(items, "", "https://www.bestjavporn.com/video/sample/");
  assert.equal(picked?.url, "https://cdn.example.net/main.mp4");

  const hlsOnly = [
    { url: "https://cdn.magsrv.com/ad.mp4", kind: "video", size: 50_000_000 },
    { url: "https://cdn.example.net/master.m3u8", kind: "hls", size: 1024 },
  ];
  assert.equal(
    pickItem(hlsOnly, "", "https://www.bestjavporn.com/video/sample/")?.url,
    "https://cdn.example.net/master.m3u8",
  );
});
