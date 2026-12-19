/** A queue lock: `acquire()` resolves with a token when everyone before has released; a holder that
 * never releases (a tab that vanished) is let go after `ttlMs`. */
export function createLock(ttlMs = 60000) {
  let chain = Promise.resolve();
  const held = new Map();
  let seq = 0;
  function release(token) {
    held.get(token)?.();
    held.delete(token);
  }
  async function acquire() {
    let free;
    const mine = new Promise((resolve) => (free = resolve));
    const before = chain;
    chain = before.then(() => mine);
    await before;
    const token = ++seq;
    const timer = setTimeout(() => release(token), ttlMs);
    held.set(token, () => (clearTimeout(timer), free()));
    return token;
  }
  return { acquire, release };
}
