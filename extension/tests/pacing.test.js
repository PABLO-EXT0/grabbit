import assert from "node:assert/strict";
import { test } from "node:test";
import "../kvs.js";

const K = globalThis.GrabbitKVS;
const mid = () => 0.5; // no jitter
const links = (n, host = "s.test") => Array.from({ length: n }, (_, i) => ({ id: `${host}${i}`, url: `https://${host}/v/${i}/`, title: `T${i}` }));

/** A small seeded random source (mulberry32), so the "random" jitter is repeatable. */
function seeded(seed) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

test("jitter stays within +-30% and is repeatable with a seed", () => {
  const draw = (seed) => {
    const p = K.createPacers({ rand: seeded(seed) });
    return Array.from({ length: 300 }, () => p.jittered(1000));
  };
  const a = draw(42);
  assert.ok(a.every((v) => v >= 700 && v <= 1300));
  assert.ok(Math.min(...a) < 800 && Math.max(...a) > 1200, "it spreads");
  assert.deepEqual(a, draw(42));
  assert.equal(K.createPacers({ rand: mid }).jittered(0), 0);
});

test("with no base gap the pacer adds no spacing", () => {
  const p = K.createPacers({ rand: mid });
  assert.equal(p.take("https://s.test/a"), 0);
});

test("a limit doubles the gap, good replies decay it back to the base", () => {
  const p = K.createPacers({ base: 1000, rand: mid });
  const url = "https://s.test/a";
  p.limited(url);
  assert.equal(p.gap(url), 2000);
  p.limited(url);
  assert.equal(p.gap(url), 4000);
  for (let i = 0; i < 4; i++) p.reply(url, 100);
  assert.equal(p.gap(url), 4000);
  p.reply(url, 100);
  assert.equal(p.gap(url), 2500); // half the excess is gone
  for (let i = 0; i < 60; i++) p.reply(url, 100);
  assert.equal(p.gap(url), 1000);
});

test("Retry-After is honoured once, then the pacer goes on at the widened gap", () => {
  const p = K.createPacers({ rand: mid });
  const url = "https://s.test/a";
  p.limited(url, 40);
  assert.equal(p.take(url), 40000);
  assert.equal(p.take(url), p.gap(url)); // then the widened gap
});

test("an already elapsed Retry-After is not counted twice", () => {
  let t = 1000000;
  const p = K.createPacers({ rand: mid, now: () => t });
  const url = "https://s.test/a";
  assert.equal(p.take(url), 0); // request starts
  p.limited(url, 25);

  // The caller already waited Retry-After before asking the pacer for its next slot.
  t += 25000;
  assert.equal(p.take(url), 0);

  // The next request is scheduled 25s ahead; asking immediately still waits for it.
  assert.equal(p.take(url), 25000);
  t += 50000;
  assert.equal(p.take(url), 0);
});

test("Retry-After only waits for its unelapsed remainder", () => {
  let t = 1000000;
  const p = K.createPacers({ rand: mid, now: () => t });
  const url = "https://s.test/a";
  assert.equal(p.take(url), 0);
  p.limited(url, 25);
  t += 9000;
  assert.equal(p.take(url), 16000);
});

test("a reply far slower than the average widens the gap", () => {
  const p = K.createPacers({ rand: mid });
  const url = "https://s.test/a";
  for (let i = 0; i < 4; i++) assert.equal(p.reply(url, 300), false);
  assert.equal(p.reply(url, 900), false);
  assert.equal(p.gap(url), 0);
  assert.equal(p.reply(url, 6000), true);
  assert.ok(p.gap(url) >= 2000);
});

test("hosts are paced independently", () => {
  const p = K.createPacers({ rand: mid });
  p.limited("https://a.test/x", 30);
  assert.ok(p.gap("https://a.test/y") >= 2000);
  assert.equal(p.gap("https://b.test/x"), 0);
  assert.equal(p.take("https://b.test/x"), 0);
});

test("sendAll waits out a 429 on one site and does not slow another", async () => {
  const sleeps = [];
  const mixed = [...links(1, "a.test"), ...links(1, "b.test")];
  let tries = 0;
  const out = await K.sendAll(mixed, {
    resolve: async (l) => {
      if (l.url.includes("a.test") && ++tries === 1) throw Object.assign(new Error("The site answered 429."), { rateLimited: true, retryAfter: 9 });
      return { url: `https://m.test/${l.id}` };
    },
    send: async () => ({ ok: true, id: 1 }),
    sleep: async (ms) => void sleeps.push(ms),
    gapMs: 1000,
    rand: mid,
  });
  assert.equal(out.sent, 2);
  assert.ok(sleeps[0] >= 9000, "the Retry-After was waited out before the retry");
  assert.equal(sleeps.length, 1, "the other site was sent without any wait");
});

test("every video is resolved right before it is sent", async () => {
  const log = [];
  await K.sendAll(links(3), {
    resolve: async (l) => (log.push(`resolve ${l.id}`), { url: `https://m.test/${l.id}` }),
    send: async (item) => (log.push(`send ${item.url.split("/").pop()}`), { ok: true, id: 1 }),
    sleep: async () => {},
    rand: mid,
  });
  assert.deepEqual(log, ["resolve s.test0", "send s.test0", "resolve s.test1", "send s.test1", "resolve s.test2", "send s.test2"]);
});

test("runBatch spaces the next video by the host's gap and widens it after a limit", async () => {
  const sleeps = [];
  let limited = false;
  const out = await K.runBatch(links(2), {
    resolve: async (l) => {
      if (l.id === "s.test0" && !limited) {
        limited = true;
        throw Object.assign(new Error("429"), { rateLimited: true, retryAfter: 5 });
      }
      return { url: `https://m.test/${l.id}` };
    },
    send: async () => ({ ok: true, id: 1 }),
    status: async () => ({ ok: true, status: "done", downloaded: 1 }),
    sleep: async (ms) => void sleeps.push(ms),
    pollMs: 1,
    rand: mid,
  });
  assert.equal(out.sent, 2);
  assert.ok(sleeps.some((ms) => ms >= 5000), "the retry waited for Retry-After");
});

test("take subtracts the time already passed since the host's last request", () => {
  let t = 1000000;
  const p = K.createPacers({ base: 2000, rand: mid, now: () => t });
  const url = "https://s.test/a";
  assert.equal(p.take(url), 2000); // first request: the full gap
  t += 2000 + 700; // it started, and 700 ms more went by
  assert.equal(p.take(url), 1300);
  t += 5000; // longer than the gap since the last one
  assert.equal(p.take(url), 0);
  assert.equal(p.take("https://other.test/a"), 2000); // another host has its own clock
});
