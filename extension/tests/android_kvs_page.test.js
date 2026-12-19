import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
await import("../kvs.js");
const page = require("../../android/app/src/main/assets/kvs_page.js");

const player = (name, extra = "") =>
  `<html><script>var ${name} = { video_title: 'Ruth', license_code: '$518744617311584', video_url: 'https://cdn.x.com/get_file/1/a_480p.mp4/', video_url_text: '480p', video_alt_url: 'https://cdn.x.com/get_file/1/a_720p.mp4/', video_alt_url_text: '720p' };
kt_player('kt_player', 'p.swf', '100%', '100%', ${name});</script>${extra}</html>`;

test("single page: flashvars read from the live window by the kt_player argument name", () => {
  const html = player("t32be50d80e");
  const doc = { title: "T", getElementsByTagName: () => [{ src: "", textContent: html.replace(/<\/?[a-z]+>/g, "") }] };
  const win = { location: { href: "https://www.playlist-site.example/videos/sample-video/" }, t32be50d80e: { video_url: "https://cdn.x.com/live.mp4", video_title: "Live" } };
  const p = page.singlePayload(win, doc);
  assert.equal(p.items[0].title, "Live");
  assert.equal(p.items[0].referer, win.location.href);
});

test("single page: falls back to parsing script text", () => {
  const html = player("abc123");
  const doc = { title: "T", getElementsByTagName: () => [{ src: "", textContent: html }] };
  const p = page.singlePayload({ location: { href: "https://s.test/videos/x/" } }, doc);
  assert.deepEqual(p.items[0].variants.map((v) => v.height), [720, 480]);
});

test("listing crawl: pages, videos, failures skipped", async () => {
  const card = (id) => `<a href="/videos/${id}/clip-${id}/" title="Clip ${id}">x</a>`;
  const pages = {
    "https://s.test/models/a/": `${card(1)}${card(2)}<a rel="next" href="/models/a/2/">n</a>`,
    "https://s.test/models/a/2/": `${card(3)}`,
    "https://s.test/videos/1/clip-1/": player("v1"),
    "https://s.test/videos/2/clip-2/": "<html>nothing</html>",
    "https://s.test/videos/3/clip-3/": player("v3"),
  };
  const out = await page.crawlListing({
    html: pages["https://s.test/models/a/"],
    pageUrl: "https://s.test/models/a/",
    fetchText: async (u) => pages[u] ?? Promise.reject(new Error("404")),
    sleep: async () => {},
    progress: () => {},
  });
  assert.deepEqual(out.items.map((i) => i.title), ["Clip 1", "Clip 3"]);
});

test("playlist ?video= page: the crawl reads each selected video's flashvars", async () => {
  const list = "https://s.test/playlists/1/mix/";
  const html = `<a href="/playlists/1/mix/?video=one" title="One">1</a><a href="/playlists/1/mix/?video=two" title="Two">2</a>`;
  const out = await page.crawlListing({
    html,
    pageUrl: `${list}?video=one`,
    fetchText: async (u) => ({ [`${list}?video=one`]: player("a1"), [`${list}?video=two`]: player("a2") })[u] ?? Promise.reject(new Error("404")),
    sleep: async () => {},
    progress: () => {},
  });
  assert.deepEqual(out.items.map((i) => i.title), ["One", "Two"]);
  assert.equal(out.items[1].referer, `${list}?video=two`);
});
