// The unpacked Chrome extension is loaded from the folder the app installs, and an app update
// replaces that folder: reloading picks the new files up. Firefox uses update_url instead.
import { HOST } from "./bridge.js";

const EVERY = 5 * 60_000;

const REPO = "/PABLO-EXT0/grabbit/";
const PAGE = `https://github.com${REPO}releases`;
const API = `https://api.github.com/repos${REPO}releases?per_page=30`;
const XPI = "grabbit-firefox.xpi";

export function newer(candidate, current) {
  if (!/^\d+(\.\d+)*$/.test(candidate ?? "")) return false;
  return candidate.localeCompare(current, undefined, { numeric: true }) > 0;
}

async function installedExtension() {
  const reply = await chrome.runtime.sendNativeMessage(HOST, { type: "version" }).catch(() => null);
  return reply?.extension;
}

/** Only links into this project's GitHub pages are ever opened. */
export function safeUrl(url) {
  try {
    const { origin, pathname } = new URL(url);
    return origin === "https://github.com" && pathname.startsWith(REPO);
  } catch {
    return false;
  }
}

export const releaseUrl = (version) => `${PAGE}/download/v${version}/${XPI}`;

async function releases() {
  const res = await fetch(API, { headers: { Accept: "application/vnd.github+json" } });
  if (!res.ok) throw new Error(`GitHub answered ${res.status}`);
  const list = await res.json();
  if (!Array.isArray(list)) throw new Error("GitHub gave an unexpected answer");
  return list
    .filter((r) => !r.draft && !r.prerelease && /^v\d+(\.\d+)*$/.test(r.tag_name))
    .map((r) => ({ version: r.tag_name.slice(1), assets: (r.assets ?? []).map((a) => a.name) }));
}

function newest(list) {
  return list.reduce((a, b) => (a && !newer(b.version, a.version) ? a : b), null);
}

/** What a press of "Check for updates" finds; nothing is changed by it. */
export async function checkForUpdate() {
  const current = chrome.runtime.getManifest().version;
  const page = (version) => `${PAGE}/tag/v${version}`;
  try {
    if (chrome.runtime.getBrowserInfo) {
      // Mozilla approves an add-on after the release: use the newest one that has it signed
      const signed = (await releases()).filter((r) => r.assets.includes(XPI) && r.assets.includes("updates.json"));
      const latest = newest(signed);
      if (!latest || !newer(latest.version, current)) return { kind: "current" };
      return { kind: "firefox", version: latest.version, url: releaseUrl(latest.version) };
    }
    const installed = await installedExtension();
    if (newer(installed, current)) {
      // a press reloads even when the automatic reload did; the next press finding the old copy
      // still loaded means it comes from another folder
      const { reloadedByHand } = await chrome.storage.local.get("reloadedByHand");
      if (reloadedByHand === installed) return { kind: "folder", version: installed, url: page(installed) };
      return { kind: "reload", version: installed };
    }
    const latest = newest(await releases());
    if (latest && newer(latest.version, current)) return { kind: "app", version: latest.version, url: page(latest.version) };
    return { kind: "current" };
  } catch (error) {
    return { kind: "error", message: error.message };
  }
}

export async function reloadNow(version) {
  await chrome.storage.local.set({ reloadedByHand: version });
  chrome.runtime.reload();
}

export async function reloadIfOutdated(now = Date.now()) {
  if (chrome.runtime.getBrowserInfo) return; // only Firefox has it
  const { askedAt } = await chrome.storage.session.get("askedAt");
  if (askedAt !== undefined && now - askedAt < EVERY) return;
  await chrome.storage.session.set({ askedAt: now });
  const installed = await installedExtension();
  if (!newer(installed, chrome.runtime.getManifest().version)) return;
  // once per version: a copy loaded from another folder stays old, and must not reload for ever
  const { reloadedFor } = await chrome.storage.local.get("reloadedFor");
  if (reloadedFor === installed) return;
  await chrome.storage.local.set({ reloadedFor: installed });
  chrome.runtime.reload();
}

/** The daily check: remember what it found and flag it on the toolbar icon; installing stays a click. */
export async function dropStaleUpdate() {
  const { updateFound } = await chrome.storage.local.get("updateFound");
  if (!updateFound || newer(updateFound.version, chrome.runtime.getManifest().version)) return;
  await chrome.storage.local.remove("updateFound");
  await chrome.action.setBadgeText({ text: "" });
}

export async function backgroundCheck() {
  const found = await checkForUpdate();
  if (found.kind === "error") return; // keep what we knew; try again tomorrow
  if (found.kind === "current") {
    await chrome.storage.local.remove("updateFound");
    return chrome.action.setBadgeText({ text: "" });
  }
  await chrome.storage.local.set({ updateFound: found });
  await chrome.action.setBadgeText({ text: "↑" });
}
