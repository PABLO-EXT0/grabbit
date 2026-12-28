import {
  askApp,
  jobStatus,
  linkMessage,
  pageJob,
  prioritizeSite,
  queueStatus,
  sendMany,
  sendToApp,
} from "./bridge.js";
import {
  addItem,
  classify,
  fileName,
  groupSegment,
  isPreview,
  itemsOfPage,
  mainCandidates,
  listed,
  pickItem,
  references,
  trimRefs,
} from "./detect.js";
import "./kvs.js"; // GrabbitKVS.createPacers
import { kvsItem, sameSite } from "./kvsitem.js";
import { createLinkLoop } from "./links.js";
import { createLock } from "./lock.js";
import { recoverTakeovers, takeOver } from "./takeover.js";
import { isTorrent, takeTorrent } from "./torrents.js";
import { backgroundCheck, dropStaleUpdate, reloadIfOutdated } from "./update.js";

// Set `debug` in storage.local (from the background console) to log what is detected.
let debug = false;
chrome.storage.local.get("debug").then((v) => (debug = !!v.debug));
chrome.storage.onChanged.addListener((c) => "debug" in c && (debug = !!c.debug.newValue));

const key = (tabId) => `tab:${tabId}`;
// App-scheduled page loads are kept separate from normal browser tabs. Responses are captured by
// the same listener as popup detections, and a restriction is remembered before the resolver runs.
const pendingPageLoads = new Map();
const responseWork = new Map();
const scheduledActivations = new Set();
const temporaryOwners = new Map();
chrome.tabs.onActivated.addListener(({ tabId }) => {
  if (temporaryOwners.has(tabId)) scheduledActivations.add(tabId);
});

async function getItems(tabId) {
  return (await chrome.storage.session.get(key(tabId)))[key(tabId)] ?? [];
}

// Storage updates are read-modify-write, so they run one at a time, in event order.
let queue = Promise.resolve();
function update(tabId, change) {
  queue = queue
    .then(async () => {
      const items = await getItems(tabId);
      let next = await change(items);
      if (next === items) return;
      next = await save(tabId, trimRefs(next));
      await showCount(tabId, listed(next).length);
    })
    .catch((error) => console.warn("[grabbit]", error));
}

/** Stores a tab's list; when storage is full, gives up references first, then old items. */
async function save(tabId, items) {
  const put = (list) => chrome.storage.session.set({ [key(tabId)]: list }).then(() => list);
  try {
    return await put(items);
  } catch (error) {
    console.warn("[grabbit]", error);
  }
  // other tabs' references take room too
  const all = await chrome.storage.session.get(null);
  for (const [name, list] of Object.entries(all)) {
    if (name.startsWith("tab:") && name !== key(tabId)) {
      await chrome.storage.session.set({ [name]: trimRefs(list, 0) });
    }
  }
  const slim = trimRefs(items, 0);
  return put(slim).catch(() => put(slim.slice(-20)));
}

// The tab may be gone by now, and not every tab has a content script.
async function showCount(tabId, count) {
  await chrome.action.setBadgeText({ tabId, text: count ? `${count}` : "" }).catch(() => {});
  chrome.tabs?.sendMessage?.(tabId, { type: "count", count })?.catch?.(() => {});
  if (count > 0) {
    chrome.tabs?.sendMessage?.(tabId, { type: "mediaDetected", count }, { frameId: 0 })?.catch?.(() => {});
  }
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
  // Keep the real response status for an app-scheduled temporary page tab. A blocked page
  // must not be re-fetched by the resolver after the browser has already seen the restriction.
  const pending = details.tabId >= 0 ? pendingPageLoads.get(details.tabId) : null;
  if (
    pending &&
    (type === "main_frame" || type === "media") &&
    [401, 403, 429, 503].includes(details.statusCode)
  ) {
    pending.restriction ??= {
      status: details.statusCode,
      retryAfter: retryAfterHeader(details.responseHeaders),
    };
  }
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
    const detected = {
      ...found,
      tabTitle: direct ? fileName(found.url) : (tab.title ?? ""),
      pageUrl: direct ? sourcePageFor(details, found.url) : (tab.url ?? ""),
      userAgent: navigator.userAgent,
      requestMethod: details.method,
    };
    const next = addItem(items, detected);
    // Keep positive GET evidence if an earlier POST happened to reuse the same address.
    return details.method === "GET" && next.some((item) => item.url === found.url && item.requestMethod !== "GET")
      ? next.map((item) => item.url === found.url ? { ...item, requestMethod: "GET" } : item)
      : next;
  });
}

/** Use only a concrete same-origin HTTP document named by this request, never a guessed tab. */
function sourcePageFor(details, targetUrl) {
  let target;
  try { target = new URL(targetUrl); } catch { return targetUrl; }
  for (const [value, field] of [[details.documentUrl, "document"], [details.originUrl, "origin"]]) {
    try {
      const source = new URL(value);
      if (!/^https?:$/.test(source.protocol) || source.origin !== target.origin) continue;
      source.hash = "";
      if (source.href === target.href) continue;
      // originUrl can be only an initiator origin; require a concrete address in that case.
      if (field === "origin" && source.pathname === "/" && !source.search && !source.hash) continue;
      return source.href;
    } catch {}
  }
  return targetUrl;
}

function retryAfterHeader(headers) {
  const value = headers?.find((h) => h.name.toLowerCase() === "retry-after")?.value;
  if (!value) return null;
  const seconds = Number(value);
  if (Number.isFinite(seconds)) return Math.max(0, seconds);
  const at = Date.parse(value);
  return Number.isNaN(at) ? null : Math.max(0, (at - Date.now()) / 1000);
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
    const work = onResponse(details).catch((error) => console.warn("[grabbit]", error));
    if (details.tabId >= 0 && pendingPageLoads.has(details.tabId)) responseWork.set(details.tabId, work);
  },
  { urls: ["http://*/*", "https://*/*"] },
  ["responseHeaders", ...extra.filter((o) => o === "extraHeaders")],
);

// Keep redirect ownership for app-scheduled tabs. A later user navigation is not ours to close.
chrome.webRequest.onBeforeRequest.addListener(
  (details) => {
    if (details.type !== "main_frame") return;
    const pending = temporaryOwners.get(details.tabId);
    if (!pending || !pending.navigationStarted) return;
    const url = pageKey(details.url);
    if (url !== pageKey(pending.navigationUrl) && !pending.allowedUrls.has(url)) pending.userNavigated = true;
    else pending.navigationUrl = details.url;
  },
  { urls: ["http://*/*", "https://*/*"] },
);
chrome.webRequest.onBeforeRedirect.addListener(
  (details) => {
    if (details.type !== "main_frame") return;
    const pending = temporaryOwners.get(details.tabId);
    if (!pending || pageKey(details.url) !== pageKey(pending.navigationUrl)) return;
    pending.navigationUrl = details.redirectUrl;
    pending.allowedUrls.add(pageKey(details.redirectUrl));
  },
  { urls: ["http://*/*", "https://*/*"] },
);

// Single-page sites change video without loading a page: drop the old video's items.
const watching = new Map(); // YouTube tabs -> the watch id
chrome.webNavigation.onHistoryStateUpdated.addListener(({ tabId, frameId, url }) => {
  if (frameId !== 0) return;
  const { hostname, pathname, searchParams } = new URL(url);
  if (!/(^|\.)youtube\.com$/.test(hostname)) return update(tabId, (items) => itemsOfPage(items, url));
  const video = `${pathname.startsWith("/shorts/") ? pathname : ""}${searchParams.get("v") ?? ""}`;
  if (watching.get(tabId) === video) return;
  watching.set(tabId, video);
  update(tabId, (items) => (items.length ? [] : items));
});

chrome.downloads.onCreated.addListener((download) => {
  const handle = isTorrent(download) ? takeTorrent(download, posted) : takeOver(download, posted);
  handle.catch((error) => console.warn("[grabbit]", error));
});

// a takeover cut short by a stopped service worker or a closed browser must not stay paused
recoverTakeovers().catch((error) => console.warn("[grabbit]", error));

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
  const owner = temporaryOwners.get(tabId);
  if (owner && change.url) {
    const url = pageKey(change.url);
    if (change.url === "about:blank" && owner.navigationStarted && pageKey(owner.navigationUrl)) owner.userNavigated = true;
    else if (url && owner.allowedUrls.has(url)) owner.navigationUrl = change.url;
    else if (change.url !== "about:blank") owner.userNavigated = true;
  }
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
  pendingPageLoads.delete(tabId);
  responseWork.delete(tabId);
  temporaryOwners.delete(tabId);
  scheduledActivations.delete(tabId);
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
async function redirectOf(tabId, url, pageUrl) {
  let found = "";
  if (isPreview(url)) return "";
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
    if (found || !good(target) || isPreview(target)) return false; // never a preview clip
    found = target;
    wake();
    return true;
  };
  const onRedirect = (d) => {
    if (d.tabId === tabId && d.url === tracked && !take(d.redirectUrl) && !isPreview(d.redirectUrl)) tracked = d.redirectUrl;
  };
  // a hidden <video> loads the storage link itself: it is a media request to another host of the site
  const onRequest = (d) => {
    // only the requested video's own chain counts: the page's hover/autoplay previews are ignored
    if (d.tabId === tabId && d.type === "media" && !isPreview(d.url)) take(d.url);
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
const lockOwners = new Map(); // token -> tab that holds it
chrome.tabs.onRemoved.addListener((tabId) => {
  for (const [token, owner] of lockOwners) {
    if (owner === tabId) (lockOwners.delete(token), releaseLock(token));
  }
});

// --- page-link jobs: the app waits for a file link per video; the browser finds it on demand

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const aborted = (signal) => {
  if (!signal?.aborted) return;
  throw signal.reason instanceof Error ? signal.reason : new Error("The browser took too long.");
};
function abortable(promise, signal) {
  if (!signal) return promise;
  aborted(signal);
  promise = Promise.resolve(promise);
  return new Promise((resolve, reject) => {
    const stop = () => reject(signal.reason instanceof Error ? signal.reason : new Error("The browser took too long."));
    signal.addEventListener("abort", stop, { once: true });
    promise.then(
      (value) => (signal.removeEventListener("abort", stop), resolve(value)),
      (error) => (signal.removeEventListener("abort", stop), reject(error)),
    );
  });
}
const originOf = (u) => {
  try {
    return new URL(u).origin;
  } catch {
    return "";
  }
};

const scheduledLocks = new Map(); // origin + saved browser context -> one short-lived capture tab
function scheduledLock(origin, context) {
  const key = `${origin}|${context?.sourceTabId ?? "no-source"}|${context?.windowId ?? ""}|${context?.cookieStoreId ?? ""}|${!!context?.incognito}`;
  let entry = scheduledLocks.get(key);
  if (!entry) scheduledLocks.set(key, (entry = { chain: Promise.resolve(), users: 0 }));
  entry.users++;
  return {
    acquire() {
      let free;
      const mine = new Promise((resolve) => (free = resolve));
      const before = entry.chain;
      entry.chain = before.then(() => mine);
      return before.then(() => {
        let done = false;
        return () => {
          if (done) return;
          done = true;
          free();
          if (--entry.users === 0 && scheduledLocks.get(key) === entry) scheduledLocks.delete(key);
        };
      });
    },
    release(token) { token?.(); },
  };
}
async function backgroundTab(origin, signal) {
  const url = `${origin}/`;
  const tab = await chrome.tabs.create({ url: "about:blank", active: false });
  const owner = {
    allowedUrls: new Set(["about:blank", pageKey(url)]),
    navigationUrl: url,
    navigationStarted: true,
    userNavigated: false,
  };
  temporaryOwners.set(tab.id, owner);
  try {
    const created = await chrome.tabs.get(tab.id).catch(() => null);
    if (!created || created.active || scheduledActivations.has(tab.id)) {
      throw new Error("The temporary browser tab changed before Grabbit could use it.");
    }
    aborted(signal);
    await abortable(chrome.tabs.update(tab.id, { url }), signal);
    if (!(await waitComplete(tab.id, 30000, signal))) throw new Error("The browser took too long to open the video page.");
    return { tabId: tab.id, owner };
  } catch (error) {
    await releaseScheduledTab(tab.id, owner);
    throw error;
  }
}

const pageKey = (url) => {
  try {
    const page = new URL(url);
    if (!/^https?:$/.test(page.protocol)) return "";
    page.hash = "";
    return page.href;
  } catch {
    return "";
  }
};

/** Save a bounded context hint so an app-scheduled tab uses the playlist's browser context. */
async function rememberPageContexts(entries, tab) {
  const now = Date.now();
  const stored = (await chrome.storage.session.get("pageContexts")).pageContexts ?? {};
  const contexts = { ...stored };
  for (const entry of entries) {
    const url = pageKey(entry?.url);
    if (!url) continue;
    delete contexts[url];
    contexts[url] = {
      sourceTabId: tab.id,
      windowId: tab.windowId,
      incognito: !!tab.incognito,
      cookieStoreId: tab.cookieStoreId,
      savedAt: now,
    };
  }
  const keep = Object.entries(contexts).slice(-2000);
  await chrome.storage.session.set({ pageContexts: Object.fromEntries(keep) });
}

async function contextForPage(url) {
  const key = pageKey(url);
  if (!key) return null;
  return ((await chrome.storage.session.get("pageContexts")).pageContexts ?? {})[key] ?? null;
}

/** Create and register an inactive tab before loading this one scheduled video page. */
async function scheduledTab(job, context, signal) {
  aborted(signal);
  if (!context) return null;
  const source = await chrome.tabs.get(context.sourceTabId).catch(() => null);
  if (
    source &&
    (!!source.incognito !== context.incognito ||
      (context.cookieStoreId && source.cookieStoreId !== context.cookieStoreId))
  ) {
    throw Object.assign(new Error("The browser context for this video page is no longer available."), { contextMismatch: true });
  }
  if (!source && context.incognito) {
    throw Object.assign(new Error("The browser context for this video page is no longer available."), { contextMismatch: true });
  }

  const options = { url: "about:blank", active: false };
  if (source) {
    options.windowId = source.windowId;
    options.openerTabId = source.id;
  } else if (context.windowId != null) options.windowId = context.windowId;
  if (context.cookieStoreId) options.cookieStoreId = context.cookieStoreId;
  let tab;
  try {
    tab = await chrome.tabs.create(options);
  } catch {
    if (context.incognito || context.cookieStoreId) {
      throw Object.assign(new Error("The browser could not open this video page in its original context."), { contextMismatch: true });
    }
    return null; // use the established same-site resolver below, without navigating another tab
  }
  const pending = {
    pageUrl: pageKey(job.page_url),
    restriction: null,
    allowedUrls: new Set(["about:blank", pageKey(job.page_url)]),
    navigationUrl: null,
    navigationStarted: false,
    userNavigated: false,
  };
  pendingPageLoads.set(tab.id, pending);
  temporaryOwners.set(tab.id, pending);
  try {
    const created = await abortable(chrome.tabs.get(tab.id).catch(() => null), signal);
    if (
      !created || created.active || scheduledActivations.has(tab.id) || !!created.incognito !== context.incognito ||
      (context.cookieStoreId && created.cookieStoreId !== context.cookieStoreId)
    ) {
      throw Object.assign(new Error("The browser could not preserve this video's original context."), { contextMismatch: true });
    }
    aborted(signal);
    pending.navigationStarted = true;
    pending.navigationUrl = job.page_url;
    await abortable(chrome.tabs.update(tab.id, { url: job.page_url }), signal);
    const ready = await waitScheduledReady(tab.id, job, signal);
    if (!ready) throw new Error("The browser took too long to open the video page.");
    // Let the response capture and its storage write settle before reading the candidates.
    const captured = mainCandidates(listed(await getItems(tab.id)), job.page_url).some(
      (item) => item.kind === "video" && item.requestMethod === "GET" && !isPreview(item.url) && pageKey(item.pageUrl) === pageKey(job.page_url),
    );
    if (!captured) await abortable(sleep(350), signal);
    await abortable(responseWork.get(tab.id), signal);
    await abortable(queue, signal);
    const current = await chrome.tabs.get(tab.id).catch(() => null);
    if (!current || current.active || pageKey(current.url) !== pending.pageUrl) {
      throw new Error("The video page changed before Grabbit could read it.");
    }
    if (pending.restriction) {
      const { status, retryAfter } = pending.restriction;
      if (status === 429 || status === 503) {
        throw Object.assign(new Error(`The site answered ${status}.`), { rateLimited: true, retryAfter });
      }
      throw new Error(`The site answered ${status}; the browser cannot read this video page.`);
    }
    const checked = await checkLoadedPage(tab.id, job, signal);
    if (!checked?.ok) {
      throw Object.assign(new Error(checked?.error || "The video page changed before Grabbit could read it."), {
        rateLimited: !!checked?.rateLimited,
        retryAfter: checked?.retryAfter ?? null,
      });
    }
    return { tabId: tab.id, pending };
  } catch (error) {
    if (pending.navigationStarted) error.afterNavigation = true;
    await releaseScheduledTab(tab.id, pending);
    throw error;
  }
}

async function waitScheduledReady(tabId, job, signal, ms = 30000) {
  const end = Date.now() + ms;
  for (;;) {
    aborted(signal);
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    if (!tab || tab.active || scheduledActivations.has(tabId)) return false;
    const key = pageKey(tab.url);
    if (key && key !== pageKey(job.page_url)) return false;
    if (!key && tab.url !== "about:blank" && pendingPageLoads.get(tabId)?.userNavigated) return false;
    await abortable(responseWork.get(tabId), signal);
    await abortable(queue, signal);
    const candidates = mainCandidates(listed(await getItems(tabId)), job.page_url).filter(
      (item) => item.kind === "video" && item.requestMethod === "GET" && !isPreview(item.url) && pageKey(item.pageUrl) === pageKey(job.page_url),
    );
    if (candidates.length || (key === pageKey(job.page_url) && tab.status === "complete")) return true;
    if (Date.now() >= end) return false;
    await sleep(200);
  }
}

async function checkLoadedPage(tabId, job, signal) {
  for (let attempt = 0; attempt < 5; attempt++) {
    aborted(signal);
    try {
      const reply = await abortable(chrome.tabs.sendMessage(tabId, { type: "kvsCheckPage", url: job.page_url }), signal);
      if (reply) return reply;
    } catch {}
    await sleep(250);
  }
  return { error: "The site's page could not be read in the browser." };
}

async function releaseScheduledTab(tabId, pending) {
  pendingPageLoads.delete(tabId);
  responseWork.delete(tabId);
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  const tabKey = pageKey(tab?.url);
  const stillOurs = pending && !pending.userNavigated && !scheduledActivations.has(tabId) &&
    (tab?.url === "about:blank" || pending.allowedUrls.has(tabKey));
  const latest = stillOurs && !tab?.active ? await chrome.tabs.get(tabId).catch(() => null) : null;
  if (latest && !latest.active && !scheduledActivations.has(tabId) &&
      !pending.userNavigated && (latest.url === "about:blank" || pending.allowedUrls.has(pageKey(latest.url)))) {
    await chrome.tabs.remove(tabId).catch(() => {});
  }
  temporaryOwners.delete(tabId);
  scheduledActivations.delete(tabId);
}

async function waitComplete(tabId, ms = 30000, signal) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    aborted(signal);
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    if (!tab) return false;
    if (tab.active || scheduledActivations.has(tabId) || temporaryOwners.get(tabId)?.userNavigated) return false;
    if (tab.status === "complete") return true;
    await sleep(300);
  }
  return false;
}

/** Ask a tab to resolve a video page; retried while its content script is still loading. */
async function askTab(tabId, job, tries = 5, current = false, signal) {
  for (let i = 0; i < tries; i++) {
    aborted(signal);
    try {
      // a tab closed in the middle of the request never answers: stop waiting when it goes
      let gone;
      const closed = new Promise((resolve) => {
        gone = (id) => id === tabId && resolve(null);
        chrome.tabs.onRemoved.addListener(gone);
      });
      const asking = chrome.tabs.sendMessage(tabId, { type: "kvsResolveLink", url: job.page_url, title: job.title, current });
      try {
        const reply = await abortable(Promise.race([asking, closed]), signal);
        if (reply) return reply;
        if (!(await chrome.tabs.get(tabId).catch(() => null))) return null;
      } finally {
        chrome.tabs.onRemoved.removeListener(gone);
        asking.catch(() => {});
      }
    } catch {}
    await sleep(1000);
  }
  return null;
}

/** One browser-tab captured candidate first; a genuine miss reuses that loaded document. */
async function resolveJob(job, signal, checkCooldown, onStart) {
  const origin = originOf(job.page_url);
  if (!origin) throw new Error("Not a web address.");
  const exact = pageKey(job.page_url);
  let tabId = -1;
  let pending = null;
  let temporary = false;
  let legacyOwner = null;
  let context = null;
  let captureLock = null;
  let captureToken = null;
  try {
    try {
      context = await contextForPage(job.page_url);
      captureLock = scheduledLock(origin, context);
      const acquiring = captureLock.acquire();
      try {
        captureToken = await abortable(acquiring, signal);
      } catch (error) {
        acquiring.then((token) => captureLock.release(token));
        throw error;
      }
      aborted(signal);
      checkCooldown?.();
      onStart?.();
      const opened = await scheduledTab(job, context, signal);
      if (opened) ({ tabId, pending } = opened), (temporary = true);
    } catch (error) {
      if (signal?.aborted || error?.afterNavigation || error?.rateLimited || error?.contextMismatch) throw error;
      // A tab creation/API miss before navigation leaves the previous resolver available.
    }
    if (tabId >= 0) {
      // Recheck immediately before reading; the user may have activated or navigated this tab.
      const current = await chrome.tabs.get(tabId).catch(() => null);
      if (!current || current.active || pageKey(current.url) !== exact) {
        throw new Error("The video page changed before Grabbit could read it.");
      }
      const items = mainCandidates(listed(await getItems(tabId)), job.page_url);
      const candidates = items.filter(
        (item) => item.kind === "video" && item.requestMethod === "GET" &&
          !isPreview(item.url) && pageKey(item.pageUrl) === exact,
      );
      if (candidates.length === 1) {
        const candidate = candidates[0];
        const item = await kvsItem(
          { url: candidate.url, pageUrl: job.page_url, title: job.title || candidate.tabTitle, filename: fileName(candidate.url) },
          (u) => cookiesFor(u, tabId),
          navigator.userAgent,
        );
        if (!item) throw new Error("Not a web address.");
        return { ...item, size: candidate.size };
      }
      const beforeFallback = await chrome.tabs.get(tabId).catch(() => null);
      if (!beforeFallback || beforeFallback.active || pageKey(beforeFallback.url) !== exact) {
        throw new Error("The video page changed before Grabbit could read it.");
      }
      const reply = await askTab(tabId, job, 5, true, signal);
      if (!reply) throw new Error("The site's page could not be read in the browser.");
      if (reply.error) throw Object.assign(new Error(reply.error), { rateLimited: !!reply.rateLimited, retryAfter: reply.retryAfter ?? null });
      const item = await kvsItem(
        { url: reply.url, pageUrl: job.page_url, title: reply.title, filename: reply.filename },
        (u) => cookiesFor(u, tabId),
        navigator.userAgent,
      );
      if (!item) throw new Error("Not a web address.");
      return item;
    }

    // No browser context or temporary-tab API: retain the previous resolver path.
    const host = new URL(origin).hostname;
    const tabs = (await chrome.tabs.query({ url: [`*://${host}/*`] }).catch(() => []))
      .filter((t) => originOf(t.url) === origin && !t.discarded && t.id >= 0 && !temporaryOwners.has(t.id));
    let reply = null;
    for (const tab of tabs) {
      reply = await askTab(tab.id, job, 1, false, signal);
      if (reply) { tabId = tab.id; break; }
    }
    if (!reply) {
      const opened = await backgroundTab(origin, signal);
      tabId = opened.tabId;
      legacyOwner = opened.owner;
      reply = await askTab(tabId, job, 5, false, signal);
    }
    if (!reply) throw new Error("The site's page could not be read in the browser.");
    if (reply.error) throw Object.assign(new Error(reply.error), { rateLimited: !!reply.rateLimited, retryAfter: reply.retryAfter ?? null });
    const item = await kvsItem(
      { url: reply.url, pageUrl: job.page_url, title: reply.title, filename: reply.filename },
      (u) => cookiesFor(u, tabId), navigator.userAgent,
    );
    if (!item) throw new Error("Not a web address.");
    return item;
  } finally {
    if (temporary) await releaseScheduledTab(tabId, pending);
    if (legacyOwner) await releaseScheduledTab(tabId, legacyOwner);
    if (captureLock && captureToken != null) captureLock.release(captureToken);
  }
}

async function closeOwnTabs() {
  // Older builds stored persistent resolver-tab IDs. They may outlive that tab and be reused by
  // the browser, so discard the obsolete registry without acting on any tab it names.
  await chrome.storage.session.set({ linkTabs: {} });
}

// Each browser profile with the extension has a name of its own, so the app can tell them apart
// and never asks two of them for the same video.
let naming = null;
function clientId() {
  naming ??= chrome.storage.local.get("clientId").then(async ({ clientId: id }) => {
    if (id) return id;
    const made = crypto.randomUUID();
    await chrome.storage.local.set({ clientId: made });
    return made;
  });
  return naming;
}

const links = createLinkLoop({
  pacers: globalThis.GrabbitKVS.createPacers(),
  ask: async (message) => askApp({
    ...message,
    client: await clientId(),
    ...(message.type === "links_wanted" && !message.peek ? { capture_ahead: true } : {}),
  }),
  resolve: resolveJob,
  deliver: (id, item) => askApp(linkMessage(id, item)),
  sleep,
  onIdle: async ({ waiting } = {}) => {
    if (waiting) {
      // the app went away with videos still queued: look again now and then
      chrome.alarms.create("links-poll", { delayInMinutes: 3, periodInMinutes: 3 });
    } else {
      await chrome.storage.local.remove("linksActive");
      chrome.alarms.clear("links-poll");
    }
    await closeOwnTabs();
  },
});

async function startLinks() {
  await chrome.storage.local.set({ linksActive: true });
  chrome.alarms.create("links-poll", { delayInMinutes: 0.5, periodInMinutes: 0.5 });
  links.run().catch((error) => console.warn("[grabbit]", error));
}

/**
 * Videos can start waiting for a link without the extension having queued anything just now: after
 * "Resume all" or "Try again" in the app, or when a single download's link stops working. So look
 * now and then, without opening a closed app, and start the loop if any wait.
 */
async function watchLinks() {
  if (links.running) return;
  const reply = await askApp({ type: "links_wanted", peek: true, start: false });
  if (reply.ok && reply.waiting > 0 && !links.running) await startLinks();
}

// the service worker may have been stopped while jobs waited: pick the loop up again
chrome.storage.local.get("linksActive").then((v) => (v.linksActive ? startLinks() : watchLinks()));
chrome.alarms.get("links-watch").then((alarm) => {
  if (!alarm) chrome.alarms.create("links-watch", { periodInMinutes: 1 });
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "links-poll" && !links.running) startLinks();
  if (alarm.name === "links-watch") watchLinks();
});

/** Queue the listed videos in the app at once; the loop then fetches each link when needed. */
async function queueMany(sender, entries) {
  const origin = originOf(sender.tab.url);
  const client = await clientId();
  const items = entries
    .slice(0, 100)
    .filter((e) => originOf(e?.url) === origin)
    .map((e) => ({ ...pageJob(e), client }));
  const reply = await sendMany(items);
  if (reply.ok) {
    const batch = entries.slice(0, 100).filter((e) => originOf(e?.url) === origin);
    const accepted = Array.isArray(reply.results)
      ? batch.filter((_, index) => reply.results[index]?.ok && reply.results[index]?.id)
      : batch;
    await rememberPageContexts(accepted, sender.tab).catch((error) => console.warn("[grabbit]", error));
    startLinks();
  }
  return reply;
}

async function handle(message, sender) {
  // only our own pages (the popup) may name a tab; content scripts act on their own
  const ours = sender.url?.startsWith(chrome.runtime.getURL(""));
  const tabId = ours ? message.tabId : sender.tab.id;
  if (message.type === "queueStatus" && ours) return queueStatus(message.host);
  if (message.type === "prioritizeSite" && ours) return prioritizeSite(message.host, message.prioritized);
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
  if (message.type === "kvsCanQueue" && !ours && sender.tab) {
    // a newer app can queue page-link jobs; an older one answers "Unknown request."
    const reply = await askApp({ type: "links_wanted", peek: true });
    return { ok: reply.ok, queue: reply.ok, legacy: reply.error === "Unknown request.", error: reply.error };
  }
  if (message.type === "kvsQueueMany" && !ours && sender.tab && Array.isArray(message.items)) {
    return queueMany(sender, message.items);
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
  if (message.type === "kvsLock" && !ours && sender.tab) {
    const token = await acquireLock();
    // a tab that was closed while it waited must not hold everyone else up
    if (!(await chrome.tabs.get(sender.tab.id).catch(() => null))) return (releaseLock(token), { ok: false });
    lockOwners.set(token, sender.tab.id);
    return { ok: true, token };
  }
  if (message.type === "kvsUnlock" && !ours && sender.tab) {
    lockOwners.delete(message.token);
    return (releaseLock(message.token), { ok: true });
  }
  if (message.type === "askQualities" && !ours && sender.tab) {
    return askApp({ type: "qualities", token: message.token, url: sender.tab.url, heights: message.heights, title: message.title });
  }
  if (message.type === "askPicked" && !ours && sender.tab) {
    return askApp({ type: "picked", token: message.token, done: message.done === true });
  }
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
