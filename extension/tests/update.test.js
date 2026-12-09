import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { backgroundCheck, checkForUpdate, dropStaleUpdate, reloadIfOutdated, reloadNow, safeUrl } from "../update.js";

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

// the button: a press checks, and changes nothing until pressed again
const release = (tag, ...assets) => ({ tag_name: tag, draft: false, prerelease: false, assets: assets.map((name) => ({ name })) });
const SIGNED = ["grabbit-firefox.xpi", "updates.json"];
function github(list, status = 200) {
  globalThis.fetch = async () => ({ ok: status === 200, status, json: async () => list });
}

test("Firefox: up to date", async () => {
  chrome.runtime.getBrowserInfo = async () => ({});
  github([release("v0.2.0", ...SIGNED), release("v0.1.0", ...SIGNED)]);
  assert.deepEqual(await checkForUpdate(), { kind: "current" });
});

test("Firefox: a newer signed release gets the add-on link", async () => {
  chrome.runtime.getBrowserInfo = async () => ({});
  github([release("v0.10.0", ...SIGNED), release("v0.3.0", ...SIGNED)]);
  assert.deepEqual(await checkForUpdate(), {
    kind: "firefox",
    version: "0.10.0",
    url: "https://github.com/PABLO-EXT0/grabbit/releases/download/v0.10.0/grabbit-firefox.xpi",
  });
});

test("Firefox: a newest release without its add-on is skipped", async () => {
  chrome.runtime.getBrowserInfo = async () => ({});
  github([release("v0.4.0", "grabbit-chrome-extension.zip"), release("v0.3.0", ...SIGNED)]);
  assert.equal((await checkForUpdate()).version, "0.3.0");
  github([release("v0.4.0"), release("v0.3.0", "grabbit-firefox.xpi")]); // no updates.json yet
  assert.deepEqual(await checkForUpdate(), { kind: "current" });
});

test("a failed check says so", async () => {
  chrome.runtime.getBrowserInfo = async () => ({});
  github([], 403);
  assert.deepEqual(await checkForUpdate(), { kind: "error", message: "GitHub answered 403" });
  globalThis.fetch = async () => {
    throw new TypeError("NetworkError");
  };
  assert.equal((await checkForUpdate()).kind, "error");
  github({ message: "nope" });
  assert.equal((await checkForUpdate()).kind, "error");
});

test("Chrome: files the app installed reload, once pressed", async () => {
  github([release("v0.2.0")]);
  assert.deepEqual(await checkForUpdate(), { kind: "reload", version: "0.3.0" });
  assert.equal(reloads, 0);
  await reloadNow("0.3.0"); // no 5-minute wait, and not stopped by the automatic reload's limit
  assert.equal(reloads, 1);
  await stored.local.set({ reloadedFor: "0.3.0" });
  assert.equal((await checkForUpdate()).kind, "folder"); // still old after the reload
  installed = "0.4.0";
  assert.equal((await checkForUpdate()).kind, "reload");
});

test("Chrome: a release the app does not have yet points to the app", async () => {
  installed = "0.2.0";
  github([release("v0.5.0"), release("v0.2.0")]);
  assert.deepEqual(await checkForUpdate(), {
    kind: "app",
    version: "0.5.0",
    url: "https://github.com/PABLO-EXT0/grabbit/releases/tag/v0.5.0",
  });
  installed = null; // app not installed
  github([release("v0.2.0"), release("v0.5.0-rc1"), { ...release("v9.0.0"), draft: true }]);
  assert.deepEqual(await checkForUpdate(), { kind: "current" });
});

test("only this project's GitHub pages are opened", () => {
  assert.ok(safeUrl("https://github.com/PABLO-EXT0/grabbit/releases/tag/v1.2.2"));
  for (const url of [
    "https://github.com/evil/grabbit/",
    "https://github.com/PABLO-EXT0/grabbit/../../evil",
    "http://github.com/PABLO-EXT0/grabbit/",
    "https://github.com.evil.com/PABLO-EXT0/grabbit/",
    "javascript:1",
    undefined,
  ])
    assert.equal(safeUrl(url), false, String(url));
});

test("background check flags a newer release and clears the flag when current", async () => {
  const badges = [];
  stored.local.remove = async (key) => void delete stored.local.values[key];
  chrome.action = { setBadgeText: async ({ text }) => void badges.push(text) };
  chrome.runtime.getBrowserInfo = undefined;
  await backgroundCheck();
  assert.deepEqual(stored.local.values.updateFound, { kind: "reload", version: "0.3.0" });
  assert.deepEqual(badges, ["↑"]);
  installed = "0.2.0";
  globalThis.fetch = async () => ({ ok: true, json: async () => [] });
  await backgroundCheck();
  assert.equal(stored.local.values.updateFound, undefined);
  assert.deepEqual(badges, ["↑", ""]);
});

test("a stored update that is installed now is dropped with its badge", async () => {
  const badges = [];
  stored.local.remove = async (key) => void delete stored.local.values[key];
  chrome.action = { setBadgeText: async ({ text }) => void badges.push(text) };
  stored.local.values.updateFound = { kind: "reload", version: "0.3.0" };
  await dropStaleUpdate();
  assert.ok(stored.local.values.updateFound); // 0.3.0 is still newer than 0.2.0
  stored.local.values.updateFound.version = "0.2.0";
  await dropStaleUpdate();
  assert.equal(stored.local.values.updateFound, undefined);
  assert.deepEqual(badges, [""]);
});
