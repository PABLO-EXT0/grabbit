import { checkForUpdate, newer, reloadNow, safeUrl } from "./update.js";
import { DEFAULT_TAKEOVER_MB, normalizeMb, withHidden } from "./prefs.js";
import { fileName, formatSize, listed } from "./detect.js";
import { drawLeader, leaderLabel, toneOf } from "./leader.js";

const list = document.querySelector("#items");
const status = document.querySelector("#status");
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const key = `tab:${tab.id}`;
const host = /^https?:/i.test(tab.url ?? "") ? new URL(tab.url).hostname : "";

// Dark mode only (Big screen)
document.documentElement?.setAttribute?.("data-theme", "dark");

const panel = document.querySelector("#settings");
const gear = document.querySelector("#settings-toggle");
gear.addEventListener("click", () => {
  panel.hidden = !panel.hidden;
  gear.setAttribute("aria-expanded", String(!panel.hidden));
  if (!panel.hidden) panel.scrollIntoView?.({ block: "nearest" });
});

const settings = await chrome.storage.local.get(["takeOver", "takeOverError", "takeOverMb", "hiddenSites", "prioritizedSites"]);

const mb = document.querySelector("#take-over-mb");
mb.value = normalizeMb(settings.takeOverMb ?? DEFAULT_TAKEOVER_MB);
mb.addEventListener("change", () => {
  mb.value = normalizeMb(mb.value); // empty or invalid input falls back to the default
  chrome.storage.local.set({ takeOverMb: Number(mb.value) });
});

const toggle = document.querySelector("#take-over");
toggle.checked = Boolean(settings.takeOver);
document.querySelector("#take-over-error").textContent = settings.takeOverError ?? "";
toggle.addEventListener("change", () => {
  document.querySelector("#take-over-error").textContent = "";
  chrome.storage.local.set({ takeOver: toggle.checked, takeOverError: "" });
});

// Desktop queue mini-status bar (graceful if background has no queueStatus handler)
const queueBar = document.querySelector("#queue-bar");
const queueStatus = document.querySelector("#queue-status");
const queueHost = document.querySelector("#queue-host");
if (queueHost) queueHost.textContent = host;

const IDLE = "Sends to the Grabbit app";
function setQueue(state, text) {
  if (!queueBar || !queueStatus) return;
  queueBar.setAttribute?.("data-state", state);
  queueStatus.textContent = text;
}
/** The footer also learns from what a send answered: the app was there, or could not be reached. */
function heard(reply) {
  if (reply?.ok) setQueue("online", "Grabbit is running");
  else if (/^Could not reach Grabbit/.test(reply?.error ?? "")) setQueue("offline", "Grabbit app not reachable");
}

async function refreshQueueStatus() {
  if (typeof chrome.runtime?.sendMessage !== "function") return setQueue("standby", IDLE);
  try {
    const reply = await chrome.runtime.sendMessage({ type: "queueStatus", host });
    if (reply && typeof reply === "object" && reply.ok !== false && (reply.text || reply.active != null || reply.queued != null)) {
      const text = reply.text ?? `${reply.active ?? 0} running, ${reply.queued ?? 0} waiting`;
      const state = reply.state ?? (reply.offline ? "offline" : reply.paused ? "warning" : "online");
      setQueue(state, text);
    } else {
      setQueue("standby", IDLE);
    }
  } catch {
    setQueue("standby", IDLE);
  }
}

// Prioritize this site toggle (stored safely in chrome.storage.local)
const prioritizeSite = document.querySelector("#prioritize-site");
let prioritizedSites = Array.isArray(settings.prioritizedSites) ? settings.prioritizedSites : [];
function renderPrioritize() {
  if (!prioritizeSite) return;
  const active = Boolean(host) && prioritizedSites.includes(host);
  prioritizeSite.disabled = !host;
  prioritizeSite.setAttribute("aria-pressed", String(active));
}
renderPrioritize();
prioritizeSite?.addEventListener("click", async () => {
  if (!host) return;
  const nextActive = !prioritizedSites.includes(host);
  try {
    const stored = await chrome.storage.local.get("prioritizedSites");
    const current = Array.isArray(stored?.prioritizedSites) ? stored.prioritizedSites : prioritizedSites;
    prioritizedSites = nextActive ? [...new Set([...current, host])] : current.filter((h) => h !== host);
    await chrome.storage.local.set({ prioritizedSites });
    renderPrioritize();
    if (typeof chrome.runtime?.sendMessage === "function") {
      try {
        await chrome.runtime.sendMessage({ type: "prioritizeSite", host, prioritized: nextActive });
      } catch {
        // background may not implement prioritizeSite yet
      }
    }
    toast("ok", nextActive ? `${host} goes first.` : `${host} no longer goes first.`, "check");
  } catch (error) {
    toast("error", `Could not update priority: ${error?.message ?? "storage unavailable"}`, "alert");
  }
});

const playlist = document.querySelector("#playlist");
playlist.disabled = !/^https?:/i.test(tab.url ?? "");
playlist.addEventListener("click", async () => {
  playlist.disabled = true;
  toast("", "Opening the playlist in Grabbit…", "spinner");
  let reply;
  try {
    reply = await chrome.runtime.sendMessage({ type: "playlist", tabId: tab.id });
  } catch (error) {
    reply = { ok: false, error: error.message };
  }
  playlist.disabled = false;
  heard(reply);
  if (reply?.ok) toast("ok", "Choose the videos in Grabbit.", "check");
  else toast("error", `Could not get the playlist: ${reply?.error}`, "alert");
});

document.querySelector("#version").textContent = `v${chrome.runtime.getManifest().version}`;
const update = document.querySelector("#update");
const updateNow = document.querySelector("#update-now"); // shown outside the settings once one is found
function offer(found) {
  const reload = found.kind === "reload";
  toast("ok", reload ? `Grabbit ${found.version} is installed: reload to use it.` : `Grabbit ${found.version} is available.`, "download");
  update.textContent = `${reload ? "Reload to" : "Update to"} ${found.version}`;
  updateNow.textContent = update.textContent;
  updateNow.hidden = false;
  action = () => {
    action = null;
    update.textContent = "Check for updates";
    updateNow.hidden = true;
    if (reload) return reloadNow(found.version);
    // Firefox installs only from a click on a link in a page, never from tabs.create: this page has it
    chrome.tabs.create({ url: chrome.runtime.getURL(`install.html?v=${found.version}`) });
    window.close();
  };
}
function show(found) {
  const release = (text, url) => {
    toast("error", `${text} `, "alert");
    if (!safeUrl(url)) return;
    const link = document.createElement("a");
    link.href = url;
    link.textContent = "Open the release page";
    link.addEventListener("click", (event) => {
      event.preventDefault();
      chrome.tabs.create({ url });
    });
    status.append(link);
  };
  if (found.kind === "current") toast("ok", "Grabbit is up to date.", "check");
  else if (found.kind === "error") toast("error", `Could not check for updates: ${found.message}`, "alert");
  else if (found.kind === "app") release(`Grabbit ${found.version} is out. Update the Grabbit app first.`, found.url);
  else if (found.kind === "folder") release(`Grabbit ${found.version} is installed, but this copy loads from another folder: replace that folder.`, found.url);
  else offer(found);
}
let action; // what the next press does: null checks again
async function pressUpdate() {
  if (action) return action();
  update.disabled = true;
  toast("", "Checking for updates…", "spinner");
  const found = await checkForUpdate();
  update.disabled = false;
  show(found);
}
update.addEventListener("click", pressUpdate);
updateNow.addEventListener("click", pressUpdate);

const ICONS = {
  download: "M8 2v8m0 0L5 7m3 3 3-3M3 13h10",
  copy: "M5.5 5.5h7v8h-7zM3.5 10.5v-8h7",
  check: "M3 8.5l3 3 7-7",
  alert: "M8 3v6m0 3v.5",
  spinner: "M8 2a6 6 0 1 0 6 6",
};

function icon(name, className = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  if (className) svg.setAttribute("class", className);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

function toast(className, text, iconName) {
  status.className = className;
  status.replaceChildren(...(text ? [icon(iconName ?? "download", iconName === "spinner" ? "spin" : ""), text] : []));
}

function line(className, text) {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = div.title = text; // page-controlled text: never innerHTML
  return div;
}

/** One card per video: the qualities (itags) of the same video id share it. */
function groups(items) {
  const byVideo = new Map();
  for (const item of items) {
    const id = item.key?.split(":")[0] ?? item.url;
    byVideo.set(id, [...(byVideo.get(id) ?? []), item]);
  }
  return [...byVideo.values()];
}

let activeGetters = []; // selected item getter for each rendered card
const sent = new Set(); // links already handed over while this popup is open
const locked = new Set(); // links the app refused as protected: no button for them
const sendAll = document.querySelector("#send-all");
const tones = await toneOf(host);

async function send(item) {
  let reply;
  try {
    reply = await chrome.runtime.sendMessage({ type: "download", tabId: tab.id, url: item.url });
  } catch (error) {
    reply = { ok: false, error: error.message };
  }
  if (reply?.ok) sent.add(item.url);
  else if (/\bDRM\b/.test(reply?.error ?? "")) locked.add(item.url);
  heard(reply);
  return reply;
}

sendAll?.addEventListener("click", async () => {
  const items = activeGetters.map((get) => get()).filter((item) => item?.url && !locked.has(item.url));
  if (!items.length) return;
  sendAll.disabled = true;
  toast("", `Sending ${items.length} item${items.length === 1 ? "" : "s"}…`, "spinner");
  let done = 0;
  let failed = 0;
  for (const item of items) {
    if ((await send(item))?.ok) done++;
    else failed++;
  }
  sendAll.disabled = false;
  render(current);
  if (failed === 0) toast("ok", `Sent ${done} item${done === 1 ? "" : "s"} to Grabbit.`, "check");
  else if (done > 0) toast("error", `Sent ${done} of ${items.length} (${failed} failed).`, "alert");
  else toast("error", `Could not send detected items (${failed} failed).`, "alert");
});

/** What is known about an item, as one plain line. */
function facts(item, name) {
  if (locked.has(item.url)) return "Protected by the site, not available";
  if (item.kind === "page") return "Video on this page, via yt-dlp";
  // a manifest's own size says nothing about the stream's
  if (item.kind === "hls" || item.kind === "dash") return `${item.kind.toUpperCase()} stream, ${name}`;
  return `${leaderLabel(item)}, ${formatSize(item.size)}, ${name}`;
}

function row(variants, index) {
  let item = variants[0];
  activeGetters.push(() => item);
  const lead = index === 0;
  const pic = document.createElement("div");
  pic.className = "pic";
  const info = document.createElement("div");
  info.className = "info";
  const button = document.createElement("button");
  const copy = document.createElement("button");
  const li = document.createElement("li");
  const nameOf = () => (item.kind === "page" ? item.tabTitle : fileName(item.url));

  function show() {
    const name = nameOf();
    const via = item.kind === "page" ? " via yt-dlp" : "";
    const isLocked = locked.has(item.url);
    const got = sent.has(item.url);
    li.className = [lead ? "lead" : "row", isLocked ? "locked" : ""].join(" ").trim();
    pic.replaceChildren(drawLeader(tones, leaderLabel(item)));
    info.replaceChildren(line("title", item.tabTitle || name), line("meta", facts(item, name)));
    button.hidden = isLocked;
    button.className = got ? "get got" : "get";
    button.replaceChildren(icon(got ? "check" : "download"));
    button.title = `Download${via}`;
    button.setAttribute("aria-label", `Download ${name}${via}`);
    copy.setAttribute("aria-label", `Copy link to ${name}`);
  }

  button.type = "button";
  button.addEventListener("click", async () => {
    const name = nameOf();
    button.disabled = true; // starting the app takes a moment: no double downloads
    toast("", `Sending ${name}…`, "spinner");
    const reply = await send(item);
    button.disabled = false;
    show();
    if (reply?.ok) toast("ok", `${name} sent to Grabbit.`, "check");
    else toast("error", `Could not send ${name}: ${reply?.error}`, "alert");
  });

  copy.type = "button";
  copy.className = "copy";
  copy.title = "Copy link";
  copy.append(icon("copy"));
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(item.url);
      toast("ok", "Link copied.", "check");
    } catch (error) {
      toast("error", `Could not copy the link: ${error.message}`, "alert");
    }
  });
  show();

  const actions = document.createElement("div");
  actions.className = "actions";
  actions.append(button, copy); // the Download button stays the first button of the card
  li.append(pic, info, actions);
  if (variants.length > 1) {
    const tabs = document.createElement("div");
    tabs.className = "tabs";
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", "Quality");
    variants.forEach((variant, n) => {
      const tabButton = document.createElement("button");
      tabButton.type = "button";
      tabButton.textContent = variant.itag ? `${variant.kind} ${variant.itag}` : `#${n + 1}`;
      tabButton.setAttribute("aria-pressed", String(variant === item));
      tabButton.addEventListener("click", () => {
        item = variant;
        show();
        for (const other of tabs.children) other.setAttribute("aria-pressed", String(other === tabButton));
      });
      tabs.append(tabButton);
    });
    li.append(tabs);
  }
  return li;
}

let current = [];
function render(items = []) {
  current = items;
  const shown = listed(items);
  const grouped = groups(shown);
  activeGetters = [];
  document.querySelector("#empty").hidden = shown.length > 0;
  if (sendAll) {
    sendAll.hidden = grouped.length < 2; // one video has its own button
    sendAll.textContent = grouped.length === 2 ? "Download both" : `Download all ${grouped.length}`;
  }
  playlist.textContent = shown.length ? "Whole playlist" : "Get playlist from this page";
  list.replaceChildren(...grouped.map(row));
}

document.querySelector("#empty-pic").replaceChildren(drawLeader(tones, ""));

chrome.storage.session.onChanged.addListener((changes) => {
  // segment counts change often and are not shown: don't rebuild the buttons for them
  const change = changes[key];
  const shown = (items = []) => JSON.stringify(listed(items).map((i) => [i.url, i.size]));
  if (change && shown(change.newValue) !== shown(change.oldValue)) render(change.newValue);
});
render((await chrome.storage.session.get(key))[key]);
await refreshQueueStatus();

const showButton = document.querySelector("#show-button");
const hiddenSites = settings.hiddenSites ?? [];
showButton.hidden = !hiddenSites.includes(host);
showButton.addEventListener("click", async () => {
  const { hiddenSites = [] } = await chrome.storage.local.get("hiddenSites");
  await chrome.storage.local.set({ hiddenSites: withHidden(hiddenSites, host, false) });
  showButton.hidden = true;
});

// the daily background check may already have found one; ignore it once it is installed
const { updateFound } = await chrome.storage.local.get("updateFound");
if (updateFound && newer(updateFound.version, chrome.runtime.getManifest().version)) show(updateFound);
