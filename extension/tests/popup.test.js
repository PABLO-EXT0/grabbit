import assert from "node:assert/strict";
import { test } from "node:test";

function makeElement() {
  const listeners = new Map();
  const attrs = new Map();
  const el = {
    hidden: false,
    disabled: false,
    checked: false,
    value: "",
    textContent: "",
    className: "",
    title: "",
    children: [],
    addEventListener(type, fn) {
      listeners.set(type, [...(listeners.get(type) ?? []), fn]);
    },
    async dispatch(type) {
      for (const fn of listeners.get(type) ?? []) await fn({ preventDefault() {}, stopPropagation() {} });
    },
    setAttribute(name, value) {
      attrs.set(name, String(value));
    },
    getAttribute(name) {
      return attrs.get(name);
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    prepend(...nodes) {
      this.children.unshift(...nodes);
    },
  };
  return el;
}

function makeDom() {
  const elements = new Map();
  const query = (selector) => {
    if (!elements.has(selector)) elements.set(selector, makeElement());
    return elements.get(selector);
  };
  return {
    elements,
    documentElement: makeElement(),
    querySelector: query,
    createElement: () => makeElement(),
    createElementNS: () => makeElement(),
  };
}

// Loads the real popup.js against stubs: catches errors that stop it half way (e.g. use before init).
test("the popup runs to the end with a stored update, hidden site, and empty queue", async () => {
  const dom = makeDom();
  const local = {
    updateFound: { kind: "app", version: "9.9.9", url: "https://github.com/PABLO-EXT0/grabbit/releases/tag/v9.9.9" },
    hiddenSites: ["a.com"],
  };
  globalThis.document = dom;
  globalThis.window = { close() {} };
  globalThis.chrome = {
    tabs: { query: async () => [{ id: 1, url: "https://a.com/x" }] },
    storage: {
      local: { get: async () => local, set: async () => {} },
      session: { get: async () => ({}), onChanged: { addListener() {} } },
    },
    runtime: { getManifest: () => ({ version: "1.0.0" }) },
  };
  await import("../popup.js?case=empty");
  assert.equal(dom.querySelector("#show-button").hidden, false);
  assert.equal(dom.querySelector("#send-all").hidden, true);
  assert.equal(dom.querySelector("#queue-host").textContent, "a.com");
  assert.equal(dom.querySelector("#prioritize-site").getAttribute("aria-pressed"), "false");
  assert.equal(dom.documentElement.getAttribute("data-theme"), "dark");
});

test("popup sends all detected items, and priority and queue status come from the desktop", async () => {
  const dom = makeDom();
  const sent = [];
  let refuse;
  const local = { hiddenSites: [] };
  const session = {
    "tab:2": [
      { url: "https://video.example/one.mp4", kind: "video", size: 10 * 1024 * 1024, tabTitle: "One" },
      { url: "https://video.example/two.mp4", kind: "video", size: 20 * 1024 * 1024, tabTitle: "Two" },
    ],
  };
  globalThis.document = dom;
  globalThis.window = { close() {} };
  globalThis.chrome = {
    tabs: { query: async () => [{ id: 2, url: "https://video.example/watch" }] },
    storage: {
      local: {
        get: async () => ({ ...local }),
        set: async (patch) => Object.assign(local, patch),
      },
      session: { get: async () => session, onChanged: { addListener() {} } },
    },
    runtime: {
      getManifest: () => ({ version: "1.0.0" }),
      sendMessage: async (msg) => {
        sent.push(msg);
        if (msg.type === "queueStatus") return { ok: true, active: 2, queued: 5, prioritized: false };
        if (msg.type === "prioritizeSite" && refuse) return { ok: false, error: refuse };
        return { ok: true };
      },
    },
  };
  await import("../popup.js?case=items");

  assert.equal(dom.querySelector("#queue-status").textContent, "2 downloading, 5 waiting");
  const sendAll = dom.querySelector("#send-all");
  assert.equal(sendAll.hidden, false);
  assert.equal(sendAll.textContent, "Download both");
  const [lead, second] = dom.querySelector("#items").children;
  assert.equal(lead.className, "lead");
  assert.equal(second.className, "row");

  await sendAll.dispatch("click");
  const downloads = sent.filter((m) => m.type === "download");
  assert.equal(downloads.length, 2);
  assert.equal(dom.querySelector("#queue-status").textContent, "Grabbit is running");
  assert.deepEqual(
    downloads.map((m) => m.url),
    ["https://video.example/one.mp4", "https://video.example/two.mp4"],
  );

  const prioritize = dom.querySelector("#prioritize-site");
  assert.equal(prioritize.getAttribute("aria-pressed"), "false");
  await prioritize.dispatch("click");
  assert.equal(prioritize.getAttribute("aria-pressed"), "true");
  await prioritize.dispatch("click");
  assert.equal(prioritize.getAttribute("aria-pressed"), "false");
  assert.deepEqual(
    sent.filter((m) => m.type === "prioritizeSite").map((m) => [m.host, m.prioritized]),
    [["video.example", true], ["video.example", false]],
  );
  refuse = "This needs a newer version: update the Grabbit app.";
  await prioritize.dispatch("click");
  assert.equal(prioritize.getAttribute("aria-pressed"), "false", "nothing claims success");
  assert.equal(dom.querySelector("#status").className, "error");
});

test("an unreachable app and a protected video are said plainly", async () => {
  const dom = makeDom();
  let error = "Could not reach Grabbit: Specified native messaging host not found.";
  globalThis.document = dom;
  globalThis.window = { close() {} };
  globalThis.chrome = {
    tabs: { query: async () => [{ id: 3, url: "https://v.example/x" }] },
    storage: {
      local: { get: async () => ({}), set: async () => {} },
      session: {
        get: async () => ({ "tab:3": [{ url: "https://v.example/one.mp4", kind: "video", size: 1024 * 1024, tabTitle: "One" }] }),
        onChanged: { addListener() {} },
      },
    },
    runtime: {
      getManifest: () => ({ version: "1.0.0" }),
      sendMessage: async (msg) => (msg.type === "download" ? { ok: false, error } : { ok: false }),
    },
  };
  await import("../popup.js?case=errors");
  assert.equal(dom.querySelector("#send-all").hidden, true);
  const li = dom.querySelector("#items").children[0];
  const [button] = li.children[2].children;
  await button.dispatch("click");
  assert.equal(dom.querySelector("#queue-bar").getAttribute("data-state"), "offline");
  assert.equal(button.hidden, false);
  error = "Protected (DRM) content can't be downloaded";
  await button.dispatch("click");
  assert.equal(button.hidden, true);
  assert.match(li.className, /locked/);
});

test("the film leader keeps a site's tones and names the file type", async () => {
  const { leaderLabel, mix, toneOf } = await import("../leader.js");
  assert.deepEqual(await toneOf("a.com"), await toneOf("a.com"));
  assert.equal(mix(["#000000", "#ffffff"], 0.5), "#808080");
  assert.equal(leaderLabel({ kind: "video", url: "https://a/x.webm?t=1" }), "WEBM");
  assert.equal(leaderLabel({ kind: "video", url: "https://a/videoplayback", contentType: "video/mp4" }), "MP4");
  assert.equal(leaderLabel({ kind: "audio", url: "https://a/stream" }), "AUDIO");
  assert.equal(leaderLabel({ kind: "hls", url: "https://a/x.m3u8" }), "HLS");
  assert.equal(leaderLabel({ kind: "page", url: "https://a/watch" }), "VIDEO");
});
