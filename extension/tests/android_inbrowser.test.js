import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
await import("../kvs.js");
const page = require("../../android/app/src/main/assets/extensions/grabbit/kvs_page.js");

const PAGE = "https://playlist-site.example/playlists/1/x/?video=a";
const island = (srcs) => {
  const props = { sources: [1, srcs.map(([n, u]) => [0, { name: [0, n], src: [0, u] }])] };
  return `<astro-island component-url="/OpenPlayer.js" props="${JSON.stringify(props).replace(/"/g, "&quot;")}"></astro-island>`;
};
const FILE = Uint8Array.from({ length: 5000 }, (_, i) => i % 251);

function harness({ ignoreRange = false, status = 200, restart = false } = {}) {
  const log = { urls: [], ranges: [], chunks: [], begin: null, end: null, mints: 0 };
  const fetch = async (url, init = {}) => {
    if (url.includes("?video=")) {
      log.mints++;
      const html = island([["720p", `https://playlist-site.example/get_video/1/t${log.mints}/720.mp4/`], ["360p", "https://playlist-site.example/get_video/1/t/360.mp4/"]]);
      return new Response(html, { status: 200, headers: { "content-type": "text/html" } });
    }
    log.urls.push(url);
    const range = init.headers?.Range;
    log.ranges.push(range);
    if (status !== 200 && status !== 206) return new Response("no", { status, headers: { "content-type": "text/html" } });
    const m = /bytes=(\d+)-(\d+)/.exec(range);
    if (ignoreRange) return new Response(FILE, { status: 200, headers: { "content-type": "video/mp4", "content-length": String(FILE.length) } });
    const a = +m[1], b = Math.min(+m[2], FILE.length - 1);
    return new Response(FILE.slice(a, b + 1), { status: 206, headers: { "content-type": "video/mp4", "content-range": `bytes ${a}-${b}/${FILE.length}` } });
  };
  const bridge = {
    begin: (i) => { log.begin = i; return restart ? "restart" : "ok"; },
    chunk: async (off, u8, total, done) => { log.chunks.push({ off, len: u8.length, total, done, bytes: u8 }); },
    end: (r) => { log.end = r; },
  };
  return { log, d: (opts) => ({ opts: { jobId: 1, nonce: "n", pageUrl: PAGE, maxHeight: 720, offset: 0, chunk: 2000, ...opts }, fetch, origin: "https://playlist-site.example", bridge }) };
}
const joined = (log) => Buffer.concat(log.chunks.map((c) => Buffer.from(c.bytes)));

test("helpers: range header, content-range, base64, pick", () => {
  assert.equal(page.rangeHeader(0, 2000, 5000), "bytes=0-1999");
  assert.equal(page.rangeHeader(4000, 2000, 5000), "bytes=4000-4999");
  assert.deepEqual(page.parseContentRange("bytes 0-1/5"), { start: 0, end: 1, total: 5 });
  assert.equal(page.parseContentRange("bytes 0-1/*").total, -1);
  assert.equal(page.parseContentRange("junk"), null);
  const u8 = Uint8Array.from({ length: 70000 }, (_, i) => i % 256);
  assert.equal(page.bytesToBase64(u8), Buffer.from(u8).toString("base64"));
  const v = [{ url: "a", height: 1080 }, { url: "b", height: 720 }, { url: "c", height: 360 }];
  assert.equal(page.pickFresh(v, 720).url, "b");
  assert.equal(page.pickFresh(v, 100).url, "c");
  assert.equal(page.pickFresh(v, 0).url, "a");
});

test("ranged download: fresh url at best height <= max, 2000-byte chunks, in order", async () => {
  const h = harness();
  const r = await page.downloadInPage(h.d());
  assert.equal(r.ok, true);
  assert.deepEqual(h.log.chunks.map((c) => [c.off, c.len, c.done]), [[0, 2000, false], [2000, 2000, false], [4000, 1000, true]]);
  assert.deepEqual(joined(h.log), Buffer.from(FILE));
  assert.ok(h.log.urls.every((u) => u.includes("/get_video/1/t1/720.mp4/")));
  assert.equal(h.log.begin.total, 5000);
  assert.equal(h.log.end.chunks, 3);
});

test("resume from an offset", async () => {
  const h = harness();
  const r = await page.downloadInPage(h.d({ offset: 4000 }));
  assert.equal(r.ok, true);
  assert.equal(h.log.ranges[0], "bytes=4000-5999");
  assert.deepEqual(h.log.chunks.map((c) => [c.off, c.len]), [[4000, 1000]]);
});

test("server that ignores Range: stream, skipping the resumed part", async () => {
  const h = harness({ ignoreRange: true });
  const r = await page.downloadInPage(h.d({ offset: 1000 }));
  assert.equal(r.ok, true);
  assert.equal(h.log.chunks[0].off, 1000);
  assert.deepEqual(joined(h.log), Buffer.from(FILE.slice(1000)));
  assert.equal(h.log.chunks.at(-1).done, true);
});

test("403 reports status and error, never throws", async () => {
  const h = harness({ status: 403 });
  const r = await page.downloadInPage(h.d());
  assert.equal(r.ok, false);
  assert.equal(r.status, 403);
  assert.equal(r.stage, "media");
  assert.equal(h.log.end.status, 403);
});

test("restart verdict re-fetches from 0", async () => {
  const h = harness({ restart: true });
  const r = await page.downloadInPage(h.d({ offset: 2000 }));
  assert.equal(r.ok, true);
  assert.equal(h.log.chunks[0].off, 0);
  assert.deepEqual(joined(h.log), Buffer.from(FILE));
});

test("a page on another site is refused", async () => {
  const h = harness();
  const d = h.d({ pageUrl: "https://evil.test/x" });
  const r = await page.downloadInPage(d);
  assert.equal(r.ok, false);
  assert.match(r.error, /not on this site/);
});
