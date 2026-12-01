import { fileName, formatSize, listed } from "./detect.js";

const list = document.querySelector("#items");
const status = document.querySelector("#status");
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const key = `tab:${tab.id}`;

const toggle = document.querySelector("#take-over");
const settings = await chrome.storage.local.get(["takeOver", "takeOverError"]);
toggle.checked = Boolean(settings.takeOver);
document.querySelector("#take-over-error").textContent = settings.takeOverError ?? "";
toggle.addEventListener("change", () => {
  document.querySelector("#take-over-error").textContent = "";
  chrome.storage.local.set({ takeOver: toggle.checked, takeOverError: "" });
});

function toast(className, text) {
  status.className = className;
  status.textContent = text;
}

function line(className, text) {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = div.title = text; // page-controlled text: never innerHTML
  return div;
}

function row(item) {
  const page = item.kind === "page";
  const name = page ? item.tabTitle : fileName(item.url);
  const type = item.kind === "hls" || item.kind === "dash" ? item.kind.toUpperCase() : item.kind;
  // a manifest's own size says nothing about the stream's
  const detail = page ? "via yt-dlp" : type === item.kind ? formatSize(item.size) : "stream";
  const info = document.createElement("div");
  info.className = "info";
  info.append(
    line("title", item.tabTitle || name),
    line("meta", name),
    line("meta", `${type} · ${detail}`),
  );

  const button = document.createElement("button");
  button.type = "button";
  button.textContent = page ? "Download via yt-dlp" : "Download";
  button.setAttribute("aria-label", `Download ${name}`);
  button.addEventListener("click", async () => {
    button.disabled = true; // starting the app takes a moment: no double downloads
    toast("", `Sending ${name}…`);
    let reply;
    try {
      reply = await chrome.runtime.sendMessage({ type: "download", tabId: tab.id, url: item.url });
    } catch (error) {
      reply = { ok: false, error: error.message };
    }
    button.disabled = false;
    if (reply?.ok) toast("ok", `${name} sent to Grabbit.`);
    else toast("error", `Could not send ${name}: ${reply?.error}`);
  });

  const li = document.createElement("li");
  li.append(info, button);
  return li;
}

function render(items = []) {
  const shown = listed(items);
  document.querySelector("#empty").hidden = shown.length > 0;
  list.replaceChildren(...shown.map(row));
}

chrome.storage.session.onChanged.addListener((changes) => {
  // segment counts change often and are not shown: don't rebuild the buttons for them
  const change = changes[key];
  const shown = (items = []) => JSON.stringify(listed(items).map((i) => [i.url, i.size]));
  if (change && shown(change.newValue) !== shown(change.oldValue)) render(change.newValue);
});
render((await chrome.storage.session.get(key))[key]);
