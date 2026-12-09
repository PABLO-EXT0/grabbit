import assert from "node:assert/strict";
import { test } from "node:test";

// Loads the real popup.js against stubs: catches errors that stop it half way (e.g. use before init).
test("the popup runs to the end with a stored update and a hidden site", async () => {
  const el = () =>
    new Proxy(function () {}, {
      get: (t, k) => (k === "hidden" || k === "textContent" ? t[k] : k === "children" ? [] : el()),
      set: (t, k, v) => ((t[k] = v), true),
      apply: () => el(),
    });
  const shown = el();
  const local = { updateFound: { kind: "app", version: "9.9.9", url: "https://github.com/PABLO-EXT0/grabbit/releases/tag/v9.9.9" }, hiddenSites: ["a.com"] };
  globalThis.document = { querySelector: () => shown, createElement: el, createElementNS: el };
  globalThis.window = { close() {} };
  globalThis.chrome = {
    tabs: { query: async () => [{ id: 1, url: "https://a.com/x" }] },
    storage: {
      local: { get: async () => local, set: async () => {} },
      session: { get: async () => ({}), onChanged: { addListener() {} } },
    },
    runtime: { getManifest: () => ({ version: "1.0.0" }) },
  };
  await import("../popup.js");
  assert.equal(shown.hidden, false); // the show-button block ran (last in the module)
});
