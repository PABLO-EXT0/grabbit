import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
await import("../kvs.js");
const page = require("../../android/app/src/main/assets/extensions/grabbit/kvs_page.js");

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

test("listing crawl: reads listing pages only, never a video page", async () => {
  const card = (id) => `<a href="/videos/${id}/clip-${id}/" title="Clip ${id}">x</a>`;
  const pages = {
    "https://s.test/models/a/": `${card(1)}${card(2)}<a rel="next" href="/models/a/2/">n</a>`,
    "https://s.test/models/a/2/": `${card(3)}`,
  };
  const asked = [];
  const out = await page.crawlListing({
    html: pages["https://s.test/models/a/"],
    pageUrl: "https://s.test/models/a/",
    fetchText: async (u) => (asked.push(u), pages[u] ?? Promise.reject(new Error("404"))),
    sleep: async () => {},
    progress: () => {},
  });
  assert.deepEqual(out.items.map((i) => i.title), ["Clip 1", "Clip 2", "Clip 3"]);
  assert.ok(out.items.every((i) => i.permalink && i.variants.length === 0 && i.referer.includes("/videos/")));
  assert.deepEqual(asked, ["https://s.test/models/a/2/"]);
  assert.equal(out.partial, false);
});

test("listing crawl: a failed page is retried after 3 s and 8 s, then reported as partial", async () => {
  const card = (id) => `<a href="/videos/${id}/clip-${id}/" title="Clip ${id}">x</a>`;
  const waits = [];
  let tries = 0;
  const out = await page.crawlListing({
    html: `${card(1)}<a rel="next" href="/models/a/2/">n</a>`,
    pageUrl: "https://s.test/models/a/",
    fetchText: async () => (tries++, Promise.reject(new Error("blocked 403"))),
    sleep: async (ms) => void waits.push(ms),
    progress: () => {},
    limits: { videos: 500, pages: 100, pauseMs: 0 },
  });
  assert.equal(tries, 3);
  assert.deepEqual(waits.filter((w) => w), [3000, 8000]);
  assert.equal(out.items.length, 1);
  assert.equal(out.partial, true);
  assert.equal(out.failedPages, 1);
});

const crawlPages = async (pages) => {
  const asked = [];
  const out = await page.crawlListing({
    html: pages["https://s.test/models/a/"],
    pageUrl: "https://s.test/models/a/",
    fetchText: async (u) => (asked.push(u), pages[u]),
    sleep: async () => {},
    progress: () => {},
  });
  return { asked, titles: out.items.map((i) => i.title) };
};
const card = (id) => `<a href="/videos/${id}/clip-${id}/" title="Clip ${id}">x</a>`;
const next = (n) => `<a rel="next" href="/models/a/${n}/">n</a>`;

test("listing crawl: two pages in a row without new links end the crawl", async () => {
  const { asked, titles } = await crawlPages({
    "https://s.test/models/a/": card(1) + next(2),
    "https://s.test/models/a/2/": card(1) + next(3),
    "https://s.test/models/a/3/": card(1) + next(4),
    "https://s.test/models/a/4/": card(9),
  });
  assert.equal(asked.length, 2);
  assert.deepEqual(titles, ["Clip 1"]);
});

test("listing crawl: one page without new links (a pager the site ignores) does not end it", async () => {
  const { titles } = await crawlPages({
    "https://s.test/models/a/": card(1) + next(2),
    "https://s.test/models/a/2/": card(1) + next(3),
    "https://s.test/models/a/3/": card(2),
  });
  assert.deepEqual(titles, ["Clip 1", "Clip 2"]);
});

test("playlist ?video= page: each selected video becomes a permalink item", async () => {
  const list = "https://s.test/playlists/1/mix/";
  const html = `<a href="/playlists/1/mix/?video=one" title="One">1</a><a href="/playlists/1/mix/?video=two" title="Two">2</a>`;
  const out = await page.crawlListing({
    html,
    pageUrl: `${list}?video=one`,
    fetchText: async () => Promise.reject(new Error("no fetch expected")),
    sleep: async () => {},
    progress: () => {},
  });
  assert.deepEqual(out.items.map((i) => i.title), ["One", "Two"]);
  assert.equal(out.items[1].referer, `${list}?video=two`);
});

test("fallback media: video/source src, .mp4 and get_file URLs, escaped JSON, previews ignored", () => {
  const html = `<video src="https://cdn.x.com/v/full_720p.mp4?t=1"></video>
    <script>var cfg = {"u":"https:\\/\\/st.x.com\\/get_file\\/3\\/abc\\/1\\/2\\/2_480p.mp4\\/","p":"https://st.x.com/a/clip_preview.mp4"};</script>`;
  const item = page.mediaFromHtml(html, "https://s.test/videos/1/x/", "T");
  assert.deepEqual(item.variants.map((v) => v.height), [720, 480]);
  assert.ok(item.variants.every((v) => !/preview/.test(v.url)));
  assert.equal(item.referer, "https://s.test/videos/1/x/");
  assert.equal(page.mediaFromHtml("<html>none</html>", "https://s.test/", ""), null);
});

test("fallback media: function/0/ URL decoded with license_code, not also listed scrambled", () => {
  const K = globalThis.GrabbitKVS;
  const lic = "$518744617311584";
  const scrambled = "function/0/https://st1.example.com/get_file/7/0123456789abcdef0123456789abcdef/12000/12345/12345_720p.mp4/";
  const html = `<script>var f = {license_code: '${lic}', video_url: '${scrambled}'};</script>`;
  const item = page.mediaFromHtml(html, "https://s.test/videos/1/x/", "T");
  assert.equal(item.variants.length, 1);
  assert.equal(item.variants[0].url, K.decodeUrl(scrambled, lic));
});

test("listing pill needs no player fingerprint: 2+ links on a listing/playlist path", () => {
  const links = `<a href="/playlists/9/mix/?video=one">1</a><a href="/playlists/9/mix/?video=two">2</a>`;
  const r = page.listingEarned(links, "https://s.test/playlists/9/mix/?video=one", []);
  assert.equal(r.ok, true);
  assert.equal(r.links.length, 2);
  const cards = `<a href="/videos/1/a/">1</a><a href="/videos/2/b/">2</a>`;
  assert.equal(page.listingEarned(cards, "https://s.test/about/", []).ok, false);
  assert.equal(page.listingEarned(cards, "https://s.test/about/", ["#kt_player"]).ok, true);
  assert.equal(page.listingEarned(`<a href="/videos/1/a/">1</a>`, "https://s.test/models/x/", []).ok, false);
});

test("markers named, path shapes", () => {
  const doc = { querySelector: (q) => (q.includes("kt_player") ? {} : null), getElementsByTagName: () => [] };
  assert.deepEqual(page.kvsMarkers(doc), ["#kt_player"]);
  assert.equal(page.pathShaped("https://s.test/playlists/1/x/?video=a"), true);
  assert.equal(page.pathShaped("https://s.test/blog/"), false);
});

// ---- OpenPlayer (Astro) pages -----------------------------------------------------------------------
import { readFileSync } from "node:fs";
const fx = (name) => readFileSync(new URL(`./fixtures/kvs/${name}`, import.meta.url), "utf8");
const PB = "https://kvs.example.com/de/playlists/21297/example-list/";

test("single OpenPlayer page: the tap uses the island's sources, not the ad", () => {
  const html = fx("openplayer_video.html");
  const doc = { title: "T", getElementsByTagName: () => [], documentElement: { outerHTML: html } };
  const p = page.singlePayload({ location: { href: `${PB}?video=clip-1` } }, doc);
  assert.deepEqual(p.items[0].variants.map((v) => v.height), [1080, 720, 480, 360]);
  assert.equal(p.items[0].via, "openplayer");
  assert.ok(p.items[0].variants.every((v) => !/vesexihutunujo/.test(v.url)));
  assert.equal(page.openPlayerNote(html, PB).text, "openplayer sources found: 4 (1080,720,480,360)");
});

test("OpenPlayer playlist: crawl follows Go to page N forward, lists each ?video= permalink", async () => {
  const first = fx("openplayer_playlist.html");
  const video = fx("openplayer_video.html");
  const seen = [];
  const out = await page.crawlListing({
    html: first,
    pageUrl: `${PB}?video=clip-1`,
    fetchText: async (u) => {
      seen.push(u);
      if (u.includes("page=")) return `<a href="${PB}?video=extra-${/page=(\d)/.exec(u)[1]}" title="Extra">e</a><a href="${PB}?video=extra-b" title="Extra b">e</a>`;
      return video;
    },
    sleep: async () => {},
    progress: () => {},
    limits: { videos: 200, pages: 10, pauseMs: 0 },
  });
  const pages = seen.filter((u) => u.includes("page="));
  assert.deepEqual(pages, [`${PB}?page=2&per_page=12`, `${PB}?page=3&per_page=12`]);
  assert.ok(out.items.every((i) => i.permalink));
  assert.equal(out.items.length, 12 + 3); // 12 on the page, 2 + 1 distinct from pages 2 and 3
  assert.equal(out.items[0].title, "Example Clip 1");
  assert.equal(page.listingEarned(first, `${PB}?video=clip-1`, []).ok, true);
});

test("mediaFromHtml: the page's own /get_video/ file beats an ad host's mp4", () => {
  const html = `<video src="https://ads.vesexihutunujo.com/a_1080p.mp4"></video><script>var u="https://kvs.example.com/get_video/1/a/b/c/c_720p.mp4/?t=1"</script>`;
  const item = page.mediaFromHtml(html, `${PB}?video=x`, "T");
  assert.deepEqual(item.variants.map((v) => v.height), [720]);
});

// ---- creator profile without a locale prefix (synthetic, fake tokens) ----
const PROFILE_PLAIN = "https://kvs.example.com/onlyfans-creators/jane-doe/";
const pcard = (slug, t) => `<a class="_card_x" href="/videos/${slug}/"><video src="https://kvs.example.com/get_video/1/aaaa/bbbb/${slug}_preview.mp4/"></video><span>${t}</span></a>`;
const profilePlain = `<html><body><a href="${PROFILE_PLAIN}">Profile</a><a href="/videos/">All</a>
  ${pcard("clip-one", "Clip one")}${pcard("clip-two", "Clip two")}${pcard("clip-three", "Clip three")}
  <nav><a aria-label="Go to page 1" href="${PROFILE_PLAIN}">1</a><a aria-label="Go to page 2" href="${PROFILE_PLAIN}?page=2">2</a></nav></body></html>`;

test("locale-less /onlyfans-creators/<slug>/ profile is path-shaped and earns the listing pill without markers", () => {
  assert.equal(page.pathShaped(PROFILE_PLAIN), true);
  assert.equal(page.pathShaped("https://kvs.example.com/users/jane/"), true);
  assert.equal(page.pathShaped("https://kvs.example.com/blog/"), false);
  const r = page.listingEarned(profilePlain, `${PROFILE_PLAIN}?per_page=12`, []);
  assert.equal(r.ok, true);
  assert.deepEqual(r.links.map((l) => l.id), ["slug:clip-one", "slug:clip-two", "slug:clip-three"]);
});

test("locale-less profile crawl pages through ?page=N and reads each video", async () => {
  const seen = [];
  const out = await page.crawlListing({
    html: profilePlain,
    pageUrl: PROFILE_PLAIN,
    fetchText: async (u) => {
      seen.push(u);
      if (u === `${PROFILE_PLAIN}?page=2`) return `<html>${pcard("clip-four", "Clip four")}${pcard("clip-one", "Clip one")}</html>`;
      return `<html><video src="https://kvs.example.com/get_video/1/aaaa/bbbb/${u.split("/").filter(Boolean).pop()}_720p.mp4/"></video></html>`;
    },
    sleep: async () => {},
    progress: () => {},
    limits: { videos: 200, pages: 10, pauseMs: 0 },
  });
  assert.ok(seen.includes(`${PROFILE_PLAIN}?page=2`));
  assert.deepEqual(out.items.map((i) => i.title), ["Clip one", "Clip two", "Clip three", "Clip four"]);
});
