/** The add message of a KVS video (pure, so tests can run it without a browser). */

export const webUrl = (u) => {
  try {
    return /^https?:$/.test(new URL(u).protocol);
  } catch {
    return false;
  }
};

/** The last two labels of a host: a simple stand-in for the registrable domain. */
const site = (u) => new URL(u).hostname.split(".").slice(-2).join(".");

/** Whether the MP4 is served by the page's site or a subdomain of it. */
export function sameSite(url, pageUrl) {
  try {
    return site(url) === site(pageUrl);
  } catch {
    return false;
  }
}

/**
 * A KVS video: its best link, the video page as Referer and page_url.
 * Cookies are those of the MP4's own host, and only when that host belongs to the page's site.
 * (The add message carries one cookie set, so the desktop app's page re-fetch gets none of the
 * page host's cookies from here; it reads its own browser's cookies for the page.)
 */
export async function kvsItem({ url, pageUrl, title, filename }, cookiesFor, userAgent) {
  if (!webUrl(url) || !webUrl(pageUrl)) return null;
  return {
    url,
    kind: "video",
    kvs: true,
    tabTitle: String(title ?? "").slice(0, 200),
    filename: typeof filename === "string" ? filename.replace(/[\\/:*?"<>|\x00-\x1f]+/g, " ").trim().slice(0, 150) : undefined,
    pageUrl,
    userAgent,
    cookies: sameSite(url, pageUrl) ? await cookiesFor(url) : [],
  };
}
