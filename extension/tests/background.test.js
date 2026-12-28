// The real background.js against a stubbed browser.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createServer } from "node:http";
import "../kvs.js";

const listeners = {};
const event = (name) => ({ addListener: (fn) => (listeners[name] ??= []).push(fn), removeListener() {} });
const emit = (name, ...args) => listeners[name].map((fn) => fn(...args));
const session = {};
const local = { linksActive: true };
const alarms = new Map();
const native = [];
let quota = Infinity;
let app = async () => ({ ok: false, error: "Grabbit is not running." });

globalThis.chrome = {
  storage: {
    local: {
      get: async (key) => ({ [key]: local[key] }),
      set: async (values) => Object.assign(local, values),
      remove: async (key) => delete local[key],
    },
    session: {
      get: async (key) => (key === null ? { ...session } : { [key]: session[key] }),
      set: async (values) => {
        if (JSON.stringify({ ...session, ...values }).length > quota) throw new Error("QUOTA_BYTES quota exceeded");
        Object.assign(session, values);
      },
      remove: async (key) => delete session[key],
    },
    onChanged: event("stored"),
  },
  action: { setBadgeText: async () => {} },
  alarms: {
    get: async (name) => alarms.get(name),
    create: (name, info) => alarms.set(name, info),
    clear: (name) => alarms.delete(name),
    onAlarm: event("alarm"),
  },
  runtime: {
    getManifest: () => ({ version: "1.0.0" }),
    getURL: (path) => `chrome-extension://grabbit/${path}`,
    getBrowserInfo: () => {},
    sendNativeMessage: async (host, message) => (native.push(message), app(message)),
    onMessage: event("message"),
  },
  webRequest: { onHeadersReceived: event("headers") },
  webNavigation: { onHistoryStateUpdated: event("history") },
  downloads: { onCreated: event("download"), search: async () => [] },
  tabs: {
    onUpdated: event("updated"),
    onRemoved: event("removed"),
    get: async (id) => ({ id, url: "https://s.test/video/1", title: "One" }),
    query: async () => [],
    sendMessage: async () => {},
    remove: async () => {},
  },
  cookies: {},
};

// the link loop sleeps between polls: run those at once
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...args) => realTimeout(fn, ms === 3000 ? 0 : ms, ...args);
const settled = () => new Promise((resolve) => realTimeout(resolve, 30));

await import("../background.js");
await settled();

const popup = (message) =>
  new Promise((resolve) => emit("message", message, { url: "chrome-extension://grabbit/popup.html" }, resolve));

test("with the app closed the queued videos keep a slow alarm, and an idle app ends it", async () => {
  assert.equal(local.linksActive, true);
  assert.equal(alarms.get("links-poll").periodInMinutes, 3);
  app = async () => ({ ok: true, waiting: 0, jobs: [] });
  emit("alarm", { name: "links-poll" });
  await settled();
  assert.equal(local.linksActive, undefined);
  assert.equal(alarms.has("links-poll"), false);
});

test("queue status and priority go through the native host to the desktop", async () => {
  native.length = 0;
  app = async (m) => (m.type === "queue_status" ? { ok: true, active: 1, queued: 0, prioritized: true } : { ok: true });
  assert.equal((await popup({ type: "queueStatus", host: "s.test" })).active, 1);
  assert.deepEqual(await popup({ type: "prioritizeSite", host: "s.test", prioritized: true }), { ok: true });
  assert.deepEqual(native, [
    { type: "queue_status", host: "s.test" },
    { type: "prioritize_site", host: "s.test", prioritized: true },
  ]);
  app = async () => ({ ok: false, error: "Unknown request." });
  const old = await popup({ type: "prioritizeSite", host: "s.test", prioritized: true });
  assert.match(old.error, /update the Grabbit app/);
});

const response = (url) => ({
  url,
  tabId: 1,
  type: "media",
  method: "GET",
  statusCode: 200,
  responseHeaders: [{ name: "content-type", value: "video/mp4" }],
});

test("a history change on any site drops the old video's items", async () => {
  emit("headers", response("https://cdn.test/one.mp4"));
  await settled();
  assert.equal(session["tab:1"].length, 1);
  emit("history", { tabId: 1, frameId: 0, url: "https://s.test/video/1?utm=2" });
  await settled();
  assert.equal(session["tab:1"].length, 1);
  emit("history", { tabId: 1, frameId: 0, url: "https://s.test/video/2" });
  await settled();
  assert.deepEqual(session["tab:1"], []);
});

test("a full session storage gives up references and keeps listing", async () => {
  session["tab:2"] = [{ url: "https://cdn.test/other.m3u8", kind: "hls", refs: ["r".repeat(3000)] }];
  quota = 2000;
  emit("headers", response("https://cdn.test/two.mp4"));
  await settled();
  assert.equal(session["tab:1"].at(-1).url, "https://cdn.test/two.mp4");
  assert.equal(session["tab:2"][0].refs, undefined);
  quota = Infinity;
});

test("the extension asks only for permissions it uses", async () => {
  const { readFileSync } = await import("node:fs");
  const { permissions } = JSON.parse(readFileSync(new URL("../manifest.json", import.meta.url), "utf8"));
  assert.ok(!permissions.includes("scripting") && !permissions.includes("activeTab"));
});

test("videos that start waiting later are picked up, without opening a closed app", async () => {
  app = async () => ({ ok: false, error: "Grabbit is not running." });
  native.length = 0;
  delete local.linksActive;
  emit("alarm", { name: "links-watch" });
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(native, [{ type: "links_wanted", peek: true, start: false }]);
  assert.equal(local.linksActive, undefined);

  app = async (m) => (m.peek ? { ok: true, waiting: 2 } : { ok: true, jobs: [], waiting: 0 });
  native.length = 0;
  emit("alarm", { name: "links-watch" });
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
  assert.ok(native.some((m) => m.type === "links_wanted" && !m.peek), "the loop asked for jobs");
});

test("playlist capture uses a same-page response from one inactive localhost tab and preserves size", async (t) => {
  const body = Buffer.alloc(64, 0x41);
  let pageStatus = 200;
  let mediaStatus = 206;
  let includeMedia = true;
  const server = createServer((req, res) => {
    if (req.url === "/remote_control.php?sample=1") {
      res.writeHead(mediaStatus, {
        "content-type": "video/mp4",
        "content-range": "bytes 0-63/131072",
        "content-length": body.length,
        ...(mediaStatus === 429 ? { "retry-after": "4" } : {}),
      });
      res.end(body);
      return;
    }
    res.writeHead(pageStatus, { "content-type": "text/html" });
    res.end(pageStatus === 200 ? "<html>synthetic sample page</html>" : "<html>synthetic restriction</html>");
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());

  const origin = `http://127.0.0.1:${server.address().port}`;
  const listingUrl = `${origin}/videos/`;
  const pageUrl = `${origin}/video/1`;
  const mediaUrl = `${origin}/remote_control.php?sample=1`;
  const tabStates = new Map([
    [1, { id: 1, url: pageUrl, title: "Synthetic sample", status: "complete", active: true, windowId: 7, incognito: false }],
  ]);
  const created = [];
  const createdTabs = [];
  const tabMessages = [];
  const checkPages = [];
  const cookieLookups = [];
  chrome.extension = { inIncognitoContext: false };
  chrome.cookies = {
    getAllCookieStores: async () => [{ id: "normal-store", tabIds: [1] }, { id: "private-container", tabIds: [2, 90] }],
    getAll: async (filter) => (cookieLookups.push(filter), []),
  };
  chrome.tabs.get = async (id) => tabStates.get(id) ?? null;
  chrome.tabs.create = async (options) => {
    const tab = { id: 90, url: options.url, title: "Synthetic sample", status: "complete", active: options.active, windowId: options.windowId ?? 7, incognito: !!chrome.extension.inIncognitoContext, cookieStoreId: options.cookieStoreId };
    created.push({ ...options });
    createdTabs.push({ ...tab });
    tabStates.set(tab.id, tab);
    return tab;
  };
  chrome.tabs.update = async (id, patch) => {
    const tab = tabStates.get(id);
    Object.assign(tab, patch, { status: "loading" });
    const page = await fetch(pageUrl);
    await page.arrayBuffer();
    emit("headers", { url: pageUrl, tabId: id, type: "main_frame", method: "GET", statusCode: page.status, responseHeaders: [...page.headers].map(([name, value]) => ({ name, value })) });
    tab.status = "complete";
    if (includeMedia) {
      const response = await fetch(mediaUrl, { headers: { range: "bytes=0-63" } });
      await response.arrayBuffer();
      emit("headers", { url: mediaUrl, tabId: id, documentUrl: pageUrl, type: "media", method: "GET", statusCode: response.status, responseHeaders: [...response.headers].map(([name, value]) => ({ name, value })) });
    }
    await settled();
    return tab;
  };
  chrome.tabs.remove = async (id) => tabStates.delete(id);
  chrome.tabs.sendMessage = async (id, message) => {
    tabMessages.push({ id, message });
    if (message.type === "kvsCheckPage") return (checkPages.push(message.url), { ok: true });
    return message.type === "kvsResolveLink" ? { url: mediaUrl, title: "Synthetic sample", filename: "sample.mp4" } : undefined;
  };
  chrome.tabs.query = async () => [];

  const capture = async (tabId) => {
    const response = await fetch(mediaUrl, { headers: { range: "bytes=0-63" } });
    await response.arrayBuffer();
    emit("headers", { url: mediaUrl, tabId, documentUrl: pageUrl, type: "media", method: "GET", statusCode: response.status, responseHeaders: [...response.headers].map(([name, value]) => ({ name, value })) });
    await settled();
  };
  await capture(1);

  // The popup entry point downloads the already captured item through the normal native add path.
  native.length = 0;
  app = async () => ({ ok: true });
  assert.deepEqual(await popup({ type: "download", tabId: 1, url: mediaUrl }), { ok: true });
  const popupAdd = native.find((message) => message.type === "add");
  assert.equal(popupAdd.url, mediaUrl);
  assert.equal(popupAdd.page_url, pageUrl);
  assert.equal(popupAdd.size_hint, 131072);

  // K.queueAll is the same helper called by the content Download all videos action.
  tabStates.delete(1);
  delete session["tab:1"];
  chrome.extension.inIncognitoContext = true;
  tabStates.set(2, { id: 2, url: listingUrl, title: "Synthetic playlist", status: "complete", active: true, windowId: 7, incognito: true, cookieStoreId: "private-container" });
  native.length = 0;
  let waiting = true;
  let activeJobId = 44;
  let offered = false;
  const nativeTimeout = globalThis.setTimeout;
  globalThis.setTimeout = (fn, ms, ...args) => nativeTimeout(fn, ms === 3000 ? 30 : ms, ...args);
  t.after(() => { globalThis.setTimeout = nativeTimeout; });
  t.after(() => { waiting = false; });
  app = async (message) => {
    if (message.type === "add_many") return { ok: true, results: [{ ok: true, id: activeJobId }] };
    if (message.type === "links_wanted" && message.peek) return { ok: true, waiting: waiting ? 1 : 0 };
    if (message.type === "links_wanted") {
      const jobs = waiting && !offered ? [{ id: activeJobId, page_url: pageUrl, title: "Synthetic sample" }] : [];
      offered ||= jobs.length > 0;
      return { ok: true, waiting: jobs.length ? 1 : 0, jobs };
    }
    if (message.type === "link") return (waiting = false, { ok: true });
    if (message.type === "link_failed") return (waiting = false, { ok: true });
    return { ok: true };
  };
  const canQueue = await new Promise((resolve) => emit("message", { type: "kvsCanQueue" }, { url: listingUrl, tab: tabStates.get(2) }, resolve));
  assert.equal(canQueue.queue, true);
  const queued = await globalThis.GrabbitKVS.queueAll([{ id: "sample", url: pageUrl, title: "Synthetic sample" }], {
    sendMany: (items) => new Promise((resolve) => emit("message", { type: "kvsQueueMany", items }, { url: listingUrl, tab: tabStates.get(2) }, resolve)),
    sleep: async () => {},
  });
  assert.deepEqual([queued.sent, queued.failed], [1, 0]);
  for (let i = 0; i < 30 && waiting; i++) await settled();

  assert.equal(created.length, 1, "one inactive page tab was opened for the scheduled video");
  assert.equal(created[0].active, false);
  assert.equal(created[0].windowId, 7);
  assert.equal(created[0].cookieStoreId, "private-container");
  assert.equal(createdTabs[0].incognito, true);
  assert.equal(tabStates.has(90), false, "the temporary tab was removed after capture");
  assert.ok(cookieLookups.some((filter) => filter.storeId === "private-container"), "fresh candidate cookies use the originating private container");
  assert.deepEqual(checkPages, [pageUrl]);
  const jobs = native.filter((message) => message.type === "add_many");
  assert.equal(jobs.length, 1);
  assert.equal(jobs[0].items[0].page_url, pageUrl);
  const requests = native.filter((message) => message.type === "links_wanted" && !message.peek);
  assert.ok(requests.length > 0);
  assert.ok(requests.every((message) => message.capture_ahead === true));
  const link = native.find((message) => message.type === "link");
  assert.ok(link, JSON.stringify(native));
  assert.equal(link.url, mediaUrl);
  assert.equal(link.referer, pageUrl);
  assert.equal(link.size_hint, 131072);
  assert.ok(!tabMessages.some(({ message }) => message.type === "kvsResolveLink"), "an available response candidate skipped deferred page resolution");

  const queueOne = async () => {
    waiting = true;
    offered = false;
    const result = await globalThis.GrabbitKVS.queueAll([{ id: String(activeJobId), url: pageUrl, title: "Synthetic sample" }], {
      sendMany: (items) => new Promise((resolve) => emit("message", { type: "kvsQueueMany", items }, { url: listingUrl, tab: tabStates.get(2) }, resolve)),
      sleep: async () => {},
    });
    assert.deepEqual([result.sent, result.failed], [1, 0]);
    for (let i = 0; i < 50 && waiting; i++) await settled();
  };

  // A true access restriction is reported once and does not fall through to a second page read.
  native.length = 0;
  tabMessages.length = 0;
  activeJobId = 45;
  pageStatus = 403;
  includeMedia = false;
  await queueOne();
  const denied = native.filter((message) => message.type === "link_failed");
  assert.equal(denied.length, 1);
  assert.match(denied[0].error, /403/);
  assert.ok(!tabMessages.some(({ message }) => message.type === "kvsResolveLink"));

  // A genuine miss in captured responses uses one fresh page resolver against the already loaded tab.
  native.length = 0;
  tabMessages.length = 0;
  activeJobId = 47;
  pageStatus = 200;
  mediaStatus = 206;
  includeMedia = false;
  await queueOne();
  const fallback = native.find((message) => message.type === "link");
  assert.ok(fallback, JSON.stringify(native));
  assert.equal(fallback.url, mediaUrl);
  assert.equal(fallback.referer, pageUrl);
  assert.equal(fallback.size_hint, undefined);
  assert.equal(tabMessages.filter(({ message }) => message.type === "kvsResolveLink").length, 1);

  // A server throttle carries Retry-After to the app and is not retried by this browser loop.
  native.length = 0;
  tabMessages.length = 0;
  activeJobId = 46;
  pageStatus = 200;
  mediaStatus = 429;
  includeMedia = true;
  await queueOne();
  const throttled = native.filter((message) => message.type === "link_failed");
  assert.equal(throttled.length, 1);
  assert.equal(throttled[0].reason, "rate_limited");
  assert.equal(throttled[0].retry_after, 4);
  assert.ok(!tabMessages.some(({ message }) => message.type === "kvsResolveLink"));
});
