// The unpacked Chrome extension is loaded from the folder the app installs, and an app update
// replaces that folder: reloading picks the new files up. Firefox uses update_url instead.
import { HOST } from "./bridge.js";

const EVERY = 5 * 60_000;

function newer(candidate, current) {
  if (!/^\d+(\.\d+)*$/.test(candidate ?? "")) return false;
  return candidate.localeCompare(current, undefined, { numeric: true }) > 0;
}

export async function reloadIfOutdated(now = Date.now()) {
  if (chrome.runtime.getBrowserInfo) return; // only Firefox has it
  const { askedAt } = await chrome.storage.session.get("askedAt");
  if (askedAt !== undefined && now - askedAt < EVERY) return;
  await chrome.storage.session.set({ askedAt: now });
  const reply = await chrome.runtime.sendNativeMessage(HOST, { type: "version" }).catch(() => null);
  const installed = reply?.extension;
  if (!newer(installed, chrome.runtime.getManifest().version)) return;
  // once per version: a copy loaded from another folder stays old, and must not reload for ever
  const { reloadedFor } = await chrome.storage.local.get("reloadedFor");
  if (reloadedFor === installed) return;
  await chrome.storage.local.set({ reloadedFor: installed });
  chrome.runtime.reload();
}
