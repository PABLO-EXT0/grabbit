import { sendToApp } from "./bridge.js";
import {
  addItem,
  classify,
  fileName,
  groupSegment,
  listed,
  pickItem,
  references,
} from "./detect.js";
import { takeOver } from "./takeover.js";

const key = (tabId) => `tab:${tabId}`;

async function getItems(tabId) {
  return (await chrome.storage.session.get(key(tabId)))[key(tabId)] ?? [];
}

// Storage updates are read-modify-write, so they run one at a time, in event order.
let queue = Promise.resolve();
function update(tabId, change) {
  queue = queue
    .then(async () => {
      const items = await getItems(tabId);
      const next = await change(items);
      if (next === items) return;
      await chrome.storage.session.set({ [key(tabId)]: next });
      await showCount(tabId, listed(next).length);
    })
    .catch((error) => console.warn("[grabbit]", error));
}

// The tab may be gone by now, and not every tab has a content script.
async function showCount(tabId, count) {
  await chrome.action.setBadgeText({ tabId, text: count ? `${count}` : "" }).catch(() => {});
  chrome.tabs.sendMessage(tabId, { type: "count", count }).catch(() => {});
}

/** Learns which files a manifest names, so they are not listed beside it. */
async function readManifest(tabId, { url, kind }) {
  // no cookies: this request is ours, not the tab's (private windows, containers)
  const options = { credentials: "omit", signal: AbortSignal.timeout(10_000) };
  const response = await fetch(url, options);
  if (!response.ok) return;
  const refs = references(await response.text(), url, kind);
  if (!refs.length) return;
  update(tabId, (items) =>
    items.some((i) => i.url === url)
      ? items.map((i) => (i.url === url ? { ...i, refs } : i))
      : items,
  );
}

// recent addresses that answered a POST, which a taken-over download must not re-request
const posted = new Set();

async function onResponse(details) {
  const { tabId, type } = details;
  if (details.method === "POST") {
    posted.add(details.url);
    if (posted.size > 100) posted.delete(posted.values().next().value);
  } else posted.delete(details.url);
  if (tabId < 0) return;
  const { statusCode } = details;
  // A new document replaces the list. Redirects, 204 and downloads leave the old page in place.
  const navigation =
    type === "main_frame" &&
    statusCode !== 204 &&
    (statusCode < 300 || statusCode >= 400) &&
    !details.responseHeaders?.some(
      (h) => h.name.toLowerCase() === "content-disposition" && /^\s*attachment/i.test(h.value),
    );
  if (navigation) update(tabId, (items) => (items.length ? [] : items));

  const found = classify(details);
  if (!found) return;
  if (found.segment) return update(tabId, (items) => groupSegment(items, found.url));
  update(tabId, async (items) => {
    const tab = await chrome.tabs.get(tabId);
    // when the media is itself the page, the tab still describes the page before it
    const direct = type === "main_frame";
    const manifest = found.kind === "hls" || found.kind === "dash";
    // once per item; if it cannot be read, its files are simply listed too
    if (manifest && details.method === "GET" && !items.some((i) => i.url === found.url)) {
      readManifest(tabId, found).catch((error) => console.warn("[grabbit]", error));
    }
    return addItem(items, {
      ...found,
      tabTitle: direct ? fileName(found.url) : (tab.title ?? ""),
      pageUrl: direct ? found.url : (tab.url ?? ""),
      userAgent: navigator.userAgent,
    });
  });
}

// "extraHeaders" is Chrome only; Firefox rejects unknown options.
const extra = Object.values(chrome.webRequest.OnHeadersReceivedOptions ?? {});
chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    onResponse(details);
  },
  { urls: ["http://*/*", "https://*/*"] },
  ["responseHeaders", ...extra.filter((o) => o === "extraHeaders")],
);

chrome.downloads.onCreated.addListener((download) => {
  takeOver(download, posted).catch((error) => console.warn("[grabbit]", error));
});

chrome.tabs.onUpdated.addListener((tabId, change) => {
  // browser pages make no web requests, so clear on their URL change
  if (change.url && !/^https?:/i.test(change.url)) {
    update(tabId, (items) => (items.length ? [] : items));
  }
  // the browser resets a tab's badge when a navigation commits
  if (change.status) update(tabId, async (items) => (await showCount(tabId, listed(items).length), items));
});

chrome.tabs.onRemoved.addListener((tabId) => {
  queue = queue.then(() => chrome.storage.session.remove(key(tabId)));
});

/** Cookies for `url` from the tab's own cookie store (incognito, Firefox container). */
async function cookiesFor(url, tabId) {
  const stores = await chrome.cookies.getAllCookieStores();
  const storeId = stores.find((s) => s.tabIds.includes(tabId))?.id;
  return chrome.cookies.getAll(storeId ? { url, storeId } : { url });
}

async function download(tabId, item) {
  if (!item) return { ok: false, error: "This item is no longer listed." };
  return sendToApp({ ...item, cookies: await cookiesFor(item.url, tabId) });
}

async function handle(message, sender) {
  // only our own pages (the popup) may name a tab; content scripts act on their own
  const ours = sender.url?.startsWith(chrome.runtime.getURL(""));
  const tabId = ours ? message.tabId : sender.tab.id;
  const items = await getItems(tabId);
  if (message.type === "count") return { count: listed(items).length };
  if (message.type === "download") {
    return download(tabId, items.find((i) => i.url === message.url));
  }
  if (message.type === "downloadVideo") {
    const item = pickItem(items, message.src);
    if (item) return download(tabId, item);
    // no stream seen (blob:/MSE player): let the app try the page itself
    const { url, title } = sender.tab;
    return sendToApp({ kind: "page", url, tabTitle: title });
  }
  return { ok: false, error: "Unknown request." };
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  handle(message, sender).then(reply, (error) => reply({ ok: false, error: error.message }));
  return true; // reply comes later
});
