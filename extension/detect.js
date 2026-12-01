// Pure detection logic: no browser APIs, so Node can test it.

export const MIN_SIZE = 100 * 1024;
export const MAX_ITEMS = 100;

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
 * {url, segment: true} for a piece of a stream, or null.
 */
export function classify(details) {
  if (details.statusCode !== 200 && details.statusCode !== 206) return null;
  if (!/^https?:/i.test(details.url)) return null;
  const url = noFragment(details.url);
  const path = new URL(url).pathname;
  const name = path.slice(path.lastIndexOf("/") + 1);
  const ext = name.includes(".") ? name.slice(name.lastIndexOf(".") + 1).toLowerCase() : "";
  const contentType = (header(details.responseHeaders, "content-type") ?? "")
    .split(";")[0]
    .trim()
    .toLowerCase();
  if (contentType === "text/html") return null; // e.g. an error page at a .mp4 URL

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
  const old = items.find((i) => i.url === item.url);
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

/** The item a button on a <video> with source `src` stands for. */
export function pickItem(items, src) {
  return (
    items.find((i) => i.url === noFragment(src ?? "")) ??
    items.find(isManifest) ?? // the first manifest is usually the master playlist
    items.toSorted((a, b) => (b.size ?? 0) - (a.size ?? 0))[0]
  );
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
