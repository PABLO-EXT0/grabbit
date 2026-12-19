import test from "node:test";
import assert from "node:assert/strict";
import { createLock } from "../lock.js";

test("holders run one at a time, in order, across callers", async () => {
  const lock = createLock();
  const log = [];
  let inside = 0;
  const job = async (name) => {
    const t = await lock.acquire();
    assert.equal(++inside, 1);
    log.push(`in ${name}`);
    await new Promise((r) => setTimeout(r, 5));
    inside--;
    lock.release(t);
  };
  await Promise.all(["a", "b", "c"].map(job));
  assert.deepEqual(log, ["in a", "in b", "in c"]);
});

test("a holder that never releases is let go after the ttl", async () => {
  const lock = createLock(20);
  await lock.acquire();
  const t0 = Date.now();
  await lock.acquire();
  assert.ok(Date.now() - t0 >= 15);
});
