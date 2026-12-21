// Floating "Download" button over each visible <video> (whether or not media was detected).
(() => {
  const buttons = new Map(); // video element -> button host
  let timer;
  let hiddenSites = [];
  // Design tokens — Smoked Obsidian Gold (dark mode only); content scripts cannot import modules, so a copy lives here.
  const TOKENS = {
    bg: "#0F1013",
    surface: "#18191D",
    elevated: "#22242A",
    border: "#2C2F36",
    text: "#F5F2EB",
    textMuted: "#B6B2AA",
    accent: "#FFC847",
    hover: "#FFD56B",
    accentSoft: "#3A2F14",
    onAccent: "#17130A",
    accent2: "#67D5E8",
    success: "#69D39A",
    warning: "#FFD166",
    danger: "#FF8585",
  };
  /** Custom properties for a shadow host: the UI inside reads var(--gb-*). */
  const vars = () => Object.entries(TOKENS).map(([k, v]) => `--gb-${k}:${v};`).join("");
  let pos = { top: 8, right: 8 }; // the same on every site
  const clamp = (v, max) => Math.min(Math.max(v, 0), Math.max(max, 0));
  const load = () =>
    chrome.storage.local.get(["hiddenSites", "buttonPos"]).then((s) => {
      hiddenSites = s.hiddenSites ?? [];
      pos = s.buttonPos ?? pos;
      place();
    }, () => {});
  load();
  chrome.storage.onChanged.addListener(load); // the popup's "Show download button" works without a reload
  let toast;

  function showToast(ok, text) {
    toast?.remove();
    const host = (toast = document.createElement("div"));
    host.style.cssText = "position:fixed;z-index:2147483647;right:16px;bottom:16px;" + vars();
    const box = document.createElement("div");
    box.setAttribute("role", ok ? "status" : "alert");
    box.textContent = text;
    box.style.cssText =
      "font:13px system-ui,sans-serif;color:var(--gb-text);background:var(--gb-surface);border:1px solid var(--gb-border);" +
      `border-left:4px solid ${ok ? "var(--gb-success)" : "var(--gb-danger)"};border-radius:6px;padding:10px 14px;` +
      "max-width:320px;overflow-wrap:anywhere;";
    // closed shadow root: the page cannot read the message
    host.attachShadow({ mode: "closed" }).append(box);
    document.documentElement.append(host);
    setTimeout(() => host.remove(), ok ? 3000 : 8000);
  }

  /** On a KVS video page: the best quality, decoded, to send instead of the sniffed src. */
  function kvsVideo() {
    const K = globalThis.GrabbitKVS;
    if (!K || window !== top) return undefined;
    try {
      const html = document.documentElement.outerHTML;
      if (!K.isVideoPage(location.href, html)) return undefined;
      const found = K.resolve(html, location.href);
      const best = found.variants[0];
      if (!best) return undefined;
      const title = found.title || document.title;
      return { url: best.url, title, filename: K.fileName(title) };
    } catch {
      return undefined;
    }
  }

  // The background asks the page to request a /get_video/ link, so webRequest can read where the browser is sent.
  let probe; // the hidden <video> of the fallback
  chrome.runtime.onMessage.addListener((message) => {
    if (message?.type !== "kvsTrigger" || window !== top) return;
    probe?.remove();
    probe = undefined;
    if (message.mode === "fetch") {
      // same-origin from the page: its Referer and cookies; one byte is enough to be redirected
      fetch(message.url, { credentials: "include", redirect: "manual", headers: { Range: "bytes=0-0" } })
        .then((r) => r.body?.cancel())
        .catch(() => {});
    } else if (message.mode === "video") {
      probe = document.createElement("video");
      probe.muted = true;
      probe.preload = "metadata";
      probe.style.cssText = "position:fixed;left:-9999px;top:0;width:2px;height:2px;opacity:0;pointer-events:none;";
      probe.src = message.url;
      document.documentElement.append(probe);
    }
  });

  /** The item with its link swapped for the storage link the browser is redirected to (if any). */
  async function withStorageLink(item) {
    const K = globalThis.GrabbitKVS;
    const ask = async (url) => {
      try {
        return (await chrome.runtime.sendMessage({ type: "kvsResolveRedirect", url, pageUrl: item.pageUrl }))?.url ?? "";
      } catch {
        return "";
      }
    };
    const found = await K.storageLink(item.url, item.pageUrl, ask);
    return { ...item, url: found.url, direct: !found.redirected };
  }

  function retryAfter(response) {
    const v = response.headers.get("retry-after");
    if (!v) return null;
    const n = Number(v);
    if (Number.isFinite(n)) return Math.max(0, n);
    const t = Date.parse(v);
    return Number.isNaN(t) ? null : Math.max(0, (t - Date.now()) / 1000);
  }
  let direct = 0; // videos sent with the front-door link because no redirect was seen
  const pause = () => new Promise((r) => setTimeout(r, globalThis.GrabbitKVS.LIMITS.pauseMs));
  // one request at a time, same origin, with the user's own session
  async function get(url) {
    const K = globalThis.GrabbitKVS;
    if (new URL(url).origin !== location.origin) throw new Error("other site");
    const response = await fetch(url, { credentials: "include" });
    const text = await response.text();
    const limited = (message) => Object.assign(new Error(message), { rateLimited: true, retryAfter: retryAfter(response) });
    if (response.status === 429 || response.status === 503) throw limited(`The site answered ${response.status}.`);
    if (K.isChallenge(text, response.status)) throw limited(K.CHALLENGE_MESSAGE);
    if (!response.ok) throw new Error(`The site answered ${response.status}.`);
    return text;
  }
  /** Resolve one video page right now: signed links are minted per page load and expire. */
  async function resolveFresh(link) {
    // one video page at a time over every tab of the browser (see background.js)
    let token = null;
    try {
      token = (await chrome.runtime.sendMessage({ type: "kvsLock" }))?.token ?? null;
    } catch {}
    try {
      return await resolveLocked(link);
    } finally {
      if (token != null) chrome.runtime.sendMessage({ type: "kvsUnlock", token }).catch(() => {});
    }
  }
  async function resolveLocked(link) {
    const K = globalThis.GrabbitKVS;
    await pause();
    const page = await get(link.url);
    const info = K.resolve(page, link.url);
    const best = info.variants[0];
    if (!best && info.onlyPreview) throw new Error(K.PREVIEW_MESSAGE);
    if (!best) return null;
    const title = (info.via === "flashvars" && info.title) || link.title || info.title;
    const item = await withStorageLink({ url: best.url, pageUrl: link.url, title, filename: K.fileName(title) });
    if (item.direct) direct++;
    return item;
  }

  // the background asks for a waiting video's file link (see links.js): resolved here, with this site's session
  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    if (message?.type !== "kvsResolveLink" || window !== top) return;
    (async () => {
      if (new URL(message.url).origin !== location.origin) return { error: "Not from this site." };
      const item = await resolveFresh({ url: message.url, title: message.title });
      return item ? { url: item.url, title: item.title, filename: item.filename } : { error: "No video found on the page." };
    })().then(reply, (error) =>
      reply({ error: error?.message || "The page could not be read.", rateLimited: !!error?.rateLimited, retryAfter: error?.retryAfter ?? null }),
    );
    return true;
  });

  // "Download all videos" on KVS listing pages (profiles, playlists, categories, search)
  let allHost;
  function makeAllControl() {
    const K = globalThis.GrabbitKVS;
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;z-index:2147483647;margin:0;padding:0;left:16px;bottom:16px;" + vars();
    const root = host.attachShadow({ mode: "closed" });
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Download all videos";
    button.title = "Send every video on this list to Grabbit";
    button.style.cssText =
      "font:600 13px system-ui,sans-serif;color:var(--gb-onAccent);background:var(--gb-accent);border:1px solid var(--gb-onAccent);" +
      "border-radius:4px;padding:6px 12px;cursor:pointer;";
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    status.style.cssText =
      "font:12px system-ui,sans-serif;color:var(--gb-text);background:var(--gb-surface);border:1px solid var(--gb-border);" +
      "border-radius:4px;padding:4px 8px;margin-top:4px;max-width:300px;overflow-wrap:anywhere;display:none;";
    const say = (text) => {
      status.textContent = text;
      status.style.display = text ? "block" : "none";
    };
    async function run() {
      const found = new Map();
      const queue = [];
      const seen = new Set();
      const first = location.href.split("#")[0];
      seen.add(first);
      let html = document.documentElement.outerHTML;
      let pageUrl = first;
      let pages = 1;
      for (;;) {
        for (const link of K.videoLinks(html, pageUrl)) {
          if (found.size < K.LIMITS.videos && !found.has(link.id)) found.set(link.id, link);
        }
        say(`Found ${found.size}…`);
        for (const next of K.pagers(html, first, pageUrl)) if (!seen.has(next)) (seen.add(next), queue.push(next));
        if (found.size >= K.LIMITS.videos || !queue.length || pages >= K.LIMITS.pages) break;
        await pause();
        const url = queue.shift();
        try {
          html = await get(url);
        } catch (error) {
          if (error.message === K.CHALLENGE_MESSAGE) throw error;
          break; // keep what we have
        }
        pages++;
        // an ajax fragment's links are relative to the listing; its URL tells pagers which page it is
        pageUrl = url;
        const added = K.videoLinks(html, /[?&]mode=async\b/.test(url) ? first : url).filter((l) => !found.has(l.id)).length;
        if (!added) break;
      }
      return [...found.values()];
    }
    const ask = async (message) => {
      try {
        return await chrome.runtime.sendMessage(message);
      } catch {
        return { ok: false, error: "Reload the page and try again." };
      }
    };
    /** Every video goes into the app's queue at once; each file link is found when its turn comes. */
    async function queueAll(links) {
      const result = await K.queueAll(links, {
        sendMany: (items) => ask({ type: "kvsQueueMany", items }),
        sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
        stopped: () => stopping,
        progress: ({ index, total }) => say(`Queued ${index}/${total}…`),
      });
      const handled = result.sent + result.skipped;
      if (!handled && !result.stopped) throw new Error(result.error || "No videos could be queued.");
      const queued = result.sent + result.skipped;
      say(
        (result.stopped ? "Stopped. " : "") +
          `All ${queued} queued in Grabbit (${result.skipped} already had)` +
          (result.failed ? `, ${result.failed} failed${result.error ? `: ${result.error}` : ""}` : "") +
          ". Keep the browser open: it finds each video's link when Grabbit starts it.",
      );
    }
    async function download(links) {
      const can = await ask({ type: "kvsCanQueue" });
      if (can?.queue) return queueAll(links);
      if (!can?.legacy && can?.error && !/Reload/.test(can.error)) throw new Error(can.error);
      return downloadOneByOne(links);
    }
    async function downloadOneByOne(links) {
      direct = 0;
      const result = await K.sendAll(links, {
        resolve: resolveFresh,
        send: (item) => ask({ type: "kvsAdd", item }),
        sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
        stopped: () => stopping,
        progress: ({ index, total, title, state }) =>
          say(`${state === "retrying" ? "Retrying" : "Sending"} ${index}/${total}${title ? ` — ${title}` : ""}`),
      });
      const handled = result.sent + result.skipped;
      if (!handled && !result.stopped) throw new Error(result.error || "No videos could be read from this list.");
      const summary = K.summary(result, links.length);
      say(
        result.stopped
          ? `Stopped. ${summary}`
          : result.failed || result.skipped
            ? `${summary} You can close this tab.`
            : `All ${result.sent} sent to Grabbit - you can close this tab.` +
              (direct ? ` ${direct} sent without a storage link (no redirect seen).` : ""),
      );
    }
    let stopping = false;
    let links = null; // the crawled list, waiting for the user's confirmation
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (!event.isTrusted) return; // user-initiated only
      if (links) {
        // second, confirming click: now fetch and send each video, one after the other
        const list = links;
        links = null;
        stopping = false;
        button.disabled = true;
        stop.style.display = "inline-block";
        try {
          await download(list);
        } catch (error) {
          say(error?.message || "Not sent.");
        }
        stop.style.display = "none";
        button.textContent = "Download all videos";
        button.disabled = false;
        return;
      }
      button.disabled = true;
      try {
        const list = await run();
        if (!list.length) throw new Error("No videos could be read from this list.");
        links = list;
        say(`Found ${list.length} video${list.length === 1 ? "" : "s"}.`);
        button.textContent = `Download ${list.length} video${list.length === 1 ? "" : "s"}`;
      } catch (error) {
        say(error?.message || "Not sent.");
      }
      button.disabled = false;
    });
    const stop = document.createElement("button");
    stop.type = "button";
    stop.textContent = "Stop";
    stop.title = "Stop after the current video";
    stop.style.cssText =
      "display:none;font:600 13px system-ui,sans-serif;color:var(--gb-text);background:var(--gb-surface);border:1px solid var(--gb-border);" +
      "border-radius:4px;padding:6px 8px;margin-left:4px;cursor:pointer;";
    stop.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!event.isTrusted) return;
      stopping = true;
      stop.style.display = "none";
      say("Stopping after this video…");
    });
    root.append(button, stop, status);
    return host;
  }

  const listingChecked = new Map(); // url -> is a KVS listing
  function placeAll() {
    const K = globalThis.GrabbitKVS;
    if (!K || window !== top || allHost?.isConnected || hiddenSites.includes(location.hostname)) return;
    // cheap check first: only listing paths and KVS/Astro-looking pages (kt_player, list blocks, OpenPlayer) are serialized and read, once per URL
    const url = location.href;
    if (listingChecked.get(url) === false) return;
    if (!listingChecked.has(url)) {
      let listing = false;
      try {
        const kvsPage =
          K.isListingPath(location.pathname) ||
          document.querySelector("#kt_player, [id^=kt_player], [data-block-id], .list-videos, astro-island") ||
          [...document.scripts].some((s) => s.textContent.includes("kt_player"));
        listing = !!kvsPage && K.isListing(url, document.documentElement.outerHTML);
      } catch {}
      listingChecked.set(url, listing);
    }
    if (!listingChecked.get(url)) return;
    allHost = makeAllControl();
    document.documentElement.append(allHost);
  }
  if (window === top) [500, 2000, 5000].forEach((ms) => setTimeout(placeAll, ms));

  function makeButton(video) {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;z-index:2147483647;margin:0;padding:0;" + vars();
    // closed shadow root: page styles and scripts cannot reach the button
    const root = host.attachShadow({ mode: "closed" });
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Download";
    button.title = "Download with Grabbit";
    button.style.cssText =
      "font:600 13px system-ui,sans-serif;color:var(--gb-onAccent);background:var(--gb-accent);border:1px solid var(--gb-onAccent);" +
      "border-radius:4px;padding:6px 12px;cursor:pointer;";
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (moved) return (moved = false); // that was a drag
      if (!event.isTrusted) return; // downloads are user-initiated only
      button.disabled = true; // starting the app takes a moment: no double downloads
      button.textContent = "Sending…";
      let reply;
      try {
        let kvs = kvsVideo();
        if (kvs) kvs = await withStorageLink({ ...kvs, pageUrl: location.href });
        const K = globalThis.GrabbitKVS;
        if (!kvs && K?.isPreviewUrl(video.currentSrc)) {
          reply = { ok: false, error: K.PREVIEW_MESSAGE };
        } else reply = await chrome.runtime.sendMessage({ type: "downloadVideo", src: video.currentSrc, kvs });
      } catch {
        // the extension was reloaded or removed under this page
        reply = { ok: false, error: "Reload the page and try again." };
      }
      button.disabled = false;
      button.textContent = "Download";
      showToast(!!reply?.ok, reply?.ok ? "Sent to Grabbit." : `Not sent. ${reply?.error ?? ""}`);
    });
    const hide = document.createElement("button");
    hide.type = "button";
    hide.textContent = "×";
    hide.title = "Hide the download button on this site";
    hide.setAttribute("aria-label", hide.title);
    hide.style.cssText =
      "font:600 13px system-ui,sans-serif;color:var(--gb-text);background:var(--gb-surface);border:1px solid var(--gb-border);" +
      "border-radius:4px;padding:6px 8px;margin-left:4px;cursor:pointer;";
    hide.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!event.isTrusted) return;
      chrome.storage.local.set({ hiddenSites: [...new Set([...hiddenSites, location.hostname])] }).catch(() => {});
    });
    // drag the button to move it: one spot for every site; a drag never counts as a click
    let drag;
    let moved = false;
    button.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      drag = { x: event.clientX, y: event.clientY, start: { ...pos } };
      moved = false;
      button.setPointerCapture(event.pointerId);
    });
    button.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!moved && Math.hypot(dx, dy) < 4) return;
      moved = true;
      const box = video.getBoundingClientRect();
      pos = {
        top: clamp(drag.start.top + dy, box.height - host.offsetHeight),
        right: clamp(drag.start.right - dx, box.width - host.offsetWidth),
      };
      place();
    });
    button.addEventListener("pointerup", () => {
      if (drag && moved) chrome.storage.local.set({ buttonPos: pos }).catch(() => {});
      drag = null;
    });
    root.append(button, hide);
    return host;
  }

  const PLAYER_SELECTORS =
    'iframe, #video-player, .responsive-player, .video-player, .video-js, .jwplayer, .plyr, .fp-player, [id*="player"], [class*="player"]';

  let detectedCount = 0;
  let childFrameActive = false;
  let childFrameTimer;
  const CHILD_FRAME_TTL = 10_000;
  let lastFrameActive = null;
  let lastFrameHeartbeat = 0;
  let fallbackHost;

  function collectVideos(root = document, out = new Set()) {
    if (!root?.querySelectorAll) return out;
    for (const video of root.querySelectorAll("video")) out.add(video);
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) collectVideos(el.shadowRoot, out);
    }
    return out;
  }

  function isVisibleEl(el, box) {
    if (!(box.width >= 150 && box.height >= 80 && box.bottom > 0 && box.top < innerHeight)) return false;
    try {
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") return false;
    } catch {
      try {
        if (typeof el.checkVisibility === "function") return el.checkVisibility({ checkVisibilityCSS: true });
      } catch {}
    }
    return true;
  }

  function findPlayerContainer() {
    let best = null;
    let bestArea = 0;
    for (const el of document.querySelectorAll(PLAYER_SELECTORS)) {
      if (el === fallbackHost) continue;
      const box = el.getBoundingClientRect();
      if (!isVisibleEl(el, box)) continue;
      const area = box.width * box.height;
      if (area > bestArea) {
        bestArea = area;
        best = { el, box };
      }
    }
    return best;
  }

  function makeFallbackButton() {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;z-index:2147483647;margin:0;padding:0;" + vars();
    const root = host.attachShadow({ mode: "closed" });
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Download";
    button.title = "Download with Grabbit";
    button.style.cssText =
      "font:600 13px system-ui,sans-serif;color:var(--gb-onAccent);background:var(--gb-accent);border:1px solid var(--gb-onAccent);" +
      "border-radius:4px;padding:6px 12px;cursor:pointer;";
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (!event.isTrusted) return;
      button.disabled = true;
      button.textContent = "Sending…";
      let reply;
      try {
        let kvs = kvsVideo();
        if (kvs) kvs = await withStorageLink({ ...kvs, pageUrl: location.href });
        reply = await chrome.runtime.sendMessage({ type: "downloadVideo", src: "", kvs });
      } catch {
        reply = { ok: false, error: "Reload the page and try again." };
      }
      button.disabled = false;
      button.textContent = "Download";
      showToast(!!reply?.ok, reply?.ok ? "Sent to Grabbit." : `Not sent. ${reply?.error ?? ""}`);
    });
    const hide = document.createElement("button");
    hide.type = "button";
    hide.textContent = "×";
    hide.title = "Hide the download button on this site";
    hide.setAttribute("aria-label", hide.title);
    hide.style.cssText =
      "font:600 13px system-ui,sans-serif;color:var(--gb-text);background:var(--gb-surface);border:1px solid var(--gb-border);" +
      "border-radius:4px;padding:6px 8px;margin-left:4px;cursor:pointer;";
    hide.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!event.isTrusted) return;
      chrome.storage.local.set({ hiddenSites: [...new Set([...hiddenSites, location.hostname])] }).catch(() => {});
    });
    root.append(button, hide);
    return host;
  }

  function placeFallback() {
    if (window !== top) return;
    const show =
      detectedCount > 0 &&
      buttons.size === 0 &&
      !childFrameActive &&
      !hiddenSites.includes(location.hostname);
    if (!show) {
      if (fallbackHost) {
        fallbackHost.remove();
        fallbackHost = undefined;
      }
      return;
    }
    if (!fallbackHost) fallbackHost = makeFallbackButton();
    if (!fallbackHost.isConnected) document.documentElement.append(fallbackHost);
    fallbackHost.style.display = "block";
    const container = findPlayerContainer();
    if (container) {
      const { box } = container;
      const w = fallbackHost.offsetWidth;
      const h = fallbackHost.offsetHeight;
      const topOffset = clamp(pos.top, box.height - h);
      const rightOffset = clamp(pos.right, box.width - w);
      fallbackHost.style.bottom = "";
      fallbackHost.style.top = `${clamp(box.top + topOffset, innerHeight - h)}px`;
      fallbackHost.style.right = `${clamp(document.documentElement.clientWidth - box.right + rightOffset, document.documentElement.clientWidth - w)}px`;
    } else {
      fallbackHost.style.top = "";
      fallbackHost.style.bottom = "16px";
      fallbackHost.style.right = "16px";
    }
  }

  if (window === top) {
    chrome.runtime.onMessage.addListener((message) => {
      if (message?.type === "mediaDetected" || message?.type === "count") {
        detectedCount = Number(message.count) || 0;
        placeFallback();
      }
    });
    addEventListener("message", (event) => {
      if (!event.data?.__grabbitFrameVideo) return;
      clearTimeout(childFrameTimer);
      childFrameActive = !!event.data.active;
      if (childFrameActive) {
        childFrameTimer = setTimeout(() => {
          childFrameActive = false;
          placeFallback();
        }, CHILD_FRAME_TTL);
      }
      placeFallback();
    });
    setInterval(() => {
      if (buttons.size === 0 && !childFrameActive) {
        chrome.runtime.sendMessage({ type: "count" }).then((reply) => {
          if (reply && typeof reply.count === "number") {
            detectedCount = reply.count;
            placeFallback();
          }
        }).catch(() => {});
      }
    }, 2000);
  }

  function place() {
    const videos = collectVideos(document);
    // KVS players create their <video> late (or not at all before play): anchor on #kt_player meanwhile
    const kt = document.getElementById("kt_player");
    if (kt && !kt.querySelector("video")) videos.add(kt);
    for (const [video, host] of buttons) {
      if (!videos.has(video)) {
        host.remove();
        buttons.delete(video);
      }
    }
    let visibleCount = 0;
    for (const video of videos) {
      const box = video.getBoundingClientRect();
      const visible = isVisibleEl(video, box);
      let host = buttons.get(video);
      if (!visible || hiddenSites.includes(location.hostname)) {
        if (host) host.style.display = "none";
        continue;
      }
      visibleCount++;
      if (!host) buttons.set(video, (host = makeButton(video)));
      if (!host.isConnected) document.documentElement.append(host);
      host.style.display = "block";
      // saved offset from the video's top-right corner, kept inside the video and the viewport
      const w = host.offsetWidth;
      const h = host.offsetHeight;
      const top = clamp(pos.top, box.height - h);
      const right = clamp(pos.right, box.width - w);
      host.style.top = `${clamp(box.top + top, innerHeight - h)}px`;
      host.style.right = `${clamp(document.documentElement.clientWidth - box.right + right, document.documentElement.clientWidth - w)}px`;
    }
    if (window !== top) {
      const active = visibleCount > 0;
      const now = Date.now();
      if (active !== lastFrameActive || (active && now - lastFrameHeartbeat >= 4000)) {
        lastFrameActive = active;
        lastFrameHeartbeat = now;
        try {
          window.top.postMessage({ __grabbitFrameVideo: true, active }, "*");
        } catch {}
      }
    } else {
      placeFallback();
    }
  }

  place();
  // shortcut: polls for moved or new videos; use observers if this shows up in profiles
  timer = setInterval(place, 500);
  document.addEventListener("yt-navigate-finish", place); // YouTube swaps videos without a reload
  addEventListener("scroll", () => (buttons.size || fallbackHost) && place(), { capture: true, passive: true });
})();
