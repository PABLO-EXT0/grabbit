import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addItem,
  classify,
  fileName,
  formatSize,
  groupSegment,
  itemsOfPage,
  mainCandidates,
  pickItem,
  trimRefs,
} from "../detect.js";

const response = (url, headers = {}, extra = {}) => ({
  url,
  statusCode: 200,
  responseHeaders: Object.entries(headers).map(([name, value]) => ({ name, value })),
  ...extra,
});
const BIG = { "Content-Length": "5000000" };

test("flags video and audio content types", () => {
  const video = classify(response("https://a.test/play?id=1", { "content-type": "Video/MP4; x=1", ...BIG }));
  assert.deepEqual(video, {
    url: "https://a.test/play?id=1", kind: "video", contentType: "video/mp4", size: 5000000,
  });
  assert.equal(classify(response("https://a.test/s", { "Content-Type": "audio/mpeg", ...BIG })).kind, "audio");
});

test("flags media extensions, ignoring query and case", () => {
  for (const ext of ["mp4", "webm", "mkv", "mov"]) {
    const found = classify(response(`https://a.test/x.${ext.toUpperCase()}?t=1`,
      { "Content-Type": "application/octet-stream", ...BIG }));
    assert.equal(found.kind, "video", ext);
  }
  for (const ext of ["m4a", "mp3"]) {
    assert.equal(classify(response(`https://a.test/x.${ext}`, BIG)).kind, "audio", ext);
  }
});

test("flags manifests by extension or content type, however small", () => {
  const small = { "Content-Length": "300" };
  assert.equal(classify(response("https://a.test/i.m3u8?k=1", small)).kind, "hls");
  assert.equal(classify(response("https://a.test/i.mpd", small)).kind, "dash");
  for (const type of ["application/vnd.apple.mpegurl", "application/x-mpegURL", "audio/mpegurl"]) {
    assert.equal(classify(response("https://a.test/m", { "Content-Type": type })).kind, "hls", type);
  }
  assert.equal(classify(response("https://a.test/m", { "Content-Type": "application/dash+xml" })).kind, "dash");
});

test("ignores non-media, web pages, errors and non-http URLs", () => {
  assert.equal(classify(response("https://a.test/a.js", { "Content-Type": "text/javascript", ...BIG })), null);
  assert.equal(classify(response("https://a.test/a.zip", { "Content-Type": "application/octet-stream", ...BIG })), null);
  assert.equal(classify(response("https://a.test/gone.mp4", { "Content-Type": "text/html", ...BIG })), null);
  for (const statusCode of [204, 302, 404, 416]) {
    assert.equal(classify(response("https://a.test/a.mp4", BIG, { statusCode })), null, `${statusCode}`);
  }
  for (const ext of ["constructor", "toString"]) {
    assert.equal(classify(response(`https://a.test/x.${ext}`, BIG)), null, ext);
  }
  assert.equal(classify(response("data:video/mp4;base64,AA", { "Content-Type": "video/mp4" })), null);
});

test("ignores media under 100 KB, keeps unknown sizes", () => {
  const sized = (n) => classify(response("https://a.test/a.mp4", { "Content-Length": `${n}` }));
  assert.equal(sized(100 * 1024 - 1), null);
  assert.equal(sized(100 * 1024).size, 100 * 1024);
  assert.equal(classify(response("https://a.test/a.mp4")).size, null);
});

test("size of a partial response is the total from Content-Range", () => {
  const partial = (range) => classify(response("https://a.test/a.mp4",
    { "Content-Length": "2", "Content-Range": range }, { statusCode: 206 }));
  assert.equal(partial("bytes 0-1/9000000").size, 9000000);
  assert.equal(partial("bytes 0-1/*").size, null);
  assert.equal(partial("bytes 0-1/2000"), null);
});

test("segments are reported as segments, not items", () => {
  const segment = (url, type) => classify(response(url, { "Content-Type": type, ...BIG }));
  for (const [url, type] of [
    ["https://a.test/v/1.ts", "video/mp2t"],
    ["https://a.test/v/1.m4s?x=1", "video/mp4"],
    ["https://a.test/v/abc", "video/MP2T"],
    ["https://a.test/v/abc", "video/iso.segment"],
    ["https://a.test/v/segment-12.mp4", "video/mp4"],
    ["https://a.test/v/chunk_3.m4a", "audio/mp4"],
  ]) {
    assert.deepEqual(segment(url, type), { url, segment: true }, url);
  }
  assert.equal(segment("https://a.test/fragrance2.mp4", "video/mp4").kind, "video");
});

test("strips the fragment from the URL", () => {
  assert.equal(classify(response("https://a.test/a.mp4#t=5", BIG)).url, "https://a.test/a.mp4");
});

test("addItem dedupes by URL, fills in a missing size and caps the list", () => {
  let items = addItem([], { url: "u", size: null });
  items = addItem(items, { url: "u", size: 7 });
  assert.deepEqual(items, [{ url: "u", size: 7 }]);
  assert.equal(addItem(items, { url: "u", size: null }), items);
  for (let i = 0; i < 150; i++) items = addItem(items, { url: `${i}`, size: 1 });
  assert.equal(items.length, 100);
  assert.equal(items.at(-1).url, "149");
});

test("groupSegment counts a segment on the closest manifest above it", () => {
  const items = [
    { url: "https://a.test/v/master.m3u8?t=a/b", kind: "hls" },
    { url: "https://a.test/v/720/index.m3u8", kind: "hls" },
    { url: "https://a.test/v/720/film.mp4", kind: "video" },
  ];
  const grouped = groupSegment(items, "https://a.test/v/720/1.ts");
  assert.deepEqual(grouped.map((i) => i.segments), [undefined, 1, undefined]);
  assert.equal(groupSegment(items, "https://a.test/v/480/1.ts")[0].segments, 1);
  assert.equal(groupSegment(items, "https://cdn.test/v/1.ts"), items);
});

test("Facebook media chunks are not listed: the page is offered instead", () => {
  const chunk = "https://video-x.xx.fbcdn.net/o1/v/t2/f2/m69/clip.mp4?bytestart=0&byteend=999";
  assert.deepEqual(classify(response(chunk, { "content-type": "video/mp4", ...BIG })), { page: true });
  assert.deepEqual(classify(response(chunk, { "content-type": "audio/mp4" })), { page: true });
  assert.equal(classify(response("https://www.facebook.com/watch/?v=1", { "content-type": "text/html" })), null);
  // a manifest is still read as usual, and other sites are unaffected
  assert.equal(classify(response("https://x.fbcdn.net/a.m3u8", { "content-type": "application/vnd.apple.mpegurl" })).kind, "hls");
  assert.equal(classify(response("https://a.test/clip.mp4", { "content-type": "video/mp4", ...BIG })).kind, "video");
});

test("pickItem prefers the video's own source, then manifests, then size", () => {
  const items = [
    { url: "a", kind: "video", size: 1 },
    { url: "b", kind: "video", size: 9 },
    { url: "m", kind: "hls", size: 1 },
  ];
  assert.equal(pickItem(items, "b#t=1").url, "b");
  assert.equal(pickItem([items[0], items[2]], "blob:x").url, "m"); // a streaming player plays the stream
  assert.equal(pickItem([{ url: "n", kind: "video", size: null }, items[2]], "blob:x").url, "m");
  assert.equal(pickItem(items.slice(0, 2), "").url, "b");
  assert.equal(pickItem([], "a"), undefined);
});

test("formats names and sizes for display", () => {
  assert.equal(fileName("https://a.test/d/my%20film.mp4?x=1"), "my film.mp4");
  assert.equal(fileName("https://a.test/"), "a.test");
  assert.equal(fileName("https://a.test/%E0%A4%A.mp4"), "%E0%A4%A.mp4");
  assert.equal(formatSize(null), "unknown size");
  assert.equal(formatSize(512), "512 B");
  assert.equal(formatSize(5 * 1024 * 1024), "5.0 MiB");
  assert.equal(formatSize(3 * 1024 ** 3), "3.0 GiB");
});

const GV = "https://rr5---sn-x.googlevideo.com/videoplayback?id=o-A&itag=137&mime=video%2Fmp4&clen=9000000";

test("googlevideo chunks collapse to one item per id and itag, typed by mime=", () => {
  const chunk = (range, rn, headers = { "Content-Type": "application/octet-stream" }) =>
    classify(response(`${GV}&range=${range}&rn=${rn}&rbuf=1`, headers, { statusCode: 206 }));
  const a = chunk("0-999999", 1);
  assert.deepEqual([a.kind, a.itag, a.size, a.contentType], ["video", "137", 9000000, "video/mp4"]);
  assert.equal(a.url, GV);
  let items = addItem([], a);
  items = addItem(items, chunk("1000000-1999999", 2));
  assert.equal(items.length, 1);
  const audio = classify(response(GV.replace("137", "140").replace("video%2Fmp4", "audio%2Fmp4"), {}));
  assert.equal(audio.kind, "audio");
  assert.equal(addItem(items, audio).length, 2);
});

test("googlevideo: SABR streams, live segments and non-media are not items", () => {
  const ump = classify(response(GV, { "Content-Type": "application/vnd.yt-ump" }));
  assert.deepEqual(ump, { sabr: true });
  assert.equal(classify(response(`${GV}&live=1&sq=5`, {})), null);
  assert.equal(classify(response("https://rr5---sn-x.googlevideo.com/videoplayback?itag=18", {})), null);
});

test("a KVS-style /get_video/…_720p.mp4/?token link is a video", () => {
  const found = classify(response("https://kvs.test/get_video/28/abc/484000/484231/484231_720p.mp4/?v-acctoken=x", { "content-type": "video/mp4", ...BIG }));
  assert.equal(found.kind, "video");
  const noType = classify(response("https://kvs.test/get_video/28/abc/484000/484231/484231_720p.mp4/?v-acctoken=x", BIG));
  assert.equal(noType?.kind, "video");
});

test("pickItem: ad media never wins, a same-site video file beats another site's", () => {
  const item = (url, size) => ({ url, kind: "video", contentType: "video/mp4", size });
  const own = item("https://kvs.test/get_video/1/a/b/c_720p.mp4/?t=1", 5_000_000);
  const ad = item("https://vesexihutunujo.com/ad.mp4", 9_000_000);
  const cdn = item("https://cdn.other.test/clip.mp4", 8_000_000);
  assert.equal(pickItem([ad, cdn, own], undefined, "https://kvs.test/de/playlists/1/x/?video=y"), own);
  assert.equal(pickItem([ad, cdn], undefined, "https://kvs.test/de/playlists/1/x/"), cdn);
  assert.equal(pickItem([ad, own], undefined), own);
});

test("mainCandidates: a same-site mp4 doesn't hide an HLS stream", () => {
  const hls = { url: "https://cdn.other.test/v/index.m3u8", kind: "hls" };
  const mp4 = { url: "https://kvs.test/clip.mp4", kind: "video" };
  assert.deepEqual(mainCandidates([hls, mp4], "https://kvs.test/watch/1"), [hls, mp4]);
  const own = { url: "https://kvs.test/get_video/1/a/b/c_720p.mp4/?t=1", kind: "video" };
  assert.deepEqual(mainCandidates([hls, mp4, own], "https://kvs.test/watch/1"), [mp4, own]);
});

test("pickItem: the largest known size beats a short clip, ties go to the newest", () => {
  const clip = { url: "https://v.test/clip.mp4", kind: "video", size: 800000 };
  const main = { url: "https://v.test/main.mp4", kind: "video", size: 90000000 };
  const twin = { url: "https://v.test/twin.mp4", kind: "video", size: 90000000 };
  assert.equal(pickItem([clip, main], clip.url), main); // the clip was played, but it is smaller
  assert.equal(pickItem([main, clip], clip.url), main);
  assert.equal(pickItem([clip, main], main.url), main);
  assert.equal(pickItem([main, twin], undefined), twin);
  assert.equal(pickItem([clip, { url: "https://v.test/u.mp4", kind: "video", size: null }], clip.url), clip);
});

test("pickItem: an ad-host file is skipped even when it is the biggest", () => {
  const ad = { url: "https://x.doubleclick.net/ad.mp4", kind: "video", size: 99000000 };
  const main = { url: "https://v.test/main.mp4", kind: "video", size: 5000000 };
  assert.equal(pickItem([ad, main], ad.url), main);
});

test("pickItem: the button's own file wins over a far bigger one, unless it is an ad or preview", () => {
  const mp4 = (name, size) => ({ url: `https://cdn.test/${name}.mp4`, kind: "video", size });
  const [big, small] = [mp4("v1", 2e8), mp4("v2", 2e7)];
  assert.equal(pickItem([big, small], small.url, "https://feed.test/video/2"), small);
  assert.equal(pickItem([big, mp4("v3", null)], "https://cdn.test/v3.mp4").url, "https://cdn.test/v3.mp4");
  const preview = mp4("previews/v2", 3e7);
  assert.equal(pickItem([big, preview], preview.url), big);
  const bumper = mp4("v4", 1e6);
  assert.equal(pickItem([big, bumper], bumper.url), big);
});

test("pickItem: a blob player gets the newest stream, not the first or a preview", () => {
  const hls = (name) => ({ url: `https://cdn.test/${name}/master.m3u8`, kind: "hls", size: 900 });
  const file = { url: "https://cdn.test/old.mp4", kind: "video", size: 9e7 };
  const items = [hls("v1"), file, hls("v2"), hls("trailer")];
  assert.equal(pickItem(items, "blob:https://feed.test/x", "https://feed.test/video/2"), items[2]);
});

test("a changed page address drops the other videos' items, not those of a tracking change", () => {
  const items = [{ url: "a", pageUrl: "https://s.test/video/1" }, { url: "b", pageUrl: "https://s.test/video/2?t=3" }];
  assert.deepEqual(itemsOfPage(items, "https://s.test/video/2?utm_source=x#c"), [items[1]]);
  const same = [items[1]];
  assert.equal(itemsOfPage(same, "https://s.test/video/2"), same);
  assert.deepEqual(itemsOfPage(same, "https://s.test/video/2?v=9"), []);
});

test("manifest references are trimmed to what storage can hold, newest kept", () => {
  const item = (url) => ({ url, kind: "hls", refs: ["x".repeat(60), "y".repeat(60)] });
  const items = [item("old"), item("new")];
  const out = trimRefs(items, 150);
  assert.deepEqual(out.map((i) => !!i.refs), [false, true]);
  assert.equal(trimRefs(items, 1000), items);
});
