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
    prioritizedSites: [],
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

test("popup sends all detected items and toggles prioritize-site persistence safely", async () => {
  const dom = makeDom();
  const sent = [];
  const local = { hiddenSites: [], prioritizedSites: [] };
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
        if (msg.type === "queueStatus") throw new Error("unsupported");
        return { ok: true };
      },
    },
  };
  await import("../popup.js?case=items");

  const sendAll = dom.querySelector("#send-all");
  assert.equal(sendAll.hidden, false);
  assert.match(sendAll.textContent, /Send all detected \(2\)/);

  await sendAll.dispatch("click");
  const downloads = sent.filter((m) => m.type === "download");
  assert.equal(downloads.length, 2);
  assert.deepEqual(
    downloads.map((m) => m.url),
    ["https://video.example/one.mp4", "https://video.example/two.mp4"],
  );

  const prioritize = dom.querySelector("#prioritize-site");
  assert.equal(prioritize.getAttribute("aria-pressed"), "false");
  await prioritize.dispatch("click");
  assert.equal(prioritize.getAttribute("aria-pressed"), "true");
  assert.deepEqual(local.prioritizedSites, ["video.example"]);

  await prioritize.dispatch("click");
  assert.equal(prioritize.getAttribute("aria-pressed"), "false");
  assert.deepEqual(local.prioritizedSites, []);
});
