/**
 * The link of one waiting video, read the way the toolbar button gets it: from its page really
 * opened in the browser. The page opens in a background tab, its own scripts fill in the player,
 * the link is taken from the live page (or from what the player loads) and the tab is closed.
 * A bot check is never solved here: a page that stays on one is reported as the site refusing.
 */

const REFUSED = new Set([429, 503]);
const STORE = "captureTabs";

const fail = (message, extra = {}) => Object.assign(new Error(message), extra);

/**
 *   tabs, webRequest, storage: the browser's APIs (faked in tests)
 *   isStorageUrl(url), isPreview(url): the link tests
 *   now(), sleep(ms)
 */
export function createCapture({ tabs, webRequest, storage, isStorageUrl, isPreview, sleep, now = () => Date.now(), timeoutMs = 45000, stepMs = 1000, graceMs = 5000 }) {
  // the list of our tabs is read-modify-write and several captures run at once
  let writing = Promise.resolve();
  const remember = (change) => {
    writing = writing.then(async () => {
      const ids = (await storage.get(STORE))[STORE] ?? [];
      await storage.set({ [STORE]: change(ids) });
    }).catch(() => {});
    return writing;
  };
  const open = new Set();

  /** Close tabs a stopped extension left behind. */
  async function sweep() {
    const ids = ((await storage.get(STORE))[STORE] ?? []).filter((id) => !open.has(id));
    for (const id of ids) await tabs.remove(id).catch(() => {});
    await remember((all) => all.filter((id) => !ids.includes(id)));
  }

  async function capture(job) {
    const { id: tabId } = await tabs.create({ url: "about:blank", active: false });
    open.add(tabId);
    let status = 0; // of the page's latest answer
    let media = ""; // a storage link the player itself asked for
    let retryAfter = null;
    const onHeaders = (d) => {
      if (d.tabId !== tabId || d.type !== "main_frame") return;
      status = d.statusCode;
      const after = d.responseHeaders?.find((h) => h.name.toLowerCase() === "retry-after");
      retryAfter = Number(after?.value) > 0 ? Number(after.value) : null;
    };
    const onRequest = (d) => {
      if (d.tabId === tabId && d.type === "media" && isStorageUrl(d.url) && !isPreview(d.url)) media ||= d.url;
    };
    const filter = { urls: ["http://*/*", "https://*/*"], tabId };
    webRequest.onHeadersReceived.addListener(onHeaders, filter, ["responseHeaders"]);
    webRequest.onBeforeRequest.addListener(onRequest, filter);
    try {
      await remember((ids) => [...ids, tabId]);
      await tabs.update(tabId, { muted: true }).catch(() => {});
      await tabs.update(tabId, { url: job.page_url });
      const began = now();
      let mediaSince = 0;
      let last = null;
      while (now() - began < timeoutMs) {
        await sleep(stepMs);
        if (REFUSED.has(status)) throw fail(`The site answered ${status}.`, { rateLimited: true, retryAfter });
        if (status === 404 || status === 410) throw fail(`The site answered ${status}.`);
        if (!(await tabs.get(tabId).catch(() => null))) throw fail("The page was closed before its link was read.");
        // no answer while the page is still loading; `nudge` starts the player if it is slow to fill
        const reply = await tabs
          .sendMessage(tabId, { type: "kvsReadLive", url: job.page_url, title: job.title, nudge: now() - began > graceMs }, { frameId: 0 })
          .catch(() => null);
        if (reply?.url) return { ...reply, url: reply.direct && media ? media : reply.url, tabId };
        if (reply?.error) throw fail(reply.error);
        last = reply ?? last;
        if (media) {
          mediaSince ||= now();
          // the page's own data may still name a better quality than the one playing
          if (now() - mediaSince >= graceMs) return { url: media, title: job.title || "", tabId };
        }
      }
      if (last?.challenge) throw fail("The site is checking the browser. Open one of its pages and pass the check.", { rateLimited: true, retryAfter });
      throw fail(last?.onlyPreview ? "Only a preview clip found (no full video on this page)." : "The opened page showed no video link.");
    } finally {
      webRequest.onHeadersReceived.removeListener(onHeaders);
      webRequest.onBeforeRequest.removeListener(onRequest);
      open.delete(tabId);
      await tabs.remove(tabId).catch(() => {});
      await remember((ids) => ids.filter((id) => id !== tabId));
    }
  }

  return { capture, sweep };
}
