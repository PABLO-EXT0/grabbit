import assert from "node:assert/strict";
import test from "node:test";
import { createCapture } from "../tabcapture.js";

const event = () => {
  const all = new Set();
  return { addListener: (f) => all.add(f), removeListener: (f) => all.delete(f), fire: (d) => all.forEach((f) => f(d)), get size() { return all.size; } };
};

/** A browser with one kind of tab: `page(ask number)` is what its content script answers. */
function fake(page, { status = 200, media = "" } = {}) {
  const webRequest = { onHeadersReceived: event(), onBeforeRequest: event() };
  const store = {};
  const opened = new Set();
  let id = 0;
  let asks = 0;
  let t = 0;
  const tabs = {
    create: async () => (opened.add(++id), { id }),
    update: async (tabId, change) => {
      if (!change.url) return;
      webRequest.onHeadersReceived.fire({ tabId, type: "main_frame", statusCode: status, responseHeaders: [{ name: "Retry-After", value: "20" }] });
      if (media) webRequest.onBeforeRequest.fire({ tabId, type: "media", url: media });
    },
    get: async (tabId) => (opened.has(tabId) ? { id: tabId } : Promise.reject(new Error("gone"))),
    remove: async (tabId) => void opened.delete(tabId),
    sendMessage: async () => page(++asks),
  };
  const storage = { get: async () => ({ ...store }), set: async (v) => Object.assign(store, v) };
  const { capture, sweep } = createCapture({
    tabs, webRequest, storage,
    isStorageUrl: (u) => u.includes("remote_control.php"),
    isPreview: () => false,
    sleep: async (ms) => void (t += ms),
    now: () => t,
  });
  return { capture, sweep, opened, store, webRequest };
}

const job = { id: 1, page_url: "https://s.test/videos/a/", title: "A" };
const link = "https://st1.s.test/remote_control.php?file=a";

test("the link is read once the page has filled its player, and the tab is closed", async () => {
  const b = fake((n) => (n < 3 ? { waiting: true } : { url: link, title: "A" }));
  const found = await b.capture(job);
  assert.equal(found.url, link);
  assert.equal(b.opened.size, 0);
  assert.deepEqual(b.store.captureTabs, []);
  assert.equal(b.webRequest.onBeforeRequest.size, 0);
});

test("a link only the player asked for is taken from its request", async () => {
  const b = fake(() => ({ waiting: true }), { media: link });
  assert.equal((await b.capture(job)).url, link);
  assert.equal(b.opened.size, 0);
});

test("429 is the site refusing; a page with no video is an ordinary failure", async () => {
  const busy = fake(() => ({ waiting: true }), { status: 429 });
  await assert.rejects(busy.capture(job), (e) => e.rateLimited === true && e.retryAfter === 20);
  const empty = fake(() => ({ waiting: true }));
  await assert.rejects(empty.capture(job), (e) => !e.rateLimited && /no video link/.test(e.message));
  assert.equal(busy.opened.size + empty.opened.size, 0);
});

test("a check that does not pass is reported, never worked around", async () => {
  const b = fake(() => ({ waiting: true, challenge: true }), { status: 403 });
  await assert.rejects(b.capture(job), (e) => e.rateLimited === true);
});

test("tabs left by a stopped extension are closed", async () => {
  const b = fake(() => null);
  b.opened.add(99);
  b.store.captureTabs = [99];
  await b.sweep();
  assert.equal(b.opened.size, 0);
});
