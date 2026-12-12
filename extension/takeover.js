import { sendToApp } from "./bridge.js";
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

/**
 * Move a large browser download to the app, if the user asked for that.
 * The browser keeps downloading until the app has accepted it, so a failure loses nothing.
 * `posted` holds addresses that answered a POST: the app could not repeat those.
 */
export async function takeOver(download, posted) {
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
  const storeId = download.cookieStoreId; // Firefox containers
  const filename = download.filename?.split(/[\\/]/).pop();
  const reply = await sendToApp({
    url,
    kind: "file",
    filename,
    pageUrl: download.referrer,
    userAgent: navigator.userAgent,
    cookies: await chrome.cookies.getAll(storeId ? { url, storeId } : { url }),
  });
  const takeOverError = reply.ok
    ? ""
    : `${filename || url} stayed in the browser: ${reply.error}`;
  await chrome.storage.local.set({ takeOverError });
  // not removed from the browser's list: it can be retried there if the app's download fails
  if (reply.ok) await chrome.downloads.cancel(download.id);
}
