// Floating "Download" button over each visible <video> (whether or not media was detected).
(() => {
  const buttons = new Map(); // video element -> button host
  let timer;
  let hiddenSites = [];
  // Design tokens (design/tokens.json, direction C); content scripts cannot import modules, so a copy lives here.
  const TOKENS = {
    dark: { bg: "#111214", surface: "#1b1d21", border: "#2f333a", text: "#f0f2f5", accent: "#ffc847", hover: "#ffd36b", onAccent: "#111214", success: "#86b885", danger: "#e87a6e" },
    light: { bg: "#faf8f3", surface: "#ffffff", border: "#d6d1c4", text: "#1a1b1e", accent: "#ffc847", hover: "#ffd36b", onAccent: "#1a1405", success: "#2f6b3a", danger: "#b03a2e" },
  };
  let theme = "auto"; // auto | dark | light, set in the popup
  const scheme = matchMedia("(prefers-color-scheme: light)");
  const palette = () => TOKENS[theme === "auto" ? (scheme.matches ? "light" : "dark") : theme === "light" ? "light" : "dark"];
  /** Custom properties for a shadow host: the UI inside reads var(--gb-*) so it follows the theme. */
  const vars = () => Object.entries(palette()).map(([k, v]) => `--gb-${k}:${v};`).join("");
  const themed = new Set(); // hosts to restyle when the theme changes
  function applyVars() {
    const p = palette();
    for (const host of themed) for (const [k, v] of Object.entries(p)) host.style.setProperty(`--gb-${k}`, v);
  }
  scheme.addEventListener?.("change", applyVars);
  let pos = { top: 8, right: 8 }; // the same on every site
  const clamp = (v, max) => Math.min(Math.max(v, 0), Math.max(max, 0));
  const load = () =>
    chrome.storage.local.get(["hiddenSites", "buttonPos", "theme"]).then((s) => {
      hiddenSites = s.hiddenSites ?? [];
      theme = ["dark", "light"].includes(s.theme) ? s.theme : "auto";
      applyVars();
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
    themed.add(host);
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

  function makeButton(video) {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;z-index:2147483647;margin:0;padding:0;" + vars();
    themed.add(host);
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
        reply = await chrome.runtime.sendMessage({ type: "downloadVideo", src: video.currentSrc });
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

  function place() {
    const videos = new Set(document.querySelectorAll("video"));
    for (const [video, host] of buttons) {
      if (!videos.has(video)) {
        host.remove();
        buttons.delete(video);
      }
    }
    for (const video of videos) {
      const box = video.getBoundingClientRect();
      const visible =
        box.width >= 150 &&
        box.height >= 80 &&
        box.bottom > 0 &&
        box.top < innerHeight &&
        video.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
      let host = buttons.get(video);
      if (!visible || hiddenSites.includes(location.hostname)) {
        if (host) host.style.display = "none";
        continue;
      }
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
  }

  place();
  // shortcut: polls for moved or new videos; use observers if this shows up in profiles
  timer = setInterval(place, 500);
  document.addEventListener("yt-navigate-finish", place); // YouTube swaps videos without a reload
  addEventListener("scroll", () => buttons.size && place(), { capture: true, passive: true });
})();
