import { checkForUpdate, newer, reloadNow, safeUrl } from "./update.js";
import { DEFAULT_TAKEOVER_MB, normalizeMb, normalizeTheme, withHidden } from "./prefs.js";
import { fileName, formatSize, listed } from "./detect.js";

const list = document.querySelector("#items");
const status = document.querySelector("#status");
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const key = `tab:${tab.id}`;

const panel = document.querySelector("#settings");
const gear = document.querySelector("#settings-toggle");
gear.addEventListener("click", () => {
  panel.hidden = !panel.hidden;
  gear.setAttribute("aria-expanded", String(!panel.hidden));
});

const settings = await chrome.storage.local.get(["takeOver", "takeOverError", "takeOverMb", "theme"]);
const themeSelect = document.querySelector("#theme");
const applyTheme = (value) => {
  const theme = normalizeTheme(value);
  // no attribute = follow prefers-color-scheme (see popup.css)
  if (theme === "auto") document.documentElement?.removeAttribute?.("data-theme");
  else document.documentElement?.setAttribute?.("data-theme", theme);
  return theme;
};
themeSelect.value = applyTheme(settings.theme);
themeSelect.addEventListener("change", () => chrome.storage.local.set({ theme: applyTheme(themeSelect.value) }));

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
  if (reply?.ok) toast("ok", "Choose the videos in Grabbit.", "check");
  else toast("error", `Could not get the playlist: ${reply?.error}`, "alert");
});

document.querySelector("#version").textContent = `v${chrome.runtime.getManifest().version}`;
const update = document.querySelector("#update");
function offer(found) {
  const reload = found.kind === "reload";
  toast("ok", reload ? `Grabbit ${found.version} is installed: reload to use it.` : `Grabbit ${found.version} is available.`, "download");
  update.textContent = `${reload ? "Reload to" : "Update to"} ${found.version}`;
  action = () => {
    action = null;
    update.textContent = "Check for updates";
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
update.addEventListener("click", async () => {
  if (action) return action();
  update.disabled = true;
  toast("", "Checking for updates…", "spinner");
  const found = await checkForUpdate();
  update.disabled = false;
  show(found);
});

const ICONS = {
  download: "M8 2v8m0 0L5 7m3 3 3-3M3 13h10",
  copy: "M5.5 5.5h7v8h-7zM3.5 10.5v-8h7",
  check: "M3 8.5l3 3 7-7",
  alert: "M8 3v6m0 3v.5",
  spinner: "M8 2a6 6 0 1 0 6 6",
  video: "M2 4h8v8H2zM10 7l4-2v6l-4-2",
  audio: "M6 12V4l7-1.5v8M6 12a2 2 0 1 1-2-2M13 10.5a2 2 0 1 1-2-2",
  stream: "M2 5c4-3 8-3 12 0M4 8c2.5-2 5.5-2 8 0M6.5 11c1-.8 2-.8 3 0",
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

function badge(text) {
  const span = document.createElement("span");
  span.className = "badge";
  span.textContent = text;
  return span;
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

function row(variants) {
  let item = variants[0];
  const info = document.createElement("div");
  info.className = "info";
  const button = document.createElement("button");
  const copy = document.createElement("button");
  const kind = document.createElement("div");
  kind.className = "kind";

  function show() {
    const page = item.kind === "page";
    const name = page ? item.tabTitle : fileName(item.url);
    const type = item.kind === "hls" || item.kind === "dash" ? item.kind.toUpperCase() : item.kind;
    // a manifest's own size says nothing about the stream's
    const detail = page ? "via yt-dlp" : type === item.kind ? formatSize(item.size) : "stream";
    info.replaceChildren(line("title", item.tabTitle || name), line("meta", name));
    const badges = document.createElement("div");
    badges.className = "badges";
    badges.append(badge(type), badge(detail));
    info.append(badges);
    kind.replaceChildren(icon(page || type === "HLS" || type === "DASH" ? "stream" : item.kind === "audio" ? "audio" : "video"));
    button.replaceChildren(icon("download"), page ? "Download via yt-dlp" : "Download");
    button.setAttribute("aria-label", `Download ${name}`);
    copy.setAttribute("aria-label", `Copy link to ${name}`);
    return name;
  }
  show();

  button.type = "button";
  button.className = "primary";
  button.addEventListener("click", async () => {
    const name = item.kind === "page" ? item.tabTitle : fileName(item.url);
    button.disabled = true; // starting the app takes a moment: no double downloads
    toast("", `Sending ${name}…`, "spinner");
    let reply;
    try {
      reply = await chrome.runtime.sendMessage({ type: "download", tabId: tab.id, url: item.url });
    } catch (error) {
      reply = { ok: false, error: error.message };
    }
    button.disabled = false;
    if (reply?.ok) toast("ok", `${name} sent to Grabbit.`, "check");
    else toast("error", `Could not send ${name}: ${reply?.error}`, "alert");
  });

  copy.type = "button";
  copy.className = "icon-btn";
  copy.append(icon("copy"));
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(item.url);
      toast("ok", "Link copied.", "check");
    } catch (error) {
      toast("error", `Could not copy the link: ${error.message}`, "alert");
    }
  });

  const actions = document.createElement("div");
  actions.className = "actions";
  actions.append(button, copy);
  const li = document.createElement("li");
  li.className = item.kind === "page" ? "page" : "";
  li.append(info, actions); // the Download button stays the first button of the card
  li.prepend(kind);
  if (variants.length > 1) {
    const tabs = document.createElement("div");
    tabs.className = "tabs";
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", "Quality");
    variants.forEach((variant, index) => {
      const tabButton = document.createElement("button");
      tabButton.type = "button";
      tabButton.textContent = variant.itag ? `${variant.kind} ${variant.itag}` : `#${index + 1}`;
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

function render(items = []) {
  const shown = listed(items);
  document.querySelector("#empty").hidden = shown.length > 0;
  document.querySelector("#count").textContent = shown.length ? `${groups(shown).length} found` : "";
  list.replaceChildren(...groups(shown).map(row));
}

chrome.storage.session.onChanged.addListener((changes) => {
  // segment counts change often and are not shown: don't rebuild the buttons for them
  const change = changes[key];
  const shown = (items = []) => JSON.stringify(listed(items).map((i) => [i.url, i.size]));
  if (change && shown(change.newValue) !== shown(change.oldValue)) render(change.newValue);
});
render((await chrome.storage.session.get(key))[key]);

const showButton = document.querySelector("#show-button");
const host = /^https?:/i.test(tab.url ?? "") ? new URL(tab.url).hostname : "";
const { hiddenSites = [] } = await chrome.storage.local.get("hiddenSites");
showButton.hidden = !hiddenSites.includes(host);
showButton.addEventListener("click", async () => {
  const { hiddenSites } = await chrome.storage.local.get("hiddenSites");
  await chrome.storage.local.set({ hiddenSites: withHidden(hiddenSites, host, false) });
  showButton.hidden = true;
});

// the daily background check may already have found one; ignore it once it is installed
const { updateFound } = await chrome.storage.local.get("updateFound");
if (updateFound && newer(updateFound.version, chrome.runtime.getManifest().version)) show(updateFound);
