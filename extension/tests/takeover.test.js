import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { MIN_BYTES, takeOver } from "../takeover.js";

let calls, stored, sent, reply, later;

beforeEach(() => {
  calls = [];
  stored = { takeOver: true };
  sent = undefined;
  reply = { ok: true, id: 1 };
  later = [{ state: "complete" }]; // what the browser says about a download asked again
  globalThis.chrome = {
    storage: {
      local: {
        get: async (key) => ({ [key]: stored[key] }),
        set: async (values) => Object.assign(stored, values),
      },
    },
    cookies: {
      getAll: async (query) => (calls.push(["cookies", query]), [{ name: "s", value: "1" }]),
    },
    downloads: {
      cancel: async (id) => calls.push(["cancel", id]),
      search: async ({ id }) => [{ ...download(), id, ...(later.shift() ?? later.at(-1)) }],
    },
    runtime: {
      sendNativeMessage: async (host, message) => {
        sent = message;
        if (reply instanceof Error) throw reply;
        return reply;
      },
    },
  };
});

const download = (extra) => ({
  id: 7,
  url: "https://files.example/get?id=1",
  filename: "/home/me/Downloads/big file.iso",
  referrer: "https://files.example/page",
  state: "in_progress",
  totalBytes: MIN_BYTES,
  incognito: false,
  ...extra,
});

const cancelled = () => calls.some(([name]) => name === "cancel");

test("hands a large download to the app, then cancels it in the browser", async () => {
  await takeOver(download({ cookieStoreId: "firefox-container-1" }), new Set());
  assert.equal(sent.url, "https://files.example/get?id=1");
  assert.equal(sent.kind, "file");
  assert.equal(sent.filename, "big file.iso");
  assert.equal(sent.referer, "https://files.example/page");
  assert.equal(sent.cookies, "s=1");
  assert.deepEqual(calls[0], [
    "cookies",
    { url: download().url, storeId: "firefox-container-1" },
  ]);
  assert.deepEqual(calls.at(-1), ["cancel", 7]);
});

test("asks for the address the download was redirected to", async () => {
  await takeOver(download({ finalUrl: "https://cdn.example/f.iso" }), new Set());
  assert.equal(sent.url, "https://cdn.example/f.iso");
});

test("keeps the browser download when the app does not take it", async () => {
  for (const failure of [{ ok: false, error: "disk full" }, new Error("no host")]) {
    reply = failure;
    await takeOver(download(), new Set());
    assert.equal(cancelled(), false);
    assert.match(stored.takeOverError, /big file\.iso.*(disk full|no host)/);
  }
  reply = { ok: true, id: 2 };
  await takeOver(download(), new Set());
  assert.equal(stored.takeOverError, "");
});

test("waits for the size when the browser does not know it yet (Firefox)", async () => {
  later = [{ totalBytes: -1 }, { totalBytes: MIN_BYTES }];
  await takeOver(download({ totalBytes: -1 }), new Set());
  assert.deepEqual(calls.at(-1), ["cancel", 7]);
});

test("leaves other downloads to the browser", async () => {
  const posted = "https://files.example/export";
  const others = [
    download({ totalBytes: MIN_BYTES - 1 }),
    download({ totalBytes: -1 }),
    download({ url: "blob:https://files.example/1" }),
    download({ url: "data:text/plain,hi" }),
    download({ incognito: true }),
    download({ state: "complete" }),
    download({ byExtensionId: "other@example" }),
    download({ url: posted }), // asking again would not repeat the form that was sent
  ];
  for (const item of others) await takeOver(item, new Set([posted]));
  assert.equal(sent, undefined);
  stored.takeOver = false;
  await takeOver(download(), new Set());
  assert.equal(sent, undefined);
  assert.equal(cancelled(), false);
});

test("the size threshold comes from the stored setting (MB), default 10", async () => {
  later = [{}];
  stored.takeOverMb = 50;
  await takeOver(download({ totalBytes: 20 * 1024 * 1024 }), new Set());
  assert.equal(sent, undefined, "20 MB is below 50 MB");
  await takeOver(download({ totalBytes: 50 * 1024 * 1024 }), new Set());
  assert.equal(sent.kind, "file");
  sent = undefined;
  delete stored.takeOverMb;
  await takeOver(download({ totalBytes: 9 * 1024 * 1024 }), new Set());
  assert.equal(sent, undefined);
  stored.takeOverMb = "junk";
  await takeOver(download({ totalBytes: MIN_BYTES }), new Set());
  assert.equal(sent.kind, "file");
});
