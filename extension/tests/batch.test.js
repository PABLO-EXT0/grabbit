import assert from "node:assert/strict";
import { test } from "node:test";
import "../kvs.js";
import { statusMessage } from "../bridge.js";

const K = globalThis.GrabbitKVS;
const links = (n) => Array.from({ length: n }, (_, i) => ({ id: String(i), url: `https://s.test/v/${i}/`, title: `T${i}` }));

/** A fake app: each job runs for `ticks` polls, then ends as `outcomes[id]` (default "done"). */
function world({ outcomes = {}, ticks = 2, legacy = false, sendFails = {} } = {}) {
  const log = [];
  const jobs = new Map();
  let minted = 0;
  const live = new Set();
  let failedOnce = false;
  const w = {
    log,
    clock: 0,
    maxActive: 0,
    maxActiveAfterFailure: 0,
    o: {
      resolve: async (l) => (log.push(`resolve ${l.id}`), { url: `https://m.test/${l.id}?t=${++minted}`, pageUrl: l.url, title: l.title }),
      send: async (item) => {
        const n = item.url.match(/test\/(\d+)/)[1];
        if (sendFails[n]-- > 0) return (log.push(`send ${n} fail`), { ok: false, error: "boom" });
        const id = jobs.size + 1;
        jobs.set(id, { n, polls: 0 });
        live.add(id);
        w.maxActive = Math.max(w.maxActive, live.size);
        if (failedOnce) w.maxActiveAfterFailure = Math.max(w.maxActiveAfterFailure, live.size);
        log.push(`send ${n}`);
        return { ok: true, id };
      },
      status: async (id) => {
        if (legacy) return { ok: false, error: "Unknown request." };
        const j = jobs.get(id);
        j.polls++;
        const end = j.polls > ticks;
        if (end) {
          live.delete(id);
          if ((outcomes[j.n] ?? "done") !== "done") failedOnce = true;
        }
        return { ok: true, status: end ? (outcomes[j.n] ?? "done") : "running", downloaded: j.polls };
      },
      sleep: async (ms) => void (w.clock += ms),
      now: () => w.clock,
    },
  };
  return w;
}

test("with concurrency 1 each video is resolved after the previous one has finished", async () => {
  const w = world();
  const out = await K.runBatch(links(3), { ...w.o, concurrency: 1 });
  assert.deepEqual(w.log, ["resolve 0", "send 0", "resolve 1", "send 1", "resolve 2", "send 2"]);
  assert.deepEqual([out.sent, out.failed, out.skipped], [3, 0, 0]);
  assert.equal(w.maxActive, 1);
});

test("the next video is sent once the previous one has started, not when it is done", async () => {
  const w = world({ ticks: 5 });
  const events = [];
  const send = w.o.send;
  w.o.send = async (i) => (events.push(`sent ${i.url.match(/test\/(\d+)/)[1]}`), send(i));
  const status = w.o.status;
  w.o.status = async (id) => {
    const r = await status(id);
    if (r.status === "done") events.push(`done ${id - 1}`);
    return r;
  };
  const out = await K.runBatch(links(2), w.o);
  assert.deepEqual(events.slice(0, 2), ["sent 0", "sent 1"]);
  assert.ok(events.indexOf("sent 1") < events.indexOf("done 0"));
  assert.deepEqual([out.sent, out.failed], [2, 0]);
});

test("a video is not sent while the previous one has not started", async () => {
  const w = world({ ticks: 3 });
  const status = w.o.status;
  w.o.status = async (id) => {
    const r = await status(id);
    return id === 1 && r.status === "running" && r.downloaded < 3 ? { ...r, downloaded: 0 } : r;
  };
  const sentAt = [];
  const send = w.o.send;
  w.o.send = async (i) => (sentAt.push(w.clock), send(i));
  await K.runBatch(links(2), w.o);
  assert.ok(sentAt[1] - sentAt[0] >= 3 * 2000);
});

test("at most 3 jobs are active at once by default, and the option changes it", async () => {
  const w = world({ ticks: 6 });
  const out = await K.runBatch(links(7), w.o);
  assert.equal(w.maxActive, 3);
  assert.equal(out.sent, 7);
  const w2 = world({ ticks: 6 });
  await K.runBatch(links(7), { ...w2.o, concurrency: 2 });
  assert.equal(w2.maxActive, 2);
});

test("a failure with newer links minted drops to one at a time and retries that video", async () => {
  const w = world({ ticks: 3, outcomes: { 0: "failed" } });
  const out = await K.runBatch(links(5), w.o);
  assert.deepEqual([out.sent, out.failed, out.skipped], [4, 1, 0]);
  assert.equal(w.log.filter((l) => l === "send 0").length, 2); // retried once, with a fresh link
  assert.equal(w.log.filter((l) => l === "resolve 0").length, 2);
  // 0, 1, 2 overlapped; after the failure nothing runs beside anything else
  assert.equal(w.maxActiveAfterFailure, 1);
});

test("a failure of the newest job does not reduce the concurrency", async () => {
  const w = world({ ticks: 3, outcomes: { 0: "failed" } });
  const out = await K.runBatch(links(1), w.o);
  assert.equal(out.failed, 1);
  assert.equal(w.log.filter((l) => l === "send 0").length, 2);
});

test("an old app is sent videos one at a time, a gap apart", async () => {
  const w = world({ legacy: true });
  const out = await K.runBatch(links(3), { ...w.o, gapMs: 5000, rand: () => 0.5 });
  assert.deepEqual(w.log, ["resolve 0", "send 0", "resolve 1", "send 1", "resolve 2", "send 2"]);
  assert.equal(out.sent, 3);
  assert.ok(w.clock >= 15000);
});

test("old: each video is resolved after the previous one has finished", async () => {
  const w = world();
  const out = await K.runBatch(links(3), { ...w.o, concurrency: 1 });
  assert.deepEqual(w.log, ["resolve 0", "send 0", "resolve 1", "send 1", "resolve 2", "send 2"]);
  assert.deepEqual([out.sent, out.failed, out.skipped], [3, 0, 0]);
});

test("a failed job is re-resolved once, then skipped", async () => {
  const w = world({ outcomes: { 1: "failed" } });
  const out = await K.runBatch(links(3), { ...w.o, concurrency: 1 });
  assert.deepEqual(w.log.filter((l) => l.endsWith("1")), ["resolve 1", "send 1", "resolve 1", "send 1"]);
  assert.deepEqual([out.sent, out.failed], [2, 1]);
  assert.equal(w.log.at(-1), "send 2");
});

test("a refused add is retried with a fresh link", async () => {
  const w = world({ sendFails: { 0: 1 } });
  const out = await K.runBatch(links(1), w.o);
  assert.deepEqual(w.log, ["resolve 0", "send 0 fail", "resolve 0", "send 0"]);
  assert.equal(out.sent, 1);
});

test("a video that cannot be resolved is skipped", async () => {
  const w = world();
  const inner = w.o.resolve;
  w.o.resolve = async (l) => (l.id === "0" ? null : inner(l));
  const out = await K.runBatch(links(2), w.o);
  assert.deepEqual([out.sent, out.skipped, out.failed], [1, 1, 0]);
});

test("stop ends the batch after the current item", async () => {
  const w = world();
  let stop = false;
  const send = w.o.send;
  w.o.send = async (i) => ((stop = true), send(i));
  const out = await K.runBatch(links(3), { ...w.o, stopped: () => stop });
  assert.deepEqual(w.log, ["resolve 0", "send 0"]);
  assert.deepEqual([out.sent, out.stopped], [1, true]);
});

test("an old app (Unknown request.) gets a fixed gap instead of status polls", async () => {
  const w = world({ legacy: true });
  const out = await K.runBatch(links(2), { ...w.o, gapMs: 5000, rand: () => 0.5 });
  assert.equal(out.legacy, true);
  assert.equal(out.sent, 2);
  assert.ok(w.clock >= 10000);
});

test("a job that makes no progress for the idle time is given up on", async () => {
  const w = world();
  w.o.status = async () => ({ ok: true, status: "running", downloaded: 5 });
  const out = await K.runBatch(links(1), { ...w.o, idleMs: 60_000 });
  assert.equal(out.failed, 1);
});

test("progress is reported per video", async () => {
  const w = world();
  const seen = [];
  await K.runBatch(links(2), { ...w.o, progress: (p) => seen.push(`${p.index}/${p.total} ${p.state}`) });
  assert.deepEqual(seen, ["1/2 resolving", "1/2 downloading", "2/2 resolving", "2/2 downloading"]);
});

test("the status message names the job", () => {
  assert.deepEqual(statusMessage(7), { type: "status", id: 7 });
});

const PAGE = "https://playlist-site.example/videos/1/x/";
const GET = "https://playlist-site.example/get_video/28/abc/1/1_720p.mp4/?v-acctoken=t";
const STORE = "https://st43.playlist-site.example/remote_control.php?file=o&acctoken=t";

test("redirectTarget accepts https storage hosts of the page's site only", () => {
  assert.equal(K.redirectTarget(STORE, PAGE), STORE);
  assert.equal(K.redirectTarget("/remote_control.php?x=1", PAGE, GET), "https://playlist-site.example/remote_control.php?x=1");
  assert.equal(K.redirectTarget("http://st43.playlist-site.example/a", PAGE), "");
  assert.equal(K.redirectTarget("https://evil.example/a", PAGE), "");
  assert.equal(K.redirectTarget("https://playlist-site.example.evil.example/a", PAGE), "");
  assert.equal(K.redirectTarget("https://u:p@st1.playlist-site.example/a", PAGE), "");
  assert.equal(K.redirectTarget("nonsense", ""), "");
});

test("storageLink swaps in the redirect target, else keeps the link", async () => {
  assert.deepEqual(await K.storageLink(GET, PAGE, async () => STORE), { url: STORE, redirected: true });
  assert.deepEqual(await K.storageLink(GET, PAGE, async () => ""), { url: GET, redirected: false });
  assert.deepEqual(await K.storageLink(GET, PAGE, async () => "https://evil.example/x"), { url: GET, redirected: false });
  assert.deepEqual(
    await K.storageLink(GET, PAGE, async () => {
      throw new Error("x");
    }),
    { url: GET, redirected: false },
  );
});

test("runBatch sends the storage link from the resolver, or the fallback", async () => {
  const sent = [];
  const out = await K.runBatch(links(2), {
    resolve: async (l) => {
      const found = await K.storageLink(GET + l.id, PAGE, async () => (l.id === "0" ? STORE : ""));
      return { url: found.url, pageUrl: l.url, title: l.title };
    },
    send: async (item) => (sent.push(item.url), { ok: true }),
    sleep: async () => {},
    gapMs: 0,
  });
  assert.deepEqual(sent, [STORE, GET + "1"]);
  assert.equal(out.sent, 2);
});

test("sendAll sends every video without waiting for downloads and counts skips", async () => {
  const sent = [];
  const out = await K.sendAll(links(5), {
    resolve: async (l) => ({ url: `https://m.test/${l.id}`, pageUrl: l.url }),
    send: async (item) => (sent.push(item.url), item.url.endsWith("/2") ? { ok: true, skipped: "already downloaded" } : { ok: true, id: sent.length }),
    sleep: async () => assert.fail("no waiting for a current app"),
  });
  assert.equal(sent.length, 5);
  assert.deepEqual({ sent: out.sent, skipped: out.skipped, failed: out.failed }, { sent: 4, skipped: 1, failed: 0 });
});

test("sendAll retries once, counts failures and stops on request", async () => {
  let calls = 0;
  const out = await K.sendAll(links(4), {
    resolve: async (l) => (l.id === "1" ? null : { url: `https://m.test/${l.id}` }),
    send: async () => ({ ok: true, id: ++calls }),
    sleep: async () => {},
    stopped: () => calls >= 2,
  });
  assert.deepEqual({ sent: out.sent, failed: out.failed, stopped: out.stopped }, { sent: 2, failed: 1, stopped: true });
});

test("sendAll gives an old app a gap after each video", async () => {
  const gaps = [];
  const out = await K.sendAll(links(2), {
    resolve: async (l) => ({ url: `https://m.test/${l.id}` }),
    send: async () => ({ ok: true }),
    sleep: async (ms) => void gaps.push(ms),
    gapMs: 7,
    rand: () => 0.5,
  });
  assert.equal(out.legacy, true);
  assert.deepEqual(gaps, [7, 7]);
});

test("sendAll waits the gap before retrying a failed resolve", async () => {
  const sleeps = [];
  let tries = 0;
  const out = await K.sendAll(links(1), {
    resolve: async () => (++tries === 1 ? null : { url: "https://m.test/1" }),
    send: async () => ({ ok: true, id: 1 }),
    sleep: async (ms) => void sleeps.push(ms),
    gapMs: 1234,
    rand: () => 0.5,
  });
  assert.equal(out.sent, 1);
  assert.deepEqual(sleeps, [1234]);
});

test("summary shows sent / already had / failed separately", () => {
  assert.equal(K.summary({ sent: 90, skipped: 40, failed: 6, error: "challenge" }, 136), "Sent 90, already had 40, failed 6 (of 136): challenge.");
  assert.equal(K.summary({ sent: 3, skipped: 0, failed: 0, error: "" }, 3), "Sent 3, already had 0, failed 0 (of 3).");
});

test("sendAll retries four times with a growing pause", async () => {
  const sleeps = [];
  let tries = 0;
  const out = await K.sendAll(links(1), {
    resolve: async (l) => (++tries < 4 ? null : { url: `https://m.test/${l.id}` }),
    send: async () => ({ ok: true, id: 1 }),
    sleep: async (ms) => void sleeps.push(ms),
    gapMs: 10,
    rand: () => 0.5,
  });
  assert.deepEqual(sleeps, [10, 20, 30]);
  assert.equal(out.sent, 1);
});

test("a storage link on another domain is taken", () => {
  const other = "https://cdn.other.example/remote_control.php?file=o";
  assert.equal(K.redirectTarget(other, PAGE), other);
  assert.equal(K.redirectTarget("https://cdn.other.example/a.mp4", PAGE), "");
});
