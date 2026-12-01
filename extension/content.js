// Floating "Download" button over each visible <video> once the tab has detected media.
(() => {
  const buttons = new Map(); // video element -> button host
  let timer;

  function makeButton(video) {
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;z-index:2147483647;margin:0;padding:0;";
    // closed shadow root: page styles and scripts cannot reach the button
    const root = host.attachShadow({ mode: "closed" });
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Download";
    button.title = "Download with Grabbit";
    button.style.cssText =
      "font:600 13px system-ui,sans-serif;color:#fff;background:#1f2328;border:1px solid #fff;" +
      "border-radius:6px;padding:6px 12px;cursor:pointer;";
    button.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (!event.isTrusted) return; // downloads are user-initiated only
      let reply;
      try {
        reply = await chrome.runtime.sendMessage({ type: "downloadVideo", src: video.currentSrc });
      } catch {
        reply = { ok: false };
      }
      button.textContent = !reply?.ok ? "Failed, reload page" : reply.stub ? "Logged" : "Sent";
      setTimeout(() => (button.textContent = "Download"), 2000);
    });
    root.append(button);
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
      if (!visible) {
        if (host) host.style.display = "none";
        continue;
      }
      if (!host) buttons.set(video, (host = makeButton(video)));
      if (!host.isConnected) document.documentElement.append(host);
      host.style.display = "block";
      host.style.top = `${Math.max(box.top, 0) + 8}px`;
      host.style.right = `${Math.max(document.documentElement.clientWidth - box.right, 0) + 8}px`;
    }
  }

  function show(count) {
    clearInterval(timer);
    if (count > 0) {
      place();
      // shortcut: polls for moved or new videos; use observers if this shows up in profiles
      timer = setInterval(place, 500);
    } else {
      for (const host of buttons.values()) host.remove();
      buttons.clear();
    }
  }

  chrome.runtime.onMessage.addListener((message) => {
    if (message.type === "count") show(message.count);
  });
  addEventListener("scroll", () => buttons.size && place(), { capture: true, passive: true });
  // frames that load after detection ask for the count
  chrome.runtime.sendMessage({ type: "count" }).then((reply) => show(reply?.count), () => {});
})();
