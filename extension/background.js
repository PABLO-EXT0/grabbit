import { jobStatus, sendToApp } from "./bridge.js";
import {
  addItem,
  classify,
  fileName,
  groupSegment,
  listed,
  pickItem,
  references,
} from "./detect.js";
import { kvsItem, sameSite } from "./kvsitem.js";
import { createLock } from "./lock.js";
import { takeOver } from "./takeover.js";
import { backgroundCheck, dropStaleUpdate, reloadIfOutdated } from "./update.js";

// Set `debug` in storage.local (from the background console) to log what is detected.
let debug = false;
chrome.storage.local.get("debug").then((v) => (debug = !!v.debug));
chrome.storage.onChanged.addListener((c) => "debug" in c && (debug = !!c.debug.newValue));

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

const YOUTUBE = ["*://*.youtube.com/*", "*://*.youtube-nocookie.com/*"];

/** The tab a request belongs to. Worker requests have tabId -1: use the document that made them. */
async function tabOf(details) {
  if (details.tabId >= 0 || !/googlevideo\.com$/.test(new URL(details.url).hostname)) {
    return details.tabId;
  }
  const tabs = await chrome.tabs.query({ url: YOUTUBE }).catch(() => []);
  const from = details.documentUrl ?? details.originUrl;
  return (tabs.find((t) => t.url === from) ?? tabs.find((t) => t.active) ?? tabs[0])?.id ?? -1;
}

async function onResponse(details) {
  const { type } = details;
  if (details.method === "POST") {
    posted.add(details.url);
    if (posted.size > 100) posted.delete(posted.values().next().value);
  } else posted.delete(details.url);
  const tabId = await tabOf(details);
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
  if (debug) console.log("[grabbit]", details.method, details.url.slice(0, 200), "→", found);
  if (!found) return;
  if (found.sabr || found.page) return addPage(tabId, details);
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

/** SABR streams and Facebook chunks cannot be saved from the network: offer the page, for yt-dlp. */
function addPage(tabId, details) {
  update(tabId, async (items) => {
    const tab = await chrome.tabs.get(tabId);
    // in an embed the document is the player, not the tab; elsewhere documentUrl is stale after SPA navigation
    const from = details.documentUrl ?? "";
    const url = /^https:\/\/([^/]+\.)?youtube(-nocookie)?\.com\/embed\//.test(from) ? from : tab.url;
    const next = { kind: "page", url, tabTitle: tab.title ?? "", pageUrl: url };
    return items.some((i) => i.url === url) ? items : [...items, next];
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

// YouTube changes video without loading a page: drop the old video's items when the watch id changes.
const watching = new Map();
chrome.webNavigation.onHistoryStateUpdated.addListener(({ tabId, frameId, url }) => {
  if (frameId !== 0) return;
  const { pathname, searchParams } = new URL(url);
  const video = `${pathname.startsWith("/shorts/") ? pathname : ""}${searchParams.get("v") ?? ""}`;
  if (watching.get(tabId) === video) return;
  watching.set(tabId, video);
  update(tabId, (items) => (items.length ? [] : items));
}, { url: [{ hostSuffix: "youtube.com" }] });

chrome.downloads.onCreated.addListener((download) => {
  takeOver(download, posted).catch((error) => console.warn("[grabbit]", error));
});

// did an app update replace the folder this was loaded from? Asked at start and while browsing.
const checkVersion = () => reloadIfOutdated().catch((error) => console.warn("[grabbit]", error));
checkVersion();

// about once a day, look for a newer release and flag it on the toolbar icon
dropStaleUpdate().catch((error) => console.warn("[grabbit]", error)); // installed since the last check
// not on every service-worker wake: that would restart the delay
chrome.alarms.get("update-check").then((alarm) => {
  if (!alarm) chrome.alarms.create("update-check", { delayInMinutes: 1, periodInMinutes: 24 * 60 });
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "update-check") backgroundCheck().catch((error) => console.warn("[grabbit]", error));
});

chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status === "complete") checkVersion();
  // browser pages make no web requests, so clear on their URL change
  if (change.url && !/^https?:/i.test(change.url)) {
    update(tabId, (items) => (items.length ? [] : items));
  }
  // late requests of the page just left can re-add its page item: a committed URL change drops it
  if (change.url) {
    update(tabId, (items) => {
      const keep = items.filter((i) => i.kind !== "page" || i.url === change.url || i.url.includes("/embed/"));
      return keep.length === items.length ? items : keep;
    });
  }
  // the browser resets a tab's badge when a navigation commits
  if (change.status) update(tabId, async (items) => (await showCount(tabId, listed(items).length), items));
});

chrome.tabs.onRemoved.addListener((tabId) => {
  watching.delete(tabId);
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

/** A KVS video, sent like a normal add. */
async function sendKvs(tabId, video) {
  const item = await kvsItem(video, (u) => cookiesFor(u, tabId), navigator.userAgent);
  return item ? sendToApp(item) : { ok: false, error: "Not a web address." };
}

/**
 * Where the browser itself is sent when it asks for `url` (a KVS /get_video/ link): the tab's page
 * is asked to make the request (a fetch, then a hidden <video> if that shows nothing) and the
 * redirect is read from webRequest. "" if none was seen.
 */
const previewUrl = (u) => /(^|[-_.\/])(previews?|trailers?|thumbs?|thumbnails?|sprites?)([-_.\/]|$)/i.test(safePath(u));
function safePath(u) {
  try {
    return decodeURIComponent(new URL(u).pathname);
  } catch {
    return String(u);
  }
}

async function redirectOf(tabId, url, pageUrl) {
  let found = "";
  if (previewUrl(url)) return "";
  let wake = () => {};
  let tracked = url;
  const good = (target) => {
    try {
      return new URL(target).protocol === "https:" && sameSite(target, pageUrl) && new URL(target).host !== new URL(pageUrl).host;
    } catch {
      return false;
    }
  };
  const take = (target) => {
    if (found || !good(target) || previewUrl(target)) return false; // never a preview clip
    found = target;
    wake();
    return true;
  };
  const onRedirect = (d) => {
    if (d.tabId === tabId && d.url === tracked && !take(d.redirectUrl) && !previewUrl(d.redirectUrl)) tracked = d.redirectUrl;
  };
  // a hidden <video> loads the storage link itself: it is a media request to another host of the site
  const onRequest = (d) => {
    // only the requested video's own chain counts: the page's hover/autoplay previews are ignored
    if (d.tabId === tabId && d.type === "media" && !previewUrl(d.url)) take(d.url);
  };
  const filter = { urls: ["https://*/*"], tabId };
  chrome.webRequest.onBeforeRedirect.addListener(onRedirect, filter);
  chrome.webRequest.onBeforeRequest.addListener(onRequest, filter);
  const trigger = async (mode, ms) => {
    const done = new Promise((resolve) => {
      wake = resolve;
      setTimeout(resolve, ms);
    });
    await chrome.tabs.sendMessage(tabId, { type: "kvsTrigger", mode, url }).catch(() => {});
    await done;
  };
  try {
    await trigger("fetch", 8000);
    if (!found) await trigger("video", 8000);
  } finally {
    chrome.webRequest.onBeforeRedirect.removeListener(onRedirect);
    chrome.webRequest.onBeforeRequest.removeListener(onRequest);
    chrome.tabs.sendMessage(tabId, { type: "kvsTrigger", mode: "clean", url }).catch(() => {});
  }
  return found;
}

const lock = createLock();
const acquireLock = lock.acquire;
const releaseLock = lock.release;

async function handle(message, sender) {
  // only our own pages (the popup) may name a tab; content scripts act on their own
  const ours = sender.url?.startsWith(chrome.runtime.getURL(""));
  const tabId = ours ? message.tabId : sender.tab.id;
  if (message.type === "playlist" && ours) {
    return sendToApp({ kind: "playlist", url: (await chrome.tabs.get(tabId)).url });
  }
  if (message.type === "kvsBatch" && !ours && sender.tab && Array.isArray(message.items)) {
    // from the tab's own content script: one video after the other
    let sent = 0;
    let failed = 0;
    let error = "";
    for (const entry of message.items.slice(0, 200)) {
      const sameSite = (() => {
        try {
          return new URL(entry?.pageUrl).origin === new URL(sender.tab.url).origin;
        } catch {
          return false;
        }
      })();
      const reply = sameSite ? await sendKvs(tabId, entry) : { ok: false, error: "Not from this site." };
      if (reply.ok) sent++;
      else (failed++, (error ||= reply.error ?? ""));
    }
    return { ok: sent > 0, sent, failed, error };
  }
  if (message.type === "kvsAdd" && !ours && sender.tab) {
    // one video of a list, its link just resolved by the tab; the reply carries the job id
    let same = false;
    try {
      same = new URL(message.item?.pageUrl).origin === new URL(sender.tab.url).origin;
    } catch {}
    return same ? sendKvs(tabId, message.item) : { ok: false, error: "Not from this site." };
  }
  if (message.type === "kvsResolveRedirect" && !ours && sender.tab) {
    let same = false;
    try {
      same = new URL(message.url).origin === new URL(sender.tab.url).origin;
    } catch {}
    return { ok: true, url: same ? await redirectOf(tabId, message.url, sender.tab.url) : "" };
  }
  if (message.type === "kvsLock" && !ours && sender.tab) return { ok: true, token: await acquireLock() };
  if (message.type === "kvsUnlock" && !ours && sender.tab) return (releaseLock(message.token), { ok: true });
  if (message.type === "kvsStatus" && !ours && sender.tab) return jobStatus(message.id);
  if (message.type === "kvsVideo" && !ours && sender.tab) return sendKvs(tabId, message.item ?? {});
  const items = await getItems(tabId);
  if (message.type === "count") return { count: listed(items).length };
  if (message.type === "download") {
    return download(tabId, items.find((i) => i.url === message.url));
  }
  if (message.type === "downloadVideo") {
    if (message.kvs && !ours) return sendKvs(tabId, { ...message.kvs, pageUrl: sender.tab.url });
    const item = pickItem(items, message.src, sender.tab?.url);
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
