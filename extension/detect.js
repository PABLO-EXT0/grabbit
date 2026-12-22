// Pure detection logic: no browser APIs, so Node can test it.

export const MIN_SIZE = 100 * 1024;
export const MAX_ITEMS = 100;
export const MAX_REFS = 500; // per manifest, to fit in session storage

const MANIFEST_TYPES = {
  __proto__: null,
  "application/vnd.apple.mpegurl": "hls",
  "application/x-mpegurl": "hls",
  "audio/mpegurl": "hls",
  "audio/x-mpegurl": "hls",
  "application/dash+xml": "dash",
};
const EXTENSIONS = {
  __proto__: null, // ".constructor" is not a media extension
  m3u8: "hls",
  mpd: "dash",
  mp4: "video",
  webm: "video",
  mkv: "video",
  mov: "video",
  m4a: "audio",
  mp3: "audio",
};
const SEGMENT_EXTENSIONS = new Set(["ts", "m4s"]);
const SEGMENT_TYPES = new Set(["video/mp2t", "video/iso.segment"]);
// fMP4 streams may name their segments .mp4, e.g. "seg-12.mp4"
const SEGMENT_NAME = /(^|[-_.])(seg|segment|frag|fragment|chunk)[-_]?\d+[^/]*$/i;

const YT_NOISE = ["range", "rn", "rbuf"]; // vary per chunk request, not per stream

/**
 * A googlevideo.com/videoplayback response. Newer players POST one interleaved "UMP" stream
 * (SABR: no itag, no mime): {sabr: true}, to be handed to yt-dlp. Older ones GET many small
 * `range=` chunks per itag: one item per video id + itag, with the real type from `mime=`.
 */
function googlevideo(url, contentType) {
  if (contentType === "application/vnd.yt-ump") return { sabr: true };
  const mime = url.searchParams.get("mime") ?? "";
  const kind = /^(video|audio)\//.exec(mime)?.[1];
  // a live stream is one request per `sq=` segment: its manifest or the page is the way in
  if (!kind || url.searchParams.has("live") || url.searchParams.get("source") === "yt_live_broadcast") {
    return null;
  }
  YT_NOISE.forEach((name) => url.searchParams.delete(name));
  const clen = url.searchParams.get("clen");
  const size = /^\d+$/.test(clen ?? "") ? Number(clen) : null;
  if (size !== null && size < MIN_SIZE) return null;
  const itag = url.searchParams.get("itag");
  const key = `${url.searchParams.get("id")}:${itag}`;
  return { url: url.href, kind, contentType: mime, size, itag, key };
}

const FACEBOOK_HOST = /(^|\.)(fbcdn\.net|facebook\.com|fb\.watch)$/;

function isFacebookMedia(hostname, contentType, ext) {
  if (!FACEBOOK_HOST.test(hostname)) return false;
  const manifest = MANIFEST_TYPES[contentType] || ["hls", "dash"].includes(EXTENSIONS[ext]);
  return !manifest && (/^(video|audio)\//.test(contentType) || ["mp4", "webm", "m4a"].includes(ext));
}

const isManifest = (item) => item.kind === "hls" || item.kind === "dash";
const noFragment = (url) => url.split("#")[0];

function header(headers, name) {
  return headers?.find((h) => h.name.toLowerCase() === name)?.value;
}

function totalSize(details) {
  // a 206 Content-Length is only the size of the requested range
  const value =
    details.statusCode === 206
      ? header(details.responseHeaders, "content-range")?.split("/")[1]
      : header(details.responseHeaders, "content-length");
  return /^\d+$/.test(value?.trim() ?? "") ? Number(value) : null;
}

/**
 * Takes webRequest response details. Returns a media item {url, kind, contentType, size},
 * {url, segment: true} for a piece of a stream, {page: true} for media that only the page can
 * give (Facebook), or null.
 */
export function classify(details) {
  if (details.statusCode !== 200 && details.statusCode !== 206) return null;
  if (!/^https?:/i.test(details.url)) return null;
  const url = noFragment(details.url);
  const path = new URL(url).pathname;
  // KVS-style links end in a slash: ".../484231_720p.mp4/?token" names its file by the last non-empty segment
  const name = path.split("/").filter(Boolean).pop() ?? "";
  const ext = name.includes(".") ? name.slice(name.lastIndexOf(".") + 1).toLowerCase() : "";
  const contentType = (header(details.responseHeaders, "content-type") ?? "")
    .split(";")[0]
    .trim()
    .toLowerCase();
  if (contentType === "text/html") return null; // e.g. an error page at a .mp4 URL
  const parsed = new URL(url);
  if (/(^|\.)googlevideo\.com$/.test(parsed.hostname) && path === "/videoplayback") {
    return googlevideo(parsed, contentType);
  }

  // Facebook plays separate video-only and audio-only chunks: none is a whole video. Offer the page.
  if (isFacebookMedia(parsed.hostname, contentType, ext)) return { page: true };

  const manifest = MANIFEST_TYPES[contentType];
  if (!manifest && (SEGMENT_EXTENSIONS.has(ext) || SEGMENT_TYPES.has(contentType))) {
    return { url, segment: true };
  }
  // a manifest extension beats a generic type like audio/x-something or video/*
  const extManifest = ["hls", "dash"].includes(EXTENSIONS[ext]) ? EXTENSIONS[ext] : undefined;
  const kind =
    manifest ?? extManifest ?? /^(video|audio)\//.exec(contentType)?.[1] ?? EXTENSIONS[ext];
  if (!kind) return null;
  const item = { url, kind, contentType, size: totalSize(details) };
  if (isManifest(item)) return item;
  if (SEGMENT_NAME.test(name)) return { url, segment: true };
  return item.size !== null && item.size < MIN_SIZE ? null : item;
}

/** Appends an item unless its URL is already listed. Returns `items` itself if nothing changed. */
export function addItem(items, item) {
  const old = items.find((i) => i.url === item.url || (item.key && i.key === item.key));
  if (!old) return [...items, item].slice(-MAX_ITEMS);
  if (old.size !== null || item.size === null) return items;
  return items.map((i) => (i === old ? { ...old, size: item.size } : i));
}

/** Counts a segment on the manifest in the closest directory above it, if there is one. */
export function groupSegment(items, url) {
  let best;
  let length = 0;
  for (const item of items.filter(isManifest)) {
    const dir = new URL(".", item.url).href;
    if (url.startsWith(dir) && dir.length > length) [best, length] = [item, dir.length];
  }
  if (!best) return items;
  return items.map((i) => (i === best ? { ...i, segments: (i.segments ?? 0) + 1 } : i));
}

/**
 * The URLs of the files a manifest's text names: playlists, subtitles, media files.
 * shortcut: DASH templates are not expanded and redirected files not followed; such files
 * stay listed unless classify already sees them as segments.
 */
export function references(text, url, kind) {
  const found = [];
  if (kind === "hls" && text.startsWith("#EXTM3U")) {
    // a rendition report names a sibling playlist: siblings must not hide each other
    const lines = text.replace(/^#EXT-X-RENDITION-REPORT.*$/gm, "");
    for (const [, attribute, line] of lines.matchAll(/\bURI="([^"]+)"|^([^#\s].*)$/gm)) {
      found.push([attribute ?? line.trim(), url]);
    }
  } else if (kind === "dash") {
    let directory = url; // the last BaseURL that names a directory
    for (const [, raw] of text.matchAll(/<(?:\w+:)?BaseURL\b[^>]*>([^<]+)</g)) {
      const value = raw.trim().replaceAll("&amp;", "&");
      found.push([value, url], [value, directory]);
      if (value.endsWith("/") && URL.canParse(value, directory)) {
        directory = new URL(value, directory).href;
      }
    }
  }
  const refs = new Set();
  for (const [value, base] of found) {
    if (!URL.canParse(value, base)) continue;
    const ref = new URL(value, base);
    const segment = SEGMENT_EXTENSIONS.has(ref.pathname.split(".").pop().toLowerCase());
    if (/^https?:$/.test(ref.protocol) && !segment) refs.add(noFragment(ref.href));
  }
  refs.delete(url);
  return [...refs].slice(0, MAX_REFS);
}

export const MAX_REF_CHARS = 500_000; // per tab: storage.session holds every tab's list

/** Keeps the newest manifests' references within `budget` characters. A manifest that loses its
 * references only means its files are listed beside it. Returns `items` itself if nothing changed. */
export function trimRefs(items, budget = MAX_REF_CHARS) {
  let left = budget;
  let changed = false;
  const out = [...items];
  for (let i = out.length - 1; i >= 0; i--) {
    const { refs, ...rest } = out[i];
    if (!refs) continue;
    const size = refs.reduce((sum, ref) => sum + ref.length, 0);
    if (size <= left) left -= size;
    else [out[i], changed] = [rest, true];
  }
  return changed ? out : items;
}

/** What names the video on a page: tracking and time parameters don't. */
export function videoKey(url) {
  try {
    const { origin, pathname, searchParams } = new URL(url);
    const ids = ["v", "id", "vid", "video", "video_id"].map((name) => searchParams.get(name) ?? "");
    return `${origin}${pathname}?${ids.join("&")}`;
  } catch {
    return url;
  }
}

/** After a page changed its address without loading: the items of the video shown now. */
export function itemsOfPage(items, url) {
  const keep = items.filter((i) => !i.pageUrl || videoKey(i.pageUrl) === videoKey(url));
  return keep.length === items.length ? items : keep;
}

/** The items to show: all but the files another detected manifest names. */
export function listed(items) {
  const parts = new Set(items.flatMap((i) => i.refs ?? []));
  return items.filter((i) => !parts.has(i.url));
}

const AD_HOST =
  /(^|\.)(vesexihutunujo\.com|magsrv\.com|pemsrv\.com|tsyndicate\.com|happyleafmotion\.com|medfoodsafety\.com|doubleclick\.net|exoclick\.com|juicyads\.com|trafficjunky\.net|popads\.net|adsterra\.com|video\.saawsedge\.com)$/i;

/** Roughly the registrable domain: the last two host labels (three under co.uk and the like). */
function siteOf(url) {
  try {
    const labels = new URL(url).hostname.toLowerCase().split(".");
    const three = labels.length > 2 && labels.at(-1).length === 2 && ["co", "com", "org", "net", "gov", "edu", "ac"].includes(labels.at(-2));
    return labels.slice(three ? -3 : -2).join(".");
  } catch {
    return "";
  }
}

/**
 * Drops ad-network media; with a page address, a same-site video file (/get_video/, /get_file/ or .mp4) wins
 * over anything from another site, but only when one of them is a /get_video/ or /get_file/ link. Otherwise nothing else is dropped.
 */
export function mainCandidates(items, pageUrl) {
  const clean = items.filter((i) => {
    try {
      return !AD_HOST.test(new URL(i.url).hostname);
    } catch {
      return true;
    }
  });
  if (!pageUrl) return clean;
  const site = siteOf(pageUrl);
  const same = clean.filter((i) => siteOf(i.url) === site && /\/get_(?:video|file)\/|\.mp4\/?(?:[?#]|$)/i.test(i.url));
  return same.some((i) => /\/get_(?:video|file)\//i.test(i.url)) ? same : clean;
}

const PREVIEW = /(^|[-_./])(previews?|trailers?|thumbs?|thumbnails?|sprites?)([-_./]|$)/i;

/** A hover or preview clip, by its path. */
export function isPreview(url) {
  try {
    return PREVIEW.test(decodeURIComponent(new URL(url).pathname));
  } catch {
    return PREVIEW.test(String(url));
  }
}

const CLIP = 10 * 1024 * 1024;

/** The played file is clearly not what the button means: a preview, or a tiny clip beside a far bigger file. */
const isAdOrPreview = (item, top) =>
  isPreview(item.url) || (item.size != null && item.size < CLIP && top?.size >= item.size * 10);

/** The item a button on a <video> with source `src` stands for. */
export function pickItem(allItems, src, pageUrl) {
  const items = mainCandidates(allItems, pageUrl);
  const shown = listed(items);
  // A manifest's size is the playlist text, not the media, so only files compete on size.
  const sized = shown.filter((i) => !isManifest(i) && i.kind !== "page" && i.size != null);
  const biggest = (list) => list.reduce((best, i) => (!best || i.size >= best.size ? i : best), undefined); // ties: newest
  const exact = items.find((i) => i.url === noFragment(src ?? ""));
  const top = biggest(sized);
  if (exact && !isAdOrPreview(exact, top)) return exact;
  const page = items.find((i) => i.kind === "page"); // YouTube: video and audio are separate, yt-dlp merges
  if (page) return page;
  // a streaming (MSE) player: the stream it loaded last is the one on screen
  const stream = src?.startsWith("blob:") && shown.findLast((i) => isManifest(i) && !isPreview(i.url));
  if (stream) return stream;
  if (top) return top;
  return exact ?? shown.find(isManifest) ?? shown[0]; // the first manifest is usually the master playlist
}

export function fileName(url) {
  const { pathname, hostname } = new URL(url);
  const name = pathname.split("/").filter(Boolean).pop() ?? hostname;
  try {
    return decodeURIComponent(name);
  } catch {
    return name;
  }
}

export function formatSize(bytes) {
  if (bytes === null) return "unknown size";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB"];
  const power = Math.min(Math.floor(Math.log2(bytes) / 10), units.length);
  return `${(bytes / 1024 ** power).toFixed(1)} ${units[power - 1]}`;
}
