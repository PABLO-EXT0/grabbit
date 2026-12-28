// The real content.js against a tiny fake page: what it costs when nothing happens, and what wakes it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

function page({ href = "https://s.test/a", answers = {}, kvs } = {}) {
  const intervals = new Map();
  const timeouts = [];
  const sent = [];
  let observer;
  let walks = 0;
  const videos = [];
  const element = (tagName = "div") => ({
    tagName,
    nodeType: 1,
    style: {},
    dataset: {},
    children: [],
    listeners: new Map(),
    isConnected: false,
    offsetWidth: 150,
    offsetHeight: 44,
    attachShadow() { return (this.shadow = element("shadow")); },
    matches: () => false,
    addEventListener(type, fn) { this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]); },
    async dispatch(type, event = {}) {
      const e = { preventDefault() {}, stopPropagation() {}, isTrusted: true, ...event };
      for (const fn of this.listeners.get(type) ?? []) await fn(e);
    },
    setAttribute() {},
    append(...nodes) {
      for (const node of nodes) node.isConnected = true;
      this.children.push(...nodes);
    },
    replaceChildren() {},
    remove() {},
    querySelectorAll: () => [],
    getBoundingClientRect: () => ({ top: 10, left: 0, right: 640, bottom: 370, width: 640, height: 360 }),
  });
  const document = {
    documentElement: Object.assign(element("html"), { clientWidth: 1000 }),
    scripts: [],
    addEventListener() {},
    createElement: element,
    createElementNS: (ns, name) => element(name),
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: (selector) => (selector === "video" ? videos : selector === "*" ? (walks++, []) : []),
  };
  document.documentElement.outerHTML = "<html>synthetic listing</html>";
  const url = new URL(href);
  const context = {
    URL,
    document,
    location: { href, pathname: url.pathname, hostname: url.hostname, origin: url.origin },
    history: { replaceState() {} },
    GrabbitKVS: kvs,
    innerHeight: 800,
    getComputedStyle: () => ({ display: "block", visibility: "visible" }),
    addEventListener() {},
    removeEventListener() {},
    setTimeout: (fn, ms) => timeouts.push({ fn, ms }),
    clearTimeout() {},
    setInterval: (fn, ms) => (intervals.set(ms, fn), ms),
    clearInterval: (ms) => void intervals.delete(ms),
    MutationObserver: class {
      constructor(fn) {
        observer = fn;
      }
      observe() {}
    },
    chrome: {
      runtime: {
        onMessage: { addListener() {} },
        sendMessage: async (message) => (sent.push(message), answers[message.type]?.shift() ?? { count: 0 }),
      },
      storage: { local: { get: async () => ({}) }, onChanged: { addListener() {} } },
    },
  };
  context.window = context.top = context;
  vm.runInNewContext(readFileSync(new URL("../content.js", import.meta.url), "utf8"), context);
  return {
    context,
    intervals,
    sent,
    timeouts,
    videos,
    element,
    walks: () => walks,
    buttons: () => document.documentElement.children.length,
    document,
    mutate: (node) => observer([{ type: "childList", target: document.documentElement, addedNodes: [node], removedNodes: [] }]),
    runSoon: () => timeouts.splice(0).forEach((t) => t.ms === 300 && t.fn()),
  };
}

test("an idle page has no timer and asks the background only once", () => {
  const p = page();
  assert.equal(p.intervals.size, 0);
  assert.deepEqual(p.sent.map((m) => m.type), ["count"]);
});

test("a video added later gets its button through the observer, without walking the whole page", () => {
  const p = page();
  const walks = p.walks();
  const video = p.element("video");
  p.videos.push(video);
  p.mutate(video);
  p.runSoon();
  assert.equal(p.buttons(), 1);
  assert.equal(p.walks(), walks, "only the new node is searched for shadow roots");
  assert.equal(p.intervals.size, 1, "a slow tick while there is a video");
  p.videos.length = 0;
  p.intervals.get(1000)();
  assert.equal(p.intervals.size, 0, "and none once it is gone");
});

test("a page the app opened sends its qualities by itself, then the chosen video", async () => {
  const picked = [];
  const clip = { url: "https://s.test/get_file/a.mp4", height: 480 };
  const big = { url: "https://s.test/get_file/b.mp4", height: 1080 };
  const p = page({
    href: "https://s.test/videos/clip/#grabbit-ask=abcdefgh1234",
    kvs: {
      resolve: () => ({ variants: [big, clip], title: "Clip" }),
      storageLink: async (url) => (picked.push(url), { url, redirected: true }),
      isChallenge: () => false,
      fileName: (title) => `${title}.mp4`,
      LIMITS: { pauseMs: 0 },
    },
    answers: {
      askQualities: [{ ok: true }],
      askPicked: [{ ok: true, state: "waiting" }, { ok: true, state: "chosen", height: 480 }, { ok: true }],
      kvsAdd: [{ ok: true }],
    },
  });
  p.context.fetch = async () => ({ ok: true, status: 200, text: async () => "<html></html>", headers: { get: () => null } });
  for (let i = 0; i < 40; i++) {
    await new Promise((r) => setImmediate(r));
    p.timeouts.splice(0).forEach((t) => (t.ms === 0 || t.ms === 1000) && t.fn());
  }
  assert.deepEqual([...p.sent.find((m) => m.type === "askQualities").heights], [1080, 480]);
  assert.equal(p.sent.find((m) => m.type === "kvsAdd").item.url, clip.url);
  assert.ok(p.sent.some((m) => m.type === "askPicked" && m.done === true));
});

test("the real listing button checks queue support then sends all pages through kvsQueueMany", async () => {
  const sent = [];
  const kvs = {
    LIMITS: { videos: 500, pages: 100, pauseMs: 0 },
    isListingPath: () => true,
    isListing: () => true,
    videoLinks: () => [{ id: "sample", url: "https://s.test/videos/one/", title: "Sample" }],
    pagers: () => [],
    queueAll: async (links, { sendMany }) => {
      const response = await sendMany(links);
      return { sent: response.ok ? 1 : 0, skipped: 0, failed: response.ok ? 0 : 1, error: response.error ?? "" };
    },
  };
  const p = page({
    href: "https://s.test/videos/",
    kvs,
    answers: { kvsCanQueue: [{ ok: true, queue: true }], kvsQueueMany: [{ ok: true }] },
  });
  const place = p.timeouts.filter((timeout) => timeout.ms === 500);
  place.forEach((timeout) => timeout.fn());
  const button = p.document.documentElement.children[0].shadow.children[0];
  await button.dispatch("click"); // discover the listed videos
  await button.dispatch("click"); // confirm and queue them
  assert.deepEqual(p.sent.map((message) => message.type), ["count", "kvsCanQueue", "kvsQueueMany"]);
  assert.equal(JSON.stringify(p.sent[2].items), JSON.stringify([{ id: "sample", url: "https://s.test/videos/one/", title: "Sample" }]));
});
