import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { reloadIfOutdated } from "../update.js";

const MINUTE = 60_000;
let installed, asked, reloads, stored;

function area() {
  const values = {};
  return {
    values,
    get: async (key) => (key in values ? { [key]: values[key] } : {}),
    set: async (items) => void Object.assign(values, items),
  };
}

beforeEach(() => {
  [installed, asked, reloads] = ["0.3.0", [], 0];
  stored = { local: area(), session: area() };
  globalThis.chrome = {
    storage: stored,
    runtime: {
      getManifest: () => ({ version: "0.2.0" }),
      sendNativeMessage: async (host, message) => {
        asked.push([host, message]);
        return { ok: true, extension: installed };
      },
      reload: () => reloads++,
    },
  };
});

test("reloads when the installed extension is newer", async () => {
  await reloadIfOutdated(0);
  assert.deepEqual(asked, [["com.grabbit.host", { type: "version" }]]);
  assert.equal(reloads, 1);
});

test("stays for the same, an older or no installed version", async () => {
  for (const [at, version] of ["0.2.0", "0.1.9", null, "soon"].entries()) {
    installed = version;
    await reloadIfOutdated(at * 10 * MINUTE);
  }
  assert.equal(reloads, 0);
});

test("compares versions by number", async () => {
  installed = "0.10.0";
  await reloadIfOutdated(0);
  assert.equal(reloads, 1);
});

// an extension loaded from some other folder stays old after reloading: never loop
test("reloads at most once for each installed version", async () => {
  await reloadIfOutdated(0);
  stored.session = chrome.storage.session = area(); // a reload empties it
  await reloadIfOutdated(10 * MINUTE);
  assert.equal(reloads, 1);
  installed = "0.4.0";
  await reloadIfOutdated(20 * MINUTE);
  assert.equal(reloads, 2);
});

test("asks the app at most every five minutes", async () => {
  installed = "0.2.0";
  for (const at of [0, MINUTE, 4 * MINUTE, 5 * MINUTE]) await reloadIfOutdated(at);
  assert.equal(asked.length, 2);
});

test("an app that cannot answer changes nothing", async () => {
  chrome.runtime.sendNativeMessage = async () => {
    throw new Error("Specified native messaging host not found.");
  };
  await reloadIfOutdated(0);
  chrome.runtime.sendNativeMessage = async () => ({ ok: false, error: "Unknown request." });
  await reloadIfOutdated(10 * MINUTE);
  assert.equal(reloads, 0);
});

test("Firefox updates itself through update_url instead", async () => {
  chrome.runtime.getBrowserInfo = async () => ({ name: "Firefox" });
  await reloadIfOutdated(0);
  assert.deepEqual(asked, []);
  const manifest = JSON.parse(readFileSync(new URL("../manifest.json", import.meta.url)));
  assert.equal(
    manifest.browser_specific_settings.gecko.update_url,
    "https://github.com/PABLO-EXT0/grabbit/releases/latest/download/updates.json",
  );
});
