// The real background.js against a stubbed browser.
import assert from "node:assert/strict";
import { test } from "node:test";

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
