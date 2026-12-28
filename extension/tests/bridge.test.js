import assert from "node:assert/strict";
import { test } from "node:test";
import { sendToApp, toMessage } from "../bridge.js";

const item = (extra) => ({
  url: "https://cdn.example/v.mp4",
  kind: "video",
  tabTitle: "A video",
  pageUrl: "https://cdn.example/watch?v=1#t=2",
  userAgent: "Browser/1",
  cookies: [],
  ...extra,
});

test("maps a detected item to the host's add message", () => {
  const cookies = [
    { name: "a", value: "1" },
    { name: "", value: "bare" },
  ];
  assert.deepEqual(toMessage(item({ cookies })), {
    type: "add",
    url: "https://cdn.example/v.mp4",
    kind: "video",
    title: "A video",
    referer: "https://cdn.example/watch?v=1",
    page_url: "https://cdn.example/watch?v=1",
    user_agent: "Browser/1",
    cookies: "a=1; bare",
  });
});

test("leaves out what is empty", () => {
  const message = toMessage(item({ pageUrl: "", tabTitle: "" }));
  assert.deepEqual(Object.keys(message), ["type", "url", "kind", "user_agent"]);
});

test("sends only values the engine accepts", () => {
  const cookies = [
    { name: "ok", value: "1" },
    { name: "bad", value: "é" },
    { name: "worse", value: "a\r\nb" },
  ];
  const message = toMessage(
    item({ cookies, pageUrl: "https://üser:pw@cdn.example/ü page", userAgent: "Brøwser" }),
  );
  assert.equal(message.cookies, "ok=1");
  assert.equal(message.referer, "https://cdn.example/%C3%BC%20page");
  assert.equal(message.user_agent, "Brwser");
});

test("referer follows the browser's default policy", () => {
  const referer = (pageUrl, url = "https://cdn.example/v.mp4") =>
    toMessage(item({ pageUrl, url })).referer;
  assert.equal(referer("https://site.example/private?t=1"), "https://site.example/");
  assert.equal(referer("https://site.example/p", "http://cdn.example/v.mp4"), undefined);
  assert.equal(referer("http://site.example/p"), "http://site.example/");
  assert.equal(referer("file:///home/me/page.html"), undefined);
});

test("a stream also says which page it was found on", () => {
  const pageUrl = "https://user:pw@site.example/watch?v=1#t=2";
  for (const kind of ["hls", "dash"]) {
    const message = toMessage(item({ kind, pageUrl }));
    assert.equal(message.page_url, "https://site.example/watch?v=1");
  }
  assert.equal(toMessage(item({ pageUrl })).page_url, "https://site.example/watch?v=1");
  const local = item({ kind: "hls", pageUrl: "file:///home/me/page.html" });
  assert.equal(toMessage(local).page_url, undefined);
});

function fakeChrome(send) {
  globalThis.chrome = { runtime: { sendNativeMessage: send } };
}

test("sends to the Grabbit host and returns its reply", async () => {
  let sent;
  fakeChrome(async (...args) => ((sent = args), { ok: true, id: 3 }));
  assert.deepEqual(await sendToApp(item()), { ok: true, id: 3 });
  assert.deepEqual(sent, ["com.grabbit.host", toMessage(item())]);
});

test("passes on the app's error", async () => {
  fakeChrome(async () => ({ ok: false, error: "nope" }));
  assert.deepEqual(await sendToApp(item()), { ok: false, error: "nope" });
});

test("an unreachable host is an error with advice", async () => {
  fakeChrome(async () => {
    throw new Error("Specified native messaging host not found.");
  });
  const reply = await sendToApp(item());
  assert.equal(reply.ok, false);
  assert.match(reply.error, /host not found.*install_host\.sh/);
});

test("an empty reply is an error", async () => {
  fakeChrome(async () => undefined);
  const reply = await sendToApp(item());
  assert.equal(reply.ok, false);
  assert.ok(reply.error);
});

test("a page with nothing detected is sent as a page, without cookies", () => {
  const message = toMessage({
    kind: "page",
    url: "https://user:pw@site.example/watch?v=1#t=2",
    tabTitle: "Clip",
    cookies: [{ name: "a", value: "1" }],
  });
  assert.deepEqual(message, {
    type: "add",
    url: "https://site.example/watch?v=1",
    kind: "page",
    title: "Clip",
  });
});

test("a playlist request carries only the page address", () => {
  const url = "https://user:pw@site.example/list?id=1#all";
  assert.deepEqual(toMessage({ kind: "playlist", url }), {
    type: "playlist",
    url: "https://site.example/list?id=1#all",
  });
});

test("an app too old for playlists is told apart", async () => {
  fakeChrome(async () => ({ ok: false, error: "Unknown request." }));
  const reply = await sendToApp({ kind: "playlist", url: "https://site.example/list" });
  assert.equal(reply.ok, false);
  assert.match(reply.error, /update the Grabbit app/i);
});

test("a KVS video keeps the full video page as Referer and page_url", () => {
  const msg = toMessage(item({ kvs: true, pageUrl: "https://kvs.example/videos/1/x/?a=1#h", url: "https://cdn.example/v.mp4" }));
  assert.equal(msg.referer, "https://kvs.example/videos/1/x/?a=1");
  assert.equal(msg.page_url, "https://kvs.example/videos/1/x/?a=1");
});


test("a user-selected detected video keeps the observed size and source page", () => {
  const message = toMessage(item({ url: "https://cdn.example/download?ticket=example", size: 123456 }));
  assert.equal(message.url, "https://cdn.example/download?ticket=example");
  assert.equal(message.page_url, "https://cdn.example/watch?v=1");
  assert.equal(message.size_hint, 123456);
  assert.equal(toMessage(item({ size: -1 })).size_hint, undefined);
  assert.equal(toMessage(item({ kind: "hls", size: 123456 })).size_hint, undefined);
});
