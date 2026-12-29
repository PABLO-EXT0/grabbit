/**
 * The loop that answers the app's "links wanted": while page-link jobs wait in the app, poll it,
 * find each wanted video's file link in the browser and send it back. Everything with side
 * effects is passed in, so tests can fake it.
 *   ask(message) -> {ok, jobs?, waiting?, error?}   (the native host's reply)
 *   resolve(job) -> {url, ...item} | null           (throws to fail the job)
 *   deliver(id, item) -> {ok, error?}               (sends the link to the app)
 *   sleep(ms), onIdle({waiting}) -> called when the loop ends; `waiting`: the app went away with jobs
 *     it last reported (or was assumed) to have queued, so it is worth asking again later.
 *   parallel: how many videos' links are looked for at once; staggerMs: between two starts.
 */
export function createLinkLoop({ ask, resolve, deliver, sleep, onIdle, pollMs = 3000, maxErrors = 5, jobMs = 100000, now = () => Date.now(), parallel = 3, staggerMs = 1000 }) {
  const inflight = new Set();
  const cool = new Map(); // site -> { until (ms), delay (s) }: sites that said slow down
  let running = false;
  const line = []; // jobs waiting for one of the `parallel` places
  let busy = 0;
  let nextStart = 0;

  const siteOf = (job) => {
    try {
      return new URL(job.page_url).hostname;
    } catch {
      return "";
    }
  };

  /** Leave a site alone: Retry-After if it gave one, else 30 s doubling up to 10 min. */
  function limited(site, retryAfter) {
    const prev = cool.get(site)?.delay ?? 30;
    const wait = retryAfter > 0 ? Math.min(retryAfter, 3600) : prev;
    cool.set(site, { until: Math.max(cool.get(site)?.until ?? 0, now() + wait * 1000), delay: Math.min(Math.max(prev, wait) * 2, 600) });
    return wait;
  }

  function work(job) {
    line.push(job);
    pump();
  }

  function pump() {
    while (busy < parallel && line.length) {
      busy++;
      handle(line.shift())
        .catch((error) => console.warn("[grabbit]", error))
        .finally(() => (busy--, pump()));
    }
  }

  async function handle(job) {
    const site = siteOf(job);
    try {
      const left = (cool.get(site)?.until ?? 0) - now();
      if (left > 0) throw Object.assign(new Error("The site is rate-limiting."), { rateLimited: true, retryAfter: Math.ceil(left / 1000) });
      // pages do not all open in the same instant
      const at = Math.max(now(), nextStart);
      nextStart = at + staggerMs;
      if (at > now()) await sleep(at - now());
      // a tab closed in the middle of a request may never answer: do not wait for it forever
      let timer;
      const late = new Promise((_, no) => (timer = setTimeout(() => no(new Error("The browser took too long.")), jobMs)));
      const item = await Promise.race([resolve(job), late]).finally(() => clearTimeout(timer));
      if (!item?.url) throw new Error("No video link found on the page.");
      const reply = await deliver(job.id, item);
      if (!reply?.ok) throw new Error(reply?.error || "The app did not take the link.");
      const c = cool.get(site);
      if (c) cool.set(site, { until: c.until, delay: 30 }); // a success starts the backoff over
    } catch (error) {
      if (error?.rateLimited) {
        // the site is busy, not the video gone: pause this site and tell the app to wait, not fail
        const wait = (cool.get(site)?.until ?? 0) - now() > 0 ? error.retryAfter : limited(site, error.retryAfter);
        await ask({ type: "link_failed", id: job.id, reason: "rate_limited", retry_after: Math.ceil(wait ?? 30), error: "The site is rate-limiting." });
        return;
      }
      await ask({ type: "link_failed", id: job.id, error: String(error?.message ?? error).slice(0, 200) });
    } finally {
      inflight.delete(job.id);
    }
  }

  async function run() {
    if (running) return;
    running = true;
    let errors = 0;
    let waiting = true; // the loop is only started for queued jobs
    try {
      for (;;) {
        const reply = await ask({ type: "links_wanted" });
        if (!reply?.ok) {
          // an old app, or one that is gone for good, ends it; a hiccup is retried
          if (reply?.error === "Unknown request.") waiting = false;
          if (reply?.error === "Unknown request." || ++errors >= maxErrors) break;
        } else {
          errors = 0;
          for (const job of reply.jobs ?? []) {
            if (inflight.has(job.id)) continue;
            inflight.add(job.id);
            work(job);
          }
          waiting = reply.waiting > 0;
          if (!waiting && !inflight.size) break;
        }
        await sleep(pollMs);
      }
    } finally {
      running = false;
      await onIdle?.({ waiting });
    }
  }

  return { run, inflight, get running() { return running; } };
}
