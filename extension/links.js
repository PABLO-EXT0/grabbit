/**
 * The loop that answers the app's "links wanted": while page-link jobs wait in the app, poll it,
 * find each wanted video's file link in the browser and send it back. Everything with side
 * effects is passed in, so tests can fake it.
 *   ask(message) -> {ok, jobs?, waiting?, error?}   (the native host's reply)
 *   resolve(job) -> {url, ...item} | null           (throws to fail the job)
 *   deliver(id, item) -> {ok, error?}               (sends the link to the app)
 *   sleep(ms), onIdle() -> called when the loop ends.
 */
export function createLinkLoop({ ask, resolve, deliver, sleep, onIdle, pollMs = 3000, maxErrors = 5, jobMs = 45000 }) {
  const inflight = new Set();
  let running = false;

  async function work(job) {
    try {
      // a tab closed in the middle of a request may never answer: do not wait for it forever
      let timer;
      const late = new Promise((_, no) => (timer = setTimeout(() => no(new Error("The browser took too long.")), jobMs)));
      const item = await Promise.race([resolve(job), late]).finally(() => clearTimeout(timer));
      if (!item?.url) throw new Error("No video link found on the page.");
      const reply = await deliver(job.id, item);
      if (!reply?.ok) throw new Error(reply?.error || "The app did not take the link.");
    } catch (error) {
      await ask({ type: "link_failed", id: job.id, error: String(error?.message ?? error).slice(0, 200) });
    } finally {
      inflight.delete(job.id);
    }
  }

  async function run() {
    if (running) return;
    running = true;
    let errors = 0;
    try {
      for (;;) {
        const reply = await ask({ type: "links_wanted" });
        if (!reply?.ok) {
          // an old app, or one that is gone for good, ends it; a hiccup is retried
          if (reply?.error === "Unknown request." || ++errors >= maxErrors) break;
        } else {
          errors = 0;
          for (const job of reply.jobs ?? []) {
            if (inflight.has(job.id)) continue;
            inflight.add(job.id);
            work(job);
          }
          if (!reply.waiting && !inflight.size) break;
        }
        await sleep(pollMs);
      }
    } finally {
      running = false;
      await onIdle?.();
    }
  }

  return { run, inflight, get running() { return running; } };
}
