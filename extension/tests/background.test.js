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
  webRequest: {
    onHeadersReceived: event("headers"),
    onBeforeRequest: event("beforeRequest"),
    onBeforeRedirect: event("beforeRedirect"),
  },
  webNavigation: { onHistoryStateUpdated: event("history") },
  downloads: { onCreated: event("download"), search: async () => [] },
  tabs: {
    onActivated: event("activated"),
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
  let completePage = true;
  let redirectTarget = "";
  let externalNavigationTarget = "";
  let activateDuringNavigation = false;
  let mediaSeenWhileLoading = false;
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
  let liveScheduled = 0;
  let maxLiveScheduled = 0;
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
    liveScheduled++;
    maxLiveScheduled = Math.max(maxLiveScheduled, liveScheduled);
    tabStates.set(tab.id, tab);
    return tab;
  };
  chrome.tabs.update = async (id, patch) => {
    const tab = tabStates.get(id);
    Object.assign(tab, patch, { status: "loading" });
    if (activateDuringNavigation) {
      tab.active = true;
      emit("activated", { tabId: id, windowId: tab.windowId });
    }
    emit("beforeRequest", { type: "main_frame", tabId: id, url: pageUrl });
    if (redirectTarget) {
      emit("beforeRedirect", { type: "main_frame", tabId: id, url: pageUrl, redirectUrl: redirectTarget });
      tab.url = redirectTarget;
      return tab;
    }
    if (externalNavigationTarget) {
      emit("beforeRequest", { type: "main_frame", tabId: id, url: externalNavigationTarget });
      tab.url = externalNavigationTarget;
      return tab;
    }
    const page = await fetch(pageUrl);
    await page.arrayBuffer();
    emit("headers", { url: pageUrl, tabId: id, type: "main_frame", method: "GET", statusCode: page.status, responseHeaders: [...page.headers].map(([name, value]) => ({ name, value })) });
    if (completePage) tab.status = "complete";
    if (includeMedia) {
      const response = await fetch(mediaUrl, { headers: { range: "bytes=0-63" } });
      await response.arrayBuffer();
      mediaSeenWhileLoading ||= tab.status === "loading";
      emit("headers", { url: mediaUrl, tabId: id, documentUrl: pageUrl, type: "media", method: "GET", statusCode: response.status, responseHeaders: [...response.headers].map(([name, value]) => ({ name, value })) });
    }
    await settled();
    return tab;
  };
  chrome.tabs.remove = async (id) => {
    if (tabStates.delete(id)) liveScheduled = Math.max(0, liveScheduled - 1);
  };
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
  completePage = false; // an exact-page GET candidate should resolve before document load completes
  let waiting = true;
  let offered = false;
  let nextJobId = 44;
  let pendingJobs = [];
  const nativeTimeout = globalThis.setTimeout;
  globalThis.setTimeout = (fn, ms, ...args) => nativeTimeout(fn, ms === 3000 ? 30 : ms, ...args);
  t.after(() => { globalThis.setTimeout = nativeTimeout; });
  t.after(() => { waiting = false; });
  app = async (message) => {
    if (message.type === "add_many") {
      pendingJobs = message.items.map((item, index) => ({ id: nextJobId + index, page_url: item.page_url, title: item.title }));
      nextJobId += pendingJobs.length;
      waiting = pendingJobs.length > 0;
      offered = false;
      return { ok: true, results: pendingJobs.map((job) => ({ ok: true, id: job.id })) };
    }
    if (message.type === "links_wanted" && message.peek) return { ok: true, waiting: pendingJobs.length };
    if (message.type === "links_wanted") {
      const jobs = waiting && !offered ? pendingJobs : [];
      offered ||= jobs.length > 0;
      return { ok: true, waiting: pendingJobs.length, jobs };
    }
    if (message.type === "link" || message.type === "link_failed") {
      pendingJobs = pendingJobs.filter((job) => job.id !== message.id);
      waiting = pendingJobs.length > 0;
      return { ok: true };
    }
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
  assert.equal(mediaSeenWhileLoading, true, "the candidate arrived before the page completed");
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
    const result = await globalThis.GrabbitKVS.queueAll([{ id: String(nextJobId), url: pageUrl, title: "Synthetic sample" }], {
      sendMany: (items) => new Promise((resolve) => emit("message", { type: "kvsQueueMany", items }, { url: listingUrl, tab: tabStates.get(2) }, resolve)),
      sleep: async () => {},
    });
    assert.deepEqual([result.sent, result.failed], [1, 0]);
    for (let i = 0; i < 50 && waiting; i++) await settled();
  };

  const queueBatch = async (count) => {
    waiting = true;
    offered = false;
    const items = Array.from({ length: count }, (_, index) => ({ id: `parallel-${index}`, url: pageUrl, title: "Synthetic sample" }));
    const result = await globalThis.GrabbitKVS.queueAll(items, {
      sendMany: (chunk) => new Promise((resolve) => emit("message", { type: "kvsQueueMany", items: chunk }, { url: listingUrl, tab: tabStates.get(2) }, resolve)),
      sleep: async () => {},
    });
    assert.deepEqual([result.sent, result.failed], [count, 0]);
    for (let i = 0; i < 100 && waiting; i++) await settled();
  };

  // A true access restriction is reported once and does not fall through to a second page read.
  native.length = 0;
  tabMessages.length = 0;
  completePage = true;
  pageStatus = 403;
  includeMedia = false;
  await queueOne();
  const denied = native.filter((message) => message.type === "link_failed");
  assert.equal(denied.length, 1);
  assert.match(denied[0].error, /403/);
  assert.equal(tabStates.has(90), false, "the temporary tab was removed after an HTTP restriction");
  assert.ok(!tabMessages.some(({ message }) => message.type === "kvsResolveLink"));

  // A genuine miss in captured responses uses one fresh page resolver against the already loaded tab.
  native.length = 0;
  tabMessages.length = 0;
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

  // Several simultaneous same-site jobs share one temporary tab at a time.
  native.length = 0;
  tabMessages.length = 0;
  completePage = false;
  includeMedia = true;
  await queueBatch(3);
  assert.equal(maxLiveScheduled, 1);
  assert.equal(tabStates.has(90), false);
  const parallelLinks = native.filter((message) => message.type === "link");
  assert.equal(parallelLinks.length, 3);
  assert.equal(new Set(parallelLinks.map((message) => message.id)).size, 3);
  assert.equal(native.filter((message) => message.type === "link_failed").length, 0);

  // A tracked redirect is still owned by the extension and is closed on failure.
  native.length = 0;
  tabMessages.length = 0;
  redirectTarget = `${origin}/redirected`;
  await queueOne();
  redirectTarget = "";
  assert.equal(tabStates.has(90), false, "the redirected temporary tab was removed after failure");
  assert.match(native.find((message) => message.type === "link_failed").error, /took too long|changed/i);

  // An unrelated inactive navigation also takes ownership away from extension cleanup.
  native.length = 0;
  tabMessages.length = 0;
  externalNavigationTarget = `${origin}/user-navigation`;
  await queueOne();
  externalNavigationTarget = "";
  assert.equal(tabStates.get(90)?.active, false);
  assert.ok(tabStates.has(90), "the user's inactive navigation was left open");

  // A tab with no candidate and a page that never completes times out without leaking its tab.
  native.length = 0;
  tabMessages.length = 0;
  includeMedia = false;
  completePage = false;
  const realNow = Date.now;
  let fakeNow = realNow();
  Date.now = () => (fakeNow += 10000);
  try {
    await queueOne();
  } finally {
    Date.now = realNow;
  }
  assert.equal(tabStates.has(90), false, "the timed out temporary tab was removed");
  assert.match(native.find((message) => message.type === "link_failed").error, /took too long/i);

  // If the user activates the temporary tab, cleanup must leave that tab open.
  native.length = 0;
  tabMessages.length = 0;
  includeMedia = true;
  completePage = true;
  activateDuringNavigation = true;
  await queueOne();
  assert.equal(tabStates.get(90)?.active, true);
  assert.ok(tabStates.has(90), "the user-activated tab was left open");
  activateDuringNavigation = false;

  // A server throttle carries Retry-After to the app and is not retried by this browser loop.
  native.length = 0;
  tabMessages.length = 0;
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

test("queue context remembers 185 + 432 accepted entries across two sites", async () => {
  const firstTab = { id: 301, url: "https://first.synthetic/playlist", active: true, windowId: 31, incognito: false };
  const secondTab = { id: 302, url: "https://second.synthetic/playlist", active: true, windowId: 32, incognito: false };
  app = async (message) => {
    if (message.type === "add_many") return { ok: true, results: message.items.map((_, index) => ({ ok: true, id: 100000 + index })) };
    return { ok: true, waiting: 0, jobs: [] };
  };

  const queueSynthetic = (tab, host, count) =>
    globalThis.GrabbitKVS.queueAll(
      Array.from({ length: count }, (_, index) => ({ url: `https://${host}/video/${index}`, title: `Sample ${index}` })),
      {
        sendMany: (items) => new Promise((resolve) => emit("message", { type: "kvsQueueMany", items }, { url: tab.url, tab }, resolve)),
        sleep: async () => {},
      },
    );

  const first = await queueSynthetic(firstTab, "first.synthetic", 185);
  const second = await queueSynthetic(secondTab, "second.synthetic", 432);
  assert.equal(first.sent, 185);
  assert.equal(second.sent, 432);

  const contexts = session.pageContexts;
  assert.equal(contexts["https://first.synthetic/video/0"].sourceTabId, firstTab.id);
  assert.equal(contexts["https://first.synthetic/video/184"].sourceTabId, firstTab.id);
  assert.equal(contexts["https://second.synthetic/video/0"].sourceTabId, secondTab.id);
  assert.equal(contexts["https://second.synthetic/video/431"].sourceTabId, secondTab.id);
  assert.equal(Object.keys(contexts).filter((url) => url.startsWith("https://first.synthetic/")).length, 185);
  assert.equal(Object.keys(contexts).filter((url) => url.startsWith("https://second.synthetic/")).length, 432);
});
