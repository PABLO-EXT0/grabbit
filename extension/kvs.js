// KVS (Kernel Video Sharing) sites: pure helpers, no browser APIs.
// A classic content script (globalThis.GrabbitKVS); Node tests import this file for its side effect.
// Never solves or bypasses a bot check: it only reads pages the user's own tab can already open.
(() => {
  const VIDEO_PATH = /^(?:\/[a-z]{2})?\/videos?\/(\d+)(?:\/|$)/i;
  const LISTING_PATH =
    /^(?:\/[a-z]{2})?\/(?:creators|models|pornstars|channels|members|playlists|categories|tags|sites|search)\/[^/]+/i;
  const MARKERS = /data-block-id=|kt_player|\/get_file\/|KVS|Kernel Video Sharing/;
  const PAIR = /(["']?)([A-Za-z_]\w*)\1\s*:\s*(["'])((?:\\[\s\S]|(?!\3)[^\\])*)\3/g;

  function unescapeJs(s) {
    return s.replace(/\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[\s\S])/g, (_, c) => {
      if (c[0] === "u" || c[0] === "x") return String.fromCharCode(parseInt(c.slice(1), 16));
      return { n: "\n", t: "\t", r: "\r" }[c] ?? c;
    });
  }

  function decodeEntities(s) {
    return s
      .replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(+n))
      .replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)))
      .replace(/&quot;/g, '"')
      .replace(/&apos;|&#039;/g, "'")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&amp;/g, "&");
  }

  /** The string values of `var flashvars = { key: 'value', ... }`, or null. */
  function parseFlashvars(html) {
    const start = /flashvars\s*=\s*\{/.exec(html);
    if (!start) return null;
    const out = {};
    PAIR.lastIndex = start.index + start[0].length;
    let end = PAIR.lastIndex;
    for (let m; (m = PAIR.exec(html)); end = PAIR.lastIndex) {
      if (html.slice(end, m.index).includes("}")) break;
      out[m[2]] = unescapeJs(m[4]);
    }
    return Object.keys(out).length ? out : null;
  }

  function licenseToken(license) {
    const digits = license.replace(/\$/g, "");
    const values = [...digits].map(Number);
    const mod = digits.replace(/0/g, "1");
    const center = Math.floor(mod.length / 2);
    const front = BigInt(mod.slice(0, center + 1));
    const back = BigInt(mod.slice(center));
    const diff = front > back ? front - back : back - front;
    const scrambled = String(4n * diff).slice(0, center + 1);
    const token = [];
    [...scrambled].forEach((c, i) => {
      for (let off = 0; off < 4; off++) token.push((values[i + off] + Number(c)) % 10);
    });
    return token;
  }

  /** yt-dlp's _kvs_get_real_url: undo the "function/0/" scrambling of a video URL. */
  function decodeUrl(url, license) {
    const prefix = "function/0/";
    if (!url.startsWith(prefix)) return url;
    const rest = url.slice(prefix.length);
    const parsed = new URL(rest);
    const token = licenseToken(license ?? "");
    const parts = parsed.pathname.split("/");
    const H = 32;
    const h = (parts[3] ?? "").slice(0, H);
    if (h.length < H || token.length < H) return rest;
    const idx = Array.from({ length: H }, (_, i) => i);
    let acc = 0;
    for (let src = H - 1; src >= 0; src--) {
      acc += token[src];
      const dest = (src + acc) % H;
      [idx[src], idx[dest]] = [idx[dest], idx[src]];
    }
    parts[3] = idx.map((i) => h[i]).join("") + parts[3].slice(H);
    parsed.pathname = parts.join("/");
    return parsed.href;
  }

  function heightOf(text, url) {
    const t = /(\d{3,4})\s*p?/i.exec(text ?? "");
    if (t) return +t[1];
    const u = /[_-](\d{3,4})p?\.(?:mp4|webm|m4v)/i.exec(url);
    return u ? +u[1] : 0;
  }

  /** Every quality the page offers, best first: [{height, url, label}]. */
  function variants(flashvars, baseUrl = "") {
    if (!flashvars) return [];
    const found = [];
    for (const key of Object.keys(flashvars)) {
      if (!/^video_(?:alt_)?url\d*$/.test(key) || !flashvars[key]) continue;
      let url;
      try {
        url = decodeUrl(flashvars[key], flashvars.license_code);
        url = new URL(url, baseUrl || undefined).href;
      } catch {
        continue;
      }
      if (!/^https?:/i.test(url)) continue;
      const label = flashvars[`${key}_text`] ?? "";
      found.push({ height: heightOf(label, url), url, label });
    }
    return found.map((v, i) => ({ v, i })).sort((a, b) => b.v.height - a.v.height || a.i - b.i).map((x) => x.v);
  }

  const pathOf = (url) => {
    try {
      return new URL(url).pathname;
    } catch {
      return "";
    }
  };

  function isVideoPage(url, html) {
    return VIDEO_PATH.test(pathOf(url)) && /kt_player\s*\(|flashvars\s*=\s*\{/.test(html);
  }

  function attrs(tag) {
    const out = {};
    for (const m of tag.matchAll(/([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g)) {
      out[m[1].toLowerCase()] = decodeEntities(m[2] ?? m[3] ?? m[4] ?? "");
    }
    return out;
  }

  const slugTitle = (path) =>
    (path.split("/").filter(Boolean).find((p, i, a) => /^\d+$/.test(a[i - 1] ?? "")) ?? "").replace(/[-_]+/g, " ").trim();

  /** Links to single video pages, in page order, once per video id: [{id, url, title}]. */
  function videoLinks(html, baseUrl) {
    const seen = new Set();
    const out = [];
    for (const m of html.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/gi)) {
      const a = attrs(m[1]);
      if (!a.href || /^(?:javascript|mailto|#)/i.test(a.href)) continue;
      let url;
      try {
        url = new URL(a.href, baseUrl);
      } catch {
        continue;
      }
      if (!/^https?:$/.test(url.protocol)) continue;
      const id = VIDEO_PATH.exec(url.pathname)?.[1];
      if (!id || seen.has(id)) continue;
      seen.add(id);
      url.hash = "";
      const img = /<img\b([^>]*)>/i.exec(m[2]);
      const title = (a.title || (img && attrs(img[1]).alt) || slugTitle(url.pathname) || `video ${id}`).trim();
      out.push({ id, url: url.href, title });
    }
    return out;
  }

  /** URLs of further listing pages: rel=next first, then pagination links, then KVS ajax blocks. */
  function pagers(html, baseUrl) {
    const first = [];
    const rest = [];
    const ajax = [];
    const add = (list, href) => {
      if (!href || /^(?:javascript|mailto|#)/i.test(href)) return;
      try {
        const url = new URL(href, baseUrl);
        if (/^https?:$/.test(url.protocol)) {
          url.hash = "";
          list.push(url.href);
        }
      } catch {}
    };
    for (const m of html.matchAll(/<(a|link)\b([^>]*)>/gi)) {
      const a = attrs(m[2]);
      if (/\bnext\b/i.test(a.rel ?? "")) add(first, a.href);
      else if (m[1].toLowerCase() === "a" && a["data-action"] === "ajax" && a["data-block-id"]) {
        const url = new URL(baseUrl);
        const params = (a["data-parameters"] ?? "").split(/[;+]/).map((p) => p.split(":"));
        if (!params.some(([k]) => /^from/.test(k ?? ""))) continue;
        url.hash = "";
        url.searchParams.set("mode", "async");
        url.searchParams.set("function", "get_block");
        url.searchParams.set("block_id", a["data-block-id"]);
        for (const [k, ...v] of params) if (k && v.length) url.searchParams.set(k.trim(), v.join(":").trim());
        ajax.push(url.href);
      }
    }
    for (const m of html.matchAll(/<(\w+)\b[^>]*class\s*=\s*["'][^"']*\bpagination\b[^"']*["'][^>]*>/gi)) {
      const window = html.slice(m.index, m.index + 4000);
      for (const link of window.matchAll(/<a\b([^>]*)>/gi)) add(rest, attrs(link[1]).href);
    }
    for (const m of html.matchAll(/<a\b([^>]*)>/gi)) {
      const a = attrs(m[1]);
      if (/\bnext\b/i.test(a.class ?? "") && a["data-action"] !== "ajax") add(rest, a.href);
    }
    return [...new Set([...first, ...rest, ...ajax])];
  }

  /** The page is a bot check, not content (never solved here). */
  function isChallenge(html, status = 200) {
    if (isVideoPage("/videos/1/", html) || videoLinks(html, "https://x.test/").length) return false;
    if ([403, 429, 503].includes(status)) return true;
    if (/just a moment|cf-chl|challenge-platform|bunny|shield|challenge/i.test(html)) return true;
    return /<noscript/i.test(html) && html.length < 3000;
  }

  function isListing(url, html) {
    const links = videoLinks(html, url);
    return links.length >= 2 && (LISTING_PATH.test(pathOf(url)) || MARKERS.test(html));
  }

  /** A file name from a title, without characters file systems reject. */
  function fileName(title, fallback = "video") {
    const base = (title || fallback).replace(/[\\/:*?"<>|\x00-\x1f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 120);
    return `${base || fallback}.mp4`;
  }

  globalThis.GrabbitKVS = {
    parseFlashvars,
    decodeUrl,
    variants,
    isVideoPage,
    isListing,
    videoLinks,
    pagers,
    isChallenge,
    fileName,
    LIMITS: { videos: 200, pages: 100, pauseMs: 300 },
    CHALLENGE_MESSAGE:
      "This site checks your browser first. Open the page in your browser (or GrabBit's browser on Android) and use the Download button there.",
  };
})();
