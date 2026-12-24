import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { MIN_BYTES, recoverTakeovers, takeOver, WAIT_MS } from "../takeover.js";

let calls, stored, sent, reply, later, status, abandoned;

let time = 0;
const clock = { sleep: async (ms) => (time += ms), now: () => time };

beforeEach(() => {
  calls = [];
  stored = { takeOver: true };
  sent = undefined;
  reply = { ok: true, id: 1 };
  status = [{ ok: true, status: "running", downloaded: 1 }]; // the app's answers about the job
  abandoned = { ok: true, downloaded: 0 };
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
      pause: async (id) => calls.push(["pause", id]),
      resume: async (id) => calls.push(["resume", id]),
      search: async ({ id }) => [{ ...download(), id, ...(later.shift() ?? later.at(-1)) }],
    },
    runtime: {
      sendNativeMessage: async (host, message) => {
        if (message.type === "status") return status.length > 1 ? status.shift() : status[0];
        if (message.type === "abandon") return (calls.push(["abandon", message.id]), abandoned);
        calls.push(["send"]);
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
  await takeOver(download({ cookieStoreId: "firefox-container-1" }), new Set(), clock);
  assert.equal(sent.url, "https://files.example/get?id=1");
  assert.equal(sent.kind, "file");
  assert.equal(sent.filename, "big file.iso");
  assert.equal(sent.takeover, true);
  assert.equal(sent.referer, "https://files.example/page");
  assert.equal(sent.cookies, "s=1");
  assert.deepEqual(calls.find(([name]) => name === "cookies")[1], {
    url: download().url,
    storeId: "firefox-container-1",
  });
  assert.deepEqual(calls.map(([name]) => name), ["pause", "cookies", "send", "cancel"]);
  assert.deepEqual(calls.at(-1), ["cancel", 7]);
});

test("asks for the address the download was redirected to", async () => {
  await takeOver(download({ finalUrl: "https://cdn.example/f.iso" }), new Set(), clock);
  assert.equal(sent.url, "https://cdn.example/f.iso");
});

test("keeps the browser download when the app does not take it", async () => {
  for (const failure of [{ ok: false, error: "disk full" }, new Error("no host")]) {
    reply = failure;
    await takeOver(download(), new Set(), clock);
    assert.equal(cancelled(), false);
    assert.match(stored.takeOverError, /big file\.iso.*(disk full|no host)/);
  }
  reply = { ok: true, id: 2 };
  await takeOver(download(), new Set(), clock);
  assert.equal(stored.takeOverError, "");
});

test("waits for the size when the browser does not know it yet (Firefox)", async () => {
  later = [{ totalBytes: -1 }, { totalBytes: MIN_BYTES }];
  await takeOver(download({ totalBytes: -1 }), new Set(), clock);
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
  for (const item of others) await takeOver(item, new Set([posted]), clock);
  assert.equal(sent, undefined);
  stored.takeOver = false;
  await takeOver(download(), new Set(), clock);
  assert.equal(sent, undefined);
  assert.equal(cancelled(), false);
});

test("the size threshold comes from the stored setting (MB), default 10", async () => {
  later = [{}];
  stored.takeOverMb = 50;
  await takeOver(download({ totalBytes: 20 * 1024 * 1024 }), new Set(), clock);
  assert.equal(sent, undefined, "20 MB is below 50 MB");
  await takeOver(download({ totalBytes: 50 * 1024 * 1024 }), new Set(), clock);
  assert.equal(sent.kind, "file");
  sent = undefined;
  delete stored.takeOverMb;
  await takeOver(download({ totalBytes: 9 * 1024 * 1024 }), new Set(), clock);
  assert.equal(sent, undefined);
  stored.takeOverMb = "junk";
  await takeOver(download({ totalBytes: MIN_BYTES }), new Set(), clock);
  assert.equal(sent.kind, "file");
});

const did = () => calls.map(([name]) => name).filter((name) => name !== "cookies");

test("cancels the browser copy only once the app reports bytes", async () => {
  status = [{ ok: true, status: "queued", downloaded: 0 }, { ok: true, status: "running", downloaded: 0 }, { ok: true, status: "running", downloaded: 4096 }];
  await takeOver(download(), new Set(), clock);
  assert.deepEqual(did(), ["pause", "send", "cancel"]);
  assert.deepEqual(stored.takeovers, {});
});

test("resumes the browser download when the app cannot fetch it", async () => {
  for (const answer of [{ ok: true, status: "failed", downloaded: 0 }, { ok: true, status: "queued", downloaded: 0 }]) {
    calls = [];
    status = [answer];
    const began = time;
    await takeOver(download(), new Set(), clock);
    assert.deepEqual(did(), ["pause", "send", "abandon", "resume"]);
    assert.ok(time - began <= WAIT_MS);
    assert.match(stored.takeOverError, /stayed in the browser/);
  }
});

test("bytes that arrive at the last moment still move the download", async () => {
  status = [{ ok: true, status: "queued", downloaded: 0 }];
  abandoned = { ok: true, downloaded: 10 };
  await takeOver(download(), new Set(), clock);
  assert.equal(did().at(-1), "cancel");
});

test("an app too old to report status is trusted as before", async () => {
  status = [{ ok: false, error: "Unknown request." }];
  await takeOver(download(), new Set(), clock);
  assert.deepEqual(did(), ["pause", "send", "cancel"]);
});

test("a takeover cut short is finished at the next start", async () => {
  const url = download().url;
  stored.takeovers = { 7: { url, job: null }, 8: { url: "https://other.example/x", job: 3 } };
  later = [{ paused: true, state: "in_progress" }, { paused: true, state: "in_progress" }];
  await recoverTakeovers(clock);
  assert.deepEqual(did(), ["resume"]);
  assert.deepEqual(stored.takeovers, {});
});
