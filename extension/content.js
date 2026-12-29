// Floating "Download" button over each visible <video> (whether or not media was detected).
(() => {
  const buttons = new Map(); // video element -> button host
  const ours = new WeakSet(); // what we put on the page: its changes must not wake us
  const roots = new Set([document]); // the document and every open shadow root
  let hiddenSites = [];
  // Design tokens — Big screen (dark only); content scripts cannot import modules, so a copy lives here.
  const TOKENS = {
    bg: "#0B090E",
    surface: "#1A171F",
    elevated: "#2A2631",
    border: "#4A4454",
    text: "#FFFFFF",
    textMuted: "#B9B3C2",
    accent: "#FF4A8D",
    hover: "#FF6CA3",
    onAccent: "#23000F",
    danger: "#FF8A70",
    warning: "#FFD58A",
    paper: "#FFFFFF",
    paperDanger: "#B3200A",
  };
  /** Custom properties for a shadow host: the UI inside reads var(--gb-*). */
  const vars = () => Object.entries(TOKENS).map(([k, v]) => `--gb-${k}:${v};`).join("");
  // the page's own styles must not reach a host, and pages get the system font: the extension's are not exposed to them
  const HOST_CSS = "all:initial;position:fixed;z-index:2147483647;margin:0;padding:0;";
  const FONT = "700 15px/1.2 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif";
  const GLYPHS = {
    download: "M12 3v12m0 0-5-5m5 5 5-5M5 21h14",
    check: "M4 12.5l5 5L20 6.5",
    down: "M6 9l6 6 6-6",
  };

  function glyph(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.style.cssText =
      "width:19px;height:19px;flex:none;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;pointer-events:none;";
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", GLYPHS[name]);
    svg.append(path);
    return svg;
  }

  /** A square dark button that turns pink under the pointer (inline styles only, so no page CSP can block them). */
  function square(extra = "") {
    const button = document.createElement("button");
    button.type = "button";
    button.style.cssText =
      `display:inline-flex;align-items:center;justify-content:center;gap:9px;box-sizing:border-box;min-height:44px;margin:0;border:0;` +
      `border-radius:4px;font:${FONT};white-space:nowrap;cursor:pointer;` + extra;
    let over = false;
    const paint = () => {
      const hot = over || button.dataset?.got === "true";
      button.style.background = hot ? "var(--gb-accent)" : "var(--gb-bg)";
      button.style.color = hot ? "var(--gb-onAccent)" : "var(--gb-text)";
    };
    button.addEventListener("pointerenter", () => ((over = true), paint()));
    button.addEventListener("pointerleave", () => ((over = false), paint()));
    // a ring that shows on any video, for the keyboard only
    button.addEventListener("focus", () => {
      if (button.matches(":focus-visible")) button.style.boxShadow = "0 0 0 2px var(--gb-bg),0 0 0 4px var(--gb-paper)";
    });
    button.addEventListener("blur", () => (button.style.boxShadow = "none"));
    paint();
    button.paint = paint;
    return button;
  }

  /** Icon and words; `got` keeps the button pink. */
  function label(button, icon, text, got = false) {
    button.replaceChildren(glyph(icon), text);
    button.dataset.got = String(got);
    button.paint();
  }

  /** The on-video control: Download, and a small menu beside it. */
  function makeControl() {
    const host = document.createElement("div");
    host.style.cssText = HOST_CSS + vars();
    ours.add(host);
    // closed shadow root: page styles and scripts cannot reach the button
    const root = host.attachShadow({ mode: "closed" });
    const row = document.createElement("div");
    row.style.cssText = "display:flex;gap:2px;";
    const button = square("padding:0 18px 0 14px;border-radius:4px 0 0 4px;");
    button.title = "Download with Grabbit";
    label(button, "download", "Download");
    const more = square("width:40px;padding:0;border-radius:0 4px 4px 0;");
    more.title = "More";
    more.setAttribute("aria-label", "More");
    more.setAttribute("aria-expanded", "false");
    more.append(glyph("down"));
    const menu = document.createElement("div");
    menu.style.cssText =
      "display:none;position:absolute;width:236px;box-sizing:border-box;padding:6px;border-radius:4px;background:var(--gb-paper);";
    const hide = document.createElement("button");
    hide.type = "button";
    hide.textContent = "Hide on this site";
    hide.title = "Hide the download button on this site";
    hide.style.cssText =
      `display:block;width:100%;min-height:40px;margin:0;padding:0 14px;border:0;border-radius:3px;text-align:left;cursor:pointer;` +
      `background:var(--gb-paper);color:var(--gb-bg);font:${FONT};`;
    hide.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!event.isTrusted) return;
      chrome.storage.local.set({ hiddenSites: [...new Set([...hiddenSites, location.hostname])] }).catch(() => {});
    });
    menu.append(hide);

    let open = false;
    const outside = (event) => event.target !== host && toggle(false);
    function toggle(next) {
      open = next;
      more.setAttribute("aria-expanded", String(open));
      menu.style.display = open ? "block" : "none";
      if (!open) return removeEventListener("pointerdown", outside, true);
      addEventListener("pointerdown", outside, true);
      // the menu hangs off the control without moving anything, on the side that has room
      const box = host.getBoundingClientRect();
      const up = box.bottom + 60 > innerHeight;
      menu.style.top = up ? "" : "48px";
      menu.style.bottom = up ? "48px" : "";
      const leftward = box.right >= 236;
      menu.style.right = leftward ? "0" : "";
      menu.style.left = leftward ? "" : "0";
    }
    more.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      toggle(!open);
    });
    root.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !open) return;
      event.stopPropagation();
      toggle(false);
      more.focus();
    });
    root.addEventListener("focusout", (event) => {
      if (open && event.relatedTarget && !menu.contains(event.relatedTarget) && event.relatedTarget !== more) toggle(false);
    });
    row.append(button, more);
    root.append(row, menu);

    let back;
    /** idle, sending, sent: what the main button says. */
    function state(name) {
      clearTimeout(back);
      if (name === "sending") return label(button, "download", "Sending…");
      if (name !== "sent") return label(button, "download", "Download");
      label(button, "check", "On its way", true);
      back = setTimeout(() => state("idle"), 4000);
    }
    return { host, button, state };
  }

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
    host.style.cssText = HOST_CSS + "right:16px;bottom:72px;" + vars();
    ours.add(host);
    const box = document.createElement("div");
    box.setAttribute("role", ok ? "status" : "alert");
    box.textContent = text;
    box.style.cssText =
      `font:${FONT};color:${ok ? "var(--gb-bg)" : "var(--gb-paperDanger)"};background:var(--gb-paper);` +
      "border-radius:4px;padding:12px 18px;max-width:320px;overflow-wrap:anywhere;";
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
    const best = info.variants.find((v) => v.height === link.height) ?? info.variants[0];
    if (!best && info.onlyPreview) throw new Error(K.PREVIEW_MESSAGE);
    if (!best) return null;
    const title = (info.via === "flashvars" && info.title) || link.title || info.title;
    const item = await withStorageLink({ url: best.url, pageUrl: link.url, title, filename: K.fileName(title) });
    if (item.url.split("#")[0] === link.url.split("#")[0]) {
      // names where it came from, for the app's log
      const from = best.url.split("#")[0] === link.url.split("#")[0] ? "the page's data" : "a redirect";
      throw new Error(`No video link: ${from} (${info.via}) pointed back at the page.`);
    }
    if (item.direct) direct++;
    return item;
  }

  // The app opened this page for a pasted link: send it the qualities by itself, wait for the choice
  // made there, then send that video.
  const ASKED = /#grabbit-ask=([\w-]{8,64})$/;
  async function answerApp(token) {
    const K = globalThis.GrabbitKVS;
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const tell = (message) => chrome.runtime.sendMessage({ ...message, token }).catch(() => null);
    let info = null;
    // the video may come late: after the site's own check, or once the player has loaded
    for (let i = 0; i < 120 && !info; i++) {
      const found = K.resolve(document.documentElement.outerHTML, location.href);
      if (found.variants.length) info = found;
      else await wait(1000);
    }
    if (!info) return;
    const title = info.title || document.title;
    const shown = await tell({ type: "askQualities", heights: info.variants.map((v) => v.height || 0), title });
    if (!shown?.ok) return showToast(false, shown?.error || "Grabbit did not answer.");
    for (let i = 0; i < 600; i++) {
      const reply = await tell({ type: "askPicked" });
      if (!reply?.ok || reply.state === "cancelled") return;
      if (reply.state === "chosen") {
        const url = location.href.replace(ASKED, "");
        history.replaceState(history.state, "", url);
        let sent;
        try {
          const item = await resolveFresh({ url, title, height: reply.height });
          sent = item ? await chrome.runtime.sendMessage({ type: "kvsAdd", item }) : { error: "No video found on the page." };
        } catch (error) {
          sent = { error: error?.message };
        }
        if (sent?.ok) await tell({ type: "askPicked", done: true });
        return showToast(!!sent?.ok, sent?.ok ? "Sent to Grabbit" : sent?.error || "Could not send the video.");
      }
      await wait(1000);
    }
  }
  const asked = window === top && ASKED.exec(location.href);
  if (asked) answerApp(asked[1]);

  /** Get a slow player going, muted: some pages only name the file once it is played. */
  function nudgePlayer() {
    const video = document.querySelector("video#videoplayer, #kt_player video, video");
    if (video) {
      video.muted = true;
      video.play?.()?.catch?.(() => {});
    }
    document.querySelector("#kt_player .fp-play, #kt_player .fp-ui")?.click();
  }

  // a video page opened in the background for its link (see tabcapture.js): read as it is now,
  // after its own scripts, not as the server first sent it
  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    if (message?.type !== "kvsReadLive" || window !== top) return;
    (async () => {
      const K = globalThis.GrabbitKVS;
      if (new URL(message.url).origin !== location.origin) return { error: "The page moved to another site." };
      const html = document.documentElement.outerHTML;
      const info = K.resolve(html, location.href);
      const here = location.href.split("#")[0];
      const best = info.variants.find((v) => v.url.split("#")[0] !== here);
      if (!best) {
        if (message.nudge) nudgePlayer();
        return { waiting: true, challenge: K.isChallenge(html), onlyPreview: !!info.onlyPreview };
      }
      const title = (info.via === "flashvars" && info.title) || message.title || info.title || document.title;
      const found = { url: best.url, pageUrl: message.url, title, filename: K.fileName(title) };
      // a storage link is already the end of the line: there is no redirect to wait for
      const item = K.isStorageUrl(best.url) ? { ...found, direct: false } : await withStorageLink(found);
      return { url: item.url, title, filename: item.filename, direct: item.direct };
    })().then(reply, () => reply({ waiting: true }));
    return true;
  });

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
    host.style.cssText = HOST_CSS + "left:16px;bottom:16px;" + vars();
    ours.add(host);
    const root = host.attachShadow({ mode: "closed" });
    const button = square("padding:0 18px 0 14px;");
    button.title = "Send every video on this list to Grabbit";
    const name = (text) => label(button, "download", text);
    name("Download all videos");
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    status.style.cssText =
      `font:${FONT};font-weight:400;color:var(--gb-text);background:var(--gb-surface);border-radius:4px;` +
      "padding:8px 12px;margin-top:4px;max-width:320px;overflow-wrap:anywhere;display:none;";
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
        stop.style.display = "inline-flex";
        try {
          await download(list);
        } catch (error) {
          say(error?.message || "Not sent.");
        }
        stop.style.display = "none";
        name("Download all videos");
        button.disabled = false;
        return;
      }
      button.disabled = true;
      try {
        const list = await run();
        if (!list.length) throw new Error("No videos could be read from this list.");
        links = list;
        say(`Found ${list.length} video${list.length === 1 ? "" : "s"}.`);
        name(`Download ${list.length} video${list.length === 1 ? "" : "s"}`);
      } catch (error) {
        say(error?.message || "Not sent.");
      }
      button.disabled = false;
    });
    const stop = square("padding:0 14px;margin-left:2px;");
    stop.textContent = "Stop";
    stop.title = "Stop after the current video";
    stop.style.display = "none";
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
    const { host, button, state } = makeControl();
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (moved) return (moved = false); // that was a drag
      if (!event.isTrusted) return; // downloads are user-initiated only
      button.disabled = true; // starting the app takes a moment: no double downloads
      state("sending");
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
      state(reply?.ok ? "sent" : "idle");
      showToast(!!reply?.ok, reply?.ok ? "Sent to Grabbit." : `Not sent. ${reply?.error ?? ""}`);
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

  // Only shadow roots need a walk over every element: it is done for new nodes, not on a timer.
  function walk(node) {
    if (node.shadowRoot) watch(node.shadowRoot);
    for (const el of node.querySelectorAll?.("*") ?? []) if (el.shadowRoot) watch(el.shadowRoot);
  }

  function collectVideos() {
    const out = new Set();
    for (const root of roots) {
      if (root !== document && root.host && !root.host.isConnected) roots.delete(root);
      else for (const video of root.querySelectorAll?.("video") ?? []) out.add(video);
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
    const { host, button, state } = makeControl();
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (!event.isTrusted) return;
      button.disabled = true;
      state("sending");
      let reply;
      try {
        let kvs = kvsVideo();
        if (kvs) kvs = await withStorageLink({ ...kvs, pageUrl: location.href });
        reply = await chrome.runtime.sendMessage({ type: "downloadVideo", src: "", kvs });
      } catch {
        reply = { ok: false, error: "Reload the page and try again." };
      }
      button.disabled = false;
      state(reply?.ok ? "sent" : "idle");
      showToast(!!reply?.ok, reply?.ok ? "Sent to Grabbit." : `Not sent. ${reply?.error ?? ""}`);
    });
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
    // the background pushes later changes (see showCount): ask once for what it saw before us
    const askCount = () =>
      chrome.runtime.sendMessage({ type: "count" }).then((reply) => {
        if (reply && typeof reply.count === "number") {
          detectedCount = reply.count;
          placeFallback();
        }
      }).catch(() => {});
    askCount();
    addEventListener("pageshow", (event) => event.persisted && askCount());
  }

  function place() {
    const videos = collectVideos();
    // KVS players create their <video> late (or not at all before play): anchor on #kt_player meanwhile
    const kt = document.getElementById("kt_player");
    if (kt && !kt.querySelector("video")) videos.add(kt);
    seen = videos.size;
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
      if (!host) {
        buttons.set(video, (host = makeButton(video)));
        sizes?.observe(video);
      }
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

  // With a video (or our button) on the page, a slow tick follows what nothing announces (a CSS
  // move) and keeps a frame's heartbeat going. Without one there is no timer at all.
  let tick;
  let pending;
  let seen = 0; // videos at the last look
  function look() {
    place();
    const active = seen > 0 || buttons.size > 0 || !!fallbackHost;
    if (active && !tick) tick = setInterval(look, 1000);
    else if (!active && tick) tick = clearInterval(tick);
  }
  /** Many changes in a row make one look. */
  function schedule() {
    pending ||= setTimeout(() => {
      pending = 0;
      look();
    }, 300);
  }

  const sizes = typeof ResizeObserver === "function" ? new ResizeObserver(schedule) : null;
  const changes = new MutationObserver((records) => {
    let changed = false;
    for (const record of records) {
      if (ours.has(record.target)) continue;
      if (record.type !== "childList") changed = true;
      for (const node of record.addedNodes ?? []) {
        if (node.nodeType !== 1 || ours.has(node)) continue;
        walk(node);
        changed = true;
      }
      for (const node of record.removedNodes ?? []) changed ||= node.nodeType === 1 && !ours.has(node);
    }
    if (changed) schedule();
  });
  function watch(root) {
    if (root !== document) {
      if (roots.has(root)) return;
      roots.add(root);
    }
    changes.observe(root, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["class", "style", "src", "hidden", "width", "height", "open"],
    });
    // media events do not leave a shadow root: listen in each
    for (const name of ["loadedmetadata", "playing", "emptied"]) root.addEventListener?.(name, schedule, true);
    if (root !== document) walk(root);
  }

  // a shadow root attached to an element already there changes nothing we can observe
  const rescan = () => {
    walk(document);
    schedule();
  };
  watch(document);
  walk(document);
  look();
  sizes?.observe(document.documentElement);
  addEventListener("load", rescan);
  [2000, 5000].forEach((ms) => setTimeout(rescan, ms));
  addEventListener("click", () => setTimeout(rescan, 500), { capture: true, passive: true });
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && rescan());
  for (const name of ["resize", "fullscreenchange"]) addEventListener(name, schedule, { passive: true });
  for (const name of ["transitionend", "animationend"]) document.addEventListener(name, schedule, { capture: true, passive: true });
  document.addEventListener("yt-navigate-finish", look); // YouTube swaps videos without a reload
  addEventListener("scroll", () => (seen || buttons.size || fallbackHost) && look(), { capture: true, passive: true });
})();
