export const HOST = "com.grabbit.host";
// the engine rejects anything else in a header value
const UNSENDABLE = /[^\x20-\x7e]/g;

/** The Referer the browser itself would send by default (strict-origin-when-cross-origin). */
function referer(pageUrl, url) {
  if (!/^https?:/i.test(pageUrl)) return "";
  const page = new URL(pageUrl);
  const target = new URL(url);
  if (page.protocol === "https:" && target.protocol === "http:") return "";
  if (page.origin !== target.origin) return `${page.origin}/`;
  page.username = page.password = page.hash = "";
  return page.href;
}

/** The web page a stream was found on, for the app to fall back on. */
function pageAddress(pageUrl) {
  if (!/^https?:/i.test(pageUrl)) return "";
  const page = new URL(pageUrl);
  page.username = page.password = page.hash = "";
  return page.href;
}

/** The native host's message: "add" for a detected item with its `cookies`, or "playlist". */
export function toMessage(item) {
  if (item.kind === "playlist") {
    // the address as shown: the part after # can name the playlist. No cookies.
    const page = new URL(item.url);
    page.username = page.password = "";
    return { type: "playlist", url: page.href };
  }
  if (item.kind === "page") {
    // nothing was detected: the app tries the page with yt-dlp, which gets no cookies
    const url = pageAddress(item.url);
    return Object.fromEntries(
      Object.entries({ type: "add", url, kind: "page", title: item.tabTitle }).filter(([, v]) => v),
    );
  }
  const stream = item.kind === "hls" || item.kind === "dash";
  // KVS: the video page is the Referer (hotlink check) and lets the app re-resolve an expired link
  const kvs = !!item.kvs;
  // a KVS storage link goes as the browser would send it, whichever button it came from
  const storage = /\/remote_control\.php$/.test(new URL(item.url).pathname);
  const message = {
    type: "add",
    url: item.url,
    kind: item.kind,
    title: item.tabTitle,
    filename: item.filename,
    referer: kvs && !storage ? pageAddress(item.pageUrl ?? "") : referer(item.pageUrl ?? "", item.url),
    dedupe: kvs && item.pageUrl ? true : undefined, // the app skips a video it already has
    takeover: item.takeover, // moved over from the browser's own downloads
    // kept beside the link, to fetch a new one when this one expires
    page_url: stream || kvs || storage ? pageAddress(item.pageUrl ?? "") : "",
    user_agent: item.userAgent?.replace(UNSENDABLE, ""),
    cookies: item.cookies
      .map((c) => (c.name ? `${c.name}=${c.value}` : c.value))
      .filter((pair) => pair.search(UNSENDABLE) < 0)
      .join("; "),
  };
  return Object.fromEntries(Object.entries(message).filter(([, value]) => value));
}

/** Hand `item` to the desktop app. Resolves to {ok: true, id} or {ok: false, error}. */
export async function sendToApp(item) {
  try {
    const reply = await chrome.runtime.sendNativeMessage(HOST, toMessage(item));
    if (reply?.ok) return reply;
    if (item.kind === "playlist" && reply?.error === "Unknown request.") {
      return { ok: false, error: "Playlists need a newer version: update the Grabbit app." };
    }
    return { ok: false, error: reply?.error || "Grabbit sent no answer." };
  } catch (error) {
    const advice = "Check that scripts/install_host.sh has been run.";
    return { ok: false, error: `Could not reach Grabbit: ${error.message} ${advice}` };
  }
}

/** The host's status query for a job the app returned an id for. */
export const statusMessage = (id) => ({ type: "status", id });

/** How a job is doing: {ok: true, status, downloaded} or {ok: false, error}. "Unknown request." means an old app. */
export async function jobStatus(id) {
  try {
    const reply = await chrome.runtime.sendNativeMessage(HOST, statusMessage(id));
    return reply?.ok ? reply : { ok: false, error: reply?.error || "Grabbit sent no answer." };
  } catch (error) {
    return { ok: false, error: error.message };
  }
}

/** What the desktop queue is doing, and whether `host` is the site it takes first. */
export const queueStatus = (host) => askApp({ type: "queue_status", host });

/** Put `host` first in the desktop queue, or take it off the priority list. */
export async function prioritizeSite(host, prioritized) {
  const reply = await askApp({ type: "prioritize_site", host, prioritized: !!prioritized });
  if (reply.error !== "Unknown request.") return reply;
  return { ok: false, error: "This needs a newer version: update the Grabbit app." };
}

/** A video page the app queues without a file link: the browser finds the link when it is needed. */
export const pageJob = ({ url, title }) => ({
  url,
  page_url: url,
  title: String(title ?? "").slice(0, 200),
  dedupe: true,
  needs_link: true,
});

/** Several video pages in one native message (one answer per page). */
export async function sendMany(items) {
  try {
    const reply = await chrome.runtime.sendNativeMessage(HOST, { type: "add_many", items });
    return reply?.ok ? reply : { ok: false, error: reply?.error || "Grabbit sent no answer." };
  } catch (error) {
    return { ok: false, error: `Could not reach Grabbit: ${error.message}` };
  }
}

/** Ask the app, without starting it unless `start`; {ok:false, error} on any failure. */
export async function askApp(message) {
  try {
    const reply = await chrome.runtime.sendNativeMessage(HOST, message);
    return reply?.ok ? reply : { ok: false, error: reply?.error || "Grabbit sent no answer." };
  } catch (error) {
    return { ok: false, error: error.message };
  }
}

/** The file's link for a waiting job, as the app wants it (Referer = the video page). */
export function linkMessage(id, item) {
  const { url, referer, user_agent, cookies } = toMessage(item);
  return Object.fromEntries(
    Object.entries({ type: "link", id, url, referer, user_agent, cookies }).filter(([, v]) => v),
  );
}
