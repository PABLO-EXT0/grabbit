import { fileName, formatSize } from "./detect.js";

const list = document.querySelector("#items");
const status = document.querySelector("#status");
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const key = `tab:${tab.id}`;

function line(className, text) {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = div.title = text; // page-controlled text: never innerHTML
  return div;
}

function row(item) {
  const name = fileName(item.url);
  const type = item.kind === "hls" || item.kind === "dash" ? item.kind.toUpperCase() : item.kind;
  // a manifest's own size says nothing about the stream's
  const detail = type === item.kind ? formatSize(item.size) : "stream";
  const info = document.createElement("div");
  info.className = "info";
  info.append(
    line("title", item.tabTitle || name),
    line("meta", name),
    line("meta", `${type} · ${detail}`),
  );

  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Download";
  button.setAttribute("aria-label", `Download ${name}`);
  button.addEventListener("click", async () => {
    const reply = await chrome.runtime.sendMessage({
      type: "download",
      tabId: tab.id,
      url: item.url,
    });
    status.textContent = !reply.ok
      ? `Could not send ${name}: ${reply.error}`
      : reply.stub
        ? `${name} logged. Sending to the app is not connected yet.`
        : `${name} sent to Grabbit.`;
  });

  const li = document.createElement("li");
  li.append(info, button);
  return li;
}

function render(items = []) {
  document.querySelector("#empty").hidden = items.length > 0;
  list.replaceChildren(...items.map(row));
}

chrome.storage.session.onChanged.addListener((changes) => {
  // segment counts change often and are not shown: don't rebuild the buttons for them
  const change = changes[key];
  const shown = (items = []) => JSON.stringify(items.map((i) => [i.url, i.size]));
  if (change && shown(change.newValue) !== shown(change.oldValue)) render(change.newValue);
});
render((await chrome.storage.session.get(key))[key]);
