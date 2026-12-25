import { askApp } from "./bridge.js";

const MAX_BYTES = 700 * 1024; // a native message holds 1 MB, and base64 grows by a third

/** A .torrent file the browser started to download, whatever its size. */
export function isTorrent(download) {
  const url = download.finalUrl || download.url;
  const path = /^https?:/i.test(url) ? new URL(url).pathname : "";
  return download.mime === "application/x-bittorrent" || /\.torrent$/i.test(path) ||
    /\.torrent$/i.test(download.filename ?? "");
}

/**
 * Hand a .torrent to the app. The browser's own download goes on whenever this fails; the
 * saved file then opens Grabbit too.
 */
export async function takeTorrent(download, posted) {
  const url = download.finalUrl || download.url;
  if (
    download.state !== "in_progress" ||
    download.incognito ||
    download.byExtensionId ||
    !/^https?:/i.test(url) ||
    posted.has(url)
  ) {
    return;
  }
  try {
    await chrome.downloads.pause(download.id);
  } catch {
    return; // finished or gone meanwhile
  }
  let taken = false;
  try {
    const response = await fetch(url, { credentials: "include" });
    const bytes = new Uint8Array(await response.arrayBuffer());
    // every .torrent is a bencoded dictionary, so starts with "d"
    if (response.ok && bytes[0] === 0x64 && bytes.length <= MAX_BYTES) {
      let text = "";
      for (const byte of bytes) text += String.fromCharCode(byte);
      taken = !!(await askApp({ type: "torrent", data: btoa(text) })).ok;
    }
  } finally {
    if (taken) {
      await chrome.downloads.cancel(download.id);
      await chrome.downloads.erase({ id: download.id });
    } else {
      await chrome.downloads.resume(download.id);
    }
  }
}
