import assert from "node:assert/strict";
import { test } from "node:test";
import "../kvs.js";
import { createLinkLoop } from "../links.js";
import { linkMessage, pageJob } from "../bridge.js";

const K = globalThis.GrabbitKVS;
const links = (n) => Array.from({ length: n }, (_, i) => ({ id: String(i), url: `https://s.test/v/${i}/`, title: `T${i}` }));

test("queueAll sends every video at once in chunks, without reading any page", async () => {
  const calls = [];
  const out = await K.queueAll(links(250), {
    chunk: 100,
    sendMany: async (chunk) => (calls.push(chunk.length), { ok: true, results: chunk.map(() => ({ ok: true, id: 1 })) }),
    sleep: async () => {},
  });
  assert.deepEqual(calls, [100, 100, 50]);
  assert.deepEqual([out.sent, out.skipped, out.failed], [250, 0, 0]);
});

test("queueAll counts skipped and failed videos apart and retries a lost chunk", async () => {
  let n = 0;
  const out = await K.queueAll(links(3), {
    sendMany: async () =>
      ++n === 1
        ? { ok: false, error: "no app" }
        : { ok: true, results: [{ ok: true, skipped: "already downloaded" }, { ok: true, id: 2 }, { ok: false, error: "bad" }] },
    sleep: async () => {},
  });
  assert.equal(n, 2);
  assert.deepEqual([out.sent, out.skipped, out.failed, out.error], [1, 1, 1, "no app"]);
});

test("queueAll gives up on a chunk after four tries", async () => {
  const out = await K.queueAll(links(2), { sendMany: async () => ({ ok: false, error: "x" }), sleep: async () => {} });
  assert.deepEqual([out.sent, out.failed], [0, 2]);
});

test("a page job carries the permalink as url and page_url, and asks to be deduped", () => {
  assert.deepEqual(pageJob({ url: "https://s.test/v/1/", title: "A" }), {
    url: "https://s.test/v/1/",
    page_url: "https://s.test/v/1/",
    title: "A",
    dedupe: true,
    needs_link: true,
  });
});

test("the link message names the job and uses the video page as Referer", () => {
  const m = linkMessage(7, {
    url: "https://st.s.test/a.mp4", kind: "video", kvs: true, pageUrl: "https://s.test/v/1/",
    userAgent: "UA", cookies: [{ name: "a", value: "1" }],
  });
  assert.deepEqual(m, { type: "link", id: 7, url: "https://st.s.test/a.mp4", referer: "https://s.test/v/1/", user_agent: "UA", cookies: "a=1" });
});

/** A fake app with `n` waiting jobs that hands out at most `slots` per poll. */
function fakeApp(n, { slots = 3, failIds = new Set() } = {}) {
  const waiting = new Set(Array.from({ length: n }, (_, i) => i + 1));
  const asked = new Set();
  const delivered = [];
  const failed = [];
  return {
    delivered, failed,
    async ask(m) {
      if (m.type === "links_wanted") {
        for (const id of waiting) if (asked.size < slots) asked.add(id);
        return { ok: true, waiting: waiting.size, jobs: [...asked].map((id) => ({ id, page_url: `https://s.test/v/${id}/` })) };
      }
      if (m.type === "link_failed") return (failed.push(m.id), waiting.delete(m.id), asked.delete(m.id), { ok: true });
      return { ok: false };
    },
    deliver: async (id) => (delivered.push(id), waiting.delete(id), asked.delete(id), { ok: true }),
  };
}

test("the loop resolves each wanted job once, delivers it, and stops when the app has none waiting", async () => {
  const app = fakeApp(7);
  const resolved = [];
  let idle = 0;
  const loop = createLinkLoop({
    ask: app.ask,
    deliver: app.deliver,
    resolve: async (job) => (resolved.push(job.id), { url: `https://st.s.test/${job.id}.mp4` }),
    sleep: async () => {},
    onIdle: () => void idle++,
  });
  await loop.run();
  assert.deepEqual(resolved.sort((a, b) => a - b), [1, 2, 3, 4, 5, 6, 7]);
  assert.equal(app.delivered.length, 7);
  assert.equal(idle, 1);
  assert.equal(loop.running, false);
});

test("a job that cannot be resolved is reported to the app as failed", async () => {
  const app = fakeApp(2);
  const loop = createLinkLoop({
    ask: app.ask,
    deliver: app.deliver,
    resolve: async (job) => {
      if (job.id === 1) throw new Error("challenge");
      return { url: "https://st.s.test/2.mp4" };
    },
    sleep: async () => {},
  });
  await loop.run();
  assert.deepEqual(app.failed, [1]);
  assert.deepEqual(app.delivered, [2]);
});

test("an old app (Unknown request) ends the loop at once; a vanished app after a few errors", async () => {
  let calls = 0;
  await createLinkLoop({ ask: async () => (calls++, { ok: false, error: "Unknown request." }), resolve() {}, deliver() {}, sleep: async () => {} }).run();
  assert.equal(calls, 1);
  calls = 0;
  await createLinkLoop({ ask: async () => (calls++, { ok: false, error: "Grabbit is not running." }), resolve() {}, deliver() {}, sleep: async () => {} }).run();
  assert.equal(calls, 5);
});

test("two runs at once share one loop", async () => {
  const app = fakeApp(3);
  let resolves = 0;
  const loop = createLinkLoop({ ask: app.ask, deliver: app.deliver, resolve: async () => (resolves++, { url: "https://x.test/a.mp4" }), sleep: async () => {} });
  await Promise.all([loop.run(), loop.run()]);
  assert.equal(resolves, 3);
});

test("a resolve that never answers (its tab was closed) is given up on and reported", async () => {
  const app = fakeApp(1);
  const loop = createLinkLoop({ ask: app.ask, deliver: app.deliver, resolve: () => new Promise(() => {}), sleep: (ms) => new Promise((r) => setTimeout(r, 1)), jobMs: 20 });
  await loop.run();
  assert.deepEqual(app.failed, [1]);
});

test("a rate-limited page is reported as rate_limited with retry_after, and the site is paused", async () => {
  let t = 0;
  const sent = [];
  let resolved = 0;
  const jobs = [{ id: 1, page_url: "https://s.test/v/1/" }, { id: 2, page_url: "https://s.test/v/2/" }, { id: 3, page_url: "https://o.test/v/3/" }];
  let polled = 0;
  const loop = createLinkLoop({
    now: () => t,
    ask: async (m) => {
      sent.push(m);
      if (m.type === "links_wanted") return { ok: true, jobs: [[jobs[0], jobs[2]], [jobs[1]], []][polled++] ?? [], waiting: polled < 3 ? 1 : 0 };
      return { ok: true };
    },
    resolve: async (job) => {
      resolved++;
      if (job.id === 1) throw Object.assign(new Error("busy"), { rateLimited: true, retryAfter: 42 });
      return { url: "https://cdn.test/f.mp4" };
    },
    deliver: async () => ({ ok: true }),
    sleep: () => new Promise((r) => setTimeout(r, 10)),
  });
  await loop.run();
  const failed = sent.filter((m) => m.type === "link_failed");
  assert.equal(failed.length, 2); // job 1 hit the limit; job 2 (same site) was not even tried
  assert.ok(failed.every((m) => m.reason === "rate_limited" && m.retry_after > 0));
  assert.equal(failed.find((m) => m.id === 1).retry_after, 42);
  assert.equal(resolved, 2); // jobs 1 and 3; job 2 skipped, other site unaffected
});

test("links are paced per site: a limit on one site widens only its gap", async () => {
  const { createPacers } = globalThis.GrabbitKVS;
  const pacers = createPacers({ rand: () => 0.5 });
  const delivered = [];
  const sleeps = [];
  const answers = [{ ok: true, jobs: [{ id: 1, page_url: "https://a.test/v/1" }, { id: 2, page_url: "https://b.test/v/2" }], waiting: false }];
  const loop = createLinkLoop({
    pacers,
    ask: async (m) => (m.type === "links_wanted" ? answers.shift() ?? { ok: true, jobs: [], waiting: false } : { ok: true }),
    resolve: async (job) => {
      if (job.id === 1) throw Object.assign(new Error("429"), { rateLimited: true, retryAfter: 20 });
      return { url: "https://cdn.test/x.mp4" };
    },
    deliver: async (id) => (delivered.push(id), { ok: true }),
    sleep: async (ms) => void sleeps.push(ms),
  });
  await loop.run();
  assert.deepEqual(delivered, [2]);
  assert.ok(pacers.gap("https://a.test/") >= 2000);
  assert.equal(pacers.gap("https://b.test/"), 0);
});

test("a closed app with jobs queued is remembered as waiting; an old or idle app is not", async () => {
  const run = async (replies) => {
    let ended;
    const loop = createLinkLoop({
      ask: async () => (replies.length > 1 ? replies.shift() : replies[0]),
      resolve: async () => null,
      deliver: async () => ({ ok: true }),
      sleep: async () => {},
      onIdle: async (how) => (ended = how),
    });
    await loop.run();
    return ended.waiting;
  };
  const gone = { ok: false, error: "Grabbit is not running." };
  assert.equal(await run([gone]), true);
  assert.equal(await run([{ ok: true, waiting: 4, jobs: [] }, gone]), true);
  assert.equal(await run([{ ok: true, waiting: 0, jobs: [] }]), false);
  assert.equal(await run([{ ok: false, error: "Unknown request." }]), false);
});
