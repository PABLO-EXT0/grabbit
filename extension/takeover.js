import { askApp, jobStatus, sendToApp } from "./bridge.js";
import { DEFAULT_TAKEOVER_MB, mbToBytes } from "./prefs.js";

/** The default threshold; the user can change it in the popup (storage key takeOverMb). */
export const MIN_BYTES = mbToBytes(DEFAULT_TAKEOVER_MB);

/** Firefox announces a download before it knows the size, so ask again for a few seconds. */
async function withSize(download) {
  for (let tries = 0; tries < 50; tries++) {
    if (download?.state !== "in_progress" || download.totalBytes > 0) break;
    await new Promise((resolve) => setTimeout(resolve, 100));
    [download] = await chrome.downloads.search({ id: download.id });
  }
  return download;
}

/** How long the browser's download stays paused while the app has not received a byte. */
export const WAIT_MS = 30_000;
const PENDING = "takeovers"; // storage.local: download id -> {url, job}, while one is paused

let writing = Promise.resolve();
function pending(change) {
  writing = writing.catch(() => {}).then(async () => {
    const all = (await chrome.storage.local.get(PENDING))[PENDING] ?? {};
    change(all);
    await chrome.storage.local.set({ [PENDING]: all });
  });
  return writing;
}

const sleeping = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Whether the app is really receiving job `id`. An app too old to say is trusted, as before. */
async function received(id, { sleep, now }) {
  const end = now() + WAIT_MS;
  for (;;) {
    const reply = await jobStatus(id);
    if (reply.error === "Unknown request.") return true;
    if (reply.ok && (reply.downloaded > 0 || reply.status === "done")) return true;
    if (["failed", "cancelled", "gone"].includes(reply.status) || now() >= end) break;
    await sleep(1000);
  }
  // the browser will fetch it: the app must not fetch a second copy later
  const last = await askApp({ type: "abandon", id });
  return !!last.ok && last.downloaded > 0;
}

/** Ends a takeover: cancel the browser's copy, or let it go on. */
async function settle(id, name, job, error, clock) {
  if (!error && job != null && !(await received(job, clock))) error = "the app did not start receiving it";
  let takeOverError = error ? `${name} stayed in the browser: ${error}` : "";
  // not removed from the browser's list: it can be retried there if the app's download fails
  if (!error) await chrome.downloads.cancel(id);
  else {
    await chrome.downloads.resume(id).catch((failed) => {
      takeOverError = `${name} could not be resumed in the browser: ${failed.message}`;
    });
  }
  await chrome.storage.local.set({ takeOverError });
  await pending((all) => delete all[id]);
}

/** Finish takeovers that were still open when the service worker or the browser stopped. */
export async function recoverTakeovers(clock = { sleep: sleeping, now: Date.now }) {
  const all = (await chrome.storage.local.get(PENDING))[PENDING] ?? {};
  await Promise.all(
    Object.entries(all).map(async ([id, { url, job }]) => {
      const [download] = await chrome.downloads.search({ id: Number(id) });
      // Firefox numbers downloads anew after a restart: the address must match too
      if (!download?.paused || (download.finalUrl || download.url) !== url) {
        return pending((open) => delete open[id]);
      }
      await settle(download.id, url, job, job == null ? "Grabbit was not asked in time" : "", clock);
    }),
  );
}

/**
 * Move a large browser download to the app, if the user asked for that.
 * The browser's copy is paused, and cancelled only once the app reports bytes; otherwise it goes on,
 * so a one-time or password-protected link loses nothing.
 * `posted` holds addresses that answered a POST: the app could not repeat those.
 */
export async function takeOver(download, posted, clock = { sleep: sleeping, now: Date.now }) {
  const url = download.finalUrl || download.url;
  if (
    download.state !== "in_progress" ||
    download.incognito || // the app would keep a record of it
    download.byExtensionId ||
    !/^https?:/i.test(url) ||
    posted.has(url)
  ) {
    return;
  }
  if (!(await chrome.storage.local.get("takeOver")).takeOver) return;
  const minBytes = mbToBytes((await chrome.storage.local.get("takeOverMb")).takeOverMb);
  const current = await withSize(download);
  if (current?.state !== "in_progress" || !(current.totalBytes >= minBytes)) return;
  try {
    await chrome.downloads.pause(download.id);
  } catch {
    return; // finished or gone meanwhile: nothing to move
  }
  const filename = download.filename?.split(/[\\/]/).pop();
  let reply;
  try {
    await pending((all) => (all[download.id] = { url, job: null }));
    const storeId = download.cookieStoreId; // Firefox containers
    reply = await sendToApp({
      url,
      kind: "file",
      takeover: true, // the app says where it saved the file
      filename,
      pageUrl: download.referrer,
      userAgent: navigator.userAgent,
      cookies: await chrome.cookies.getAll(storeId ? { url, storeId } : { url }),
    });
  } catch (error) {
    reply = { ok: false, error: error.message };
  }
  const job = reply.ok ? (reply.id ?? null) : null;
  if (job != null) await pending((all) => (all[download.id] = { url, job }));
  await settle(download.id, filename || url, job, reply.ok ? "" : reply.error, clock);
}
