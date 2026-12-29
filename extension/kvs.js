// KVS (Kernel Video Sharing) sites: pure helpers, no browser APIs.
// A classic content script (globalThis.GrabbitKVS); Node tests import this file for its side effect.
// Never solves or bypasses a bot check: it only reads pages the user's own tab can already open.
(() => {
  const VIDEO_PATH = /^(?:\/[a-z]{2})?\/videos?\/(\d+)(?:\/|$)/i;
  const LISTING_PATH =
    /^(?:\/[a-z]{2})?\/(?:onlyfans-creators|creators|models|pornstars|channels|members|users|playlists|categories|tags|sites|search)\/[^/]+/i;
  // a video page addressed by slug only (no numeric id): /videos/<slug>/ , /de/video/<slug>/
  const SLUG_PATH = /^(?:\/[a-z]{2})?\/videos?\/([^/]+)\/?$/i;
  const RESERVED_SLUG = new Set(["page", "pages", "category", "categories", "tag", "tags", "popular", "latest", "new", "newest", "top", "best", "trending", "random", "upload", "search"]);
  const PLAYER_MARKER = /<astro-island\b[^>]*OpenPlayer/i;
  const PAGE_IN_PATH = /\/page\/(\d+)\/?$/i;
  // a playlist page: /playlists/<id>/<slug>/ ; its videos are the same path with ?video=<slug>
  const PLAYLIST_PATH = /^((?:\/[a-z]{2})?\/playlists\/[^/]+\/[^/]+)\/?$/i;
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

  /** The key/value pairs of the object literal whose `{` ends at `from`. */
  function readObject(html, from) {
    const out = {};
    PAIR.lastIndex = from;
    let end = from;
    for (let m; (m = PAIR.exec(html)); end = PAIR.lastIndex) {
      if (html.slice(end, m.index).includes("}")) break;
      out[m[2]] = unescapeJs(m[4]);
    }
    return out;
  }

  const ARG = String.raw`\s*(?:'[^']*'|"[^"]*")\s*,`;
  const PLAYER_CALL = new RegExp(String.raw`kt_player\s*\(${ARG}${ARG}${ARG}${ARG}\s*([A-Za-z_$][\w$]*)\s*[,)]`);

  /**
   * The string values of the player's flashvars object, or null. The variable name is random on real
   * pages: take it from the last argument of kt_player(...), then try `flashvars`, then any object with video_url.
   */
  function parseFlashvars(html) {
    const named = (name) => {
      const re = new RegExp(String.raw`(?:^|[^\w$.])${name.replace(/\$/g, "\\$")}\s*=\s*\{`, "g");
      for (let m; (m = re.exec(html)); ) {
        const out = readObject(html, m.index + m[0].length);
        if (Object.keys(out).length) return out;
      }
      return null;
    };
    const call = PLAYER_CALL.exec(html);
    const found = (call && named(call[1])) || named("flashvars");
    if (found) return found;
    for (const m of html.matchAll(/[\w$]+\s*=\s*\{/g)) {
      const out = readObject(html, m.index + m[0].length);
      if (out.video_url) return out;
    }
    return null;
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

  /** A preview, trailer, thumbnail or sprite clip, judged by the file name (e.g. 205555_preview.mp4). Never the full video. */
  const PREVIEW = /(^|[-_.\/])(previews?|trailers?|thumbs?|thumbnails?|sprites?)([-_.\/]|$)/i;
  function isPreviewUrl(url) {
    try {
      return PREVIEW.test(decodeURIComponent(new URL(url, "https://x.invalid/").pathname));
    } catch {
      return PREVIEW.test(String(url).split("?")[0]);
    }
  }
  /** The full videos of a list: previews are dropped unless `withPreview`. */
  const fullOnly = (list, withPreview = false) => (withPreview ? list : list.filter((v) => !isPreviewUrl(v.url)));

  /** Every quality the page offers, best first: [{height, url, label}]. */
  function variants(flashvars, baseUrl = "", withPreview = false) {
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
    return fullOnly(found, withPreview).map((v, i) => ({ v, i })).sort((a, b) => b.v.height - a.v.height || a.i - b.i).map((x) => x.v);
  }


  // ---- Astro "OpenPlayer" pages (the playlist site): <astro-island component-url=".../OpenPlayer.js" props="..."> ----

  const PLAYER_COMPONENT = /OpenPlayer|VideoPlayer/i;
  const AD_HOST =
    /(^|\.)(vesexihutunujo\.com|magsrv\.com|pemsrv\.com|tsyndicate\.com|happyleafmotion\.com|medfoodsafety\.com|doubleclick\.net|exoclick\.com|juicyads\.com|trafficjunky\.net|popads\.net|adsterra\.com|video\.saawsedge\.com)$/i;
  const SECOND_LEVEL = new Set(["co", "com", "org", "net", "gov", "edu", "ac"]);

  /** Astro's serialized props: [0, v] is a value (objects hold tuples), [1, [...]] an array; others are scalars. */
  function astroValue(v) {
    if (Array.isArray(v)) {
      if (v.length === 2 && typeof v[0] === "number") {
        const [type, x] = v;
        if (type === 1 && Array.isArray(x)) return x.map(astroValue);
        if (type === 0 && x && typeof x === "object") return astroValue(x);
        return x;
      }
      return v.map(astroValue);
    }
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, astroValue(x)]));
    return v;
  }

  /** The decoded props of every OpenPlayer/VideoPlayer astro-island on the page. */
  function openPlayerProps(html) {
    const out = [];
    for (const m of String(html).matchAll(/<astro-island\b((?:[^>"']|"[^"]*"|'[^']*')*)>/gi)) {
      const a = attrs(m[1]);
      if (!PLAYER_COMPONENT.test(`${a["component-url"] ?? ""} ${a.opts ?? ""}`) || !a.props) continue;
      try {
        const props = astroValue(JSON.parse(a.props));
        if (props && typeof props === "object") out.push(props);
      } catch {}
    }
    return out;
  }

  const httpUrl = (value, baseUrl) => {
    // an empty source would resolve to the page's own address, which is no video
    if (!String(value ?? "").trim()) return "";
    try {
      const url = new URL(String(value), baseUrl || undefined);
      return /^https?:$/.test(url.protocol) && !AD_HOST.test(url.hostname) ? url.href : "";
    } catch {
      return "";
    }
  };

  /** Registrable domain, roughly: the last two host labels (three under co.uk and the like). */
  function siteOf(url) {
    try {
      const labels = new URL(url).hostname.toLowerCase().split(".");
      const n = labels.length > 2 && labels.at(-1).length === 2 && SECOND_LEVEL.has(labels.at(-2)) ? 3 : 2;
      return labels.slice(-n).join(".");
    } catch {
      return "";
    }
  }

  /** A KVS storage server's link (.../remote_control.php?file=...). */
  function isStorageUrl(url) {
    try {
      const u = new URL(url);
      return u.pathname.endsWith("/remote_control.php") && !AD_HOST.test(u.hostname);
    } catch {
      return false;
    }
  }

  /**
   * Where a /get_video/ link redirects to, if that is safe to hand the app: https, and on the page's
   * site (a storage subdomain such as st43.example.com). "" for anything else.
   */
  function redirectTarget(target, pageUrl, from = "") {
    try {
      const u = new URL(target, from || pageUrl);
      if (u.protocol !== "https:" || u.username || u.password) return "";
      const site = siteOf(pageUrl);
      // the storage server may be another domain: its remote_control.php is what the browser plays
      if (!site || (siteOf(u.href) !== site && !isStorageUrl(u.href))) return "";
      return u.href;
    } catch {
      return "";
    }
  }

  /**
   * The link behind a fresh /get_video/ URL, as the browser itself reached it (some sites refuse
   * other clients at the front door but serve the storage link they redirect to).
   *   ask(url) -> the redirect target the browser saw, or "" (throws are taken as "").
   * Returns {url, redirected}: without a usable target the original URL comes back.
   */
  async function storageLink(url, pageUrl, ask) {
    let target = "";
    try {
      target = redirectTarget(await ask(url), pageUrl, url);
    } catch {}
    return target && target !== url ? { url: target, redirected: true } : { url, redirected: false };
  }

  /** The page's own video file: same site, /get_video/ or /get_file/ or a .mp4 path, never an ad host. */
  function isMainMedia(url, pageUrl) {
    try {
      const u = new URL(url);
      if (!/^https?:$/.test(u.protocol) || AD_HOST.test(u.hostname)) return false;
      if (pageUrl && siteOf(url) !== siteOf(pageUrl)) return false;
      return /\/get_(?:video|file)\//i.test(u.pathname) || /\.mp4\/?$/i.test(u.pathname);
    } catch {
      return false;
    }
  }

  /** Same-site candidates only when there are some; otherwise nothing is dropped (the page's CDN may differ). */
  function preferSameSite(list, pageUrl) {
    if (!pageUrl) return list;
    const same = list.filter((v) => siteOf(v.url) === siteOf(pageUrl));
    return same.length ? same : list;
  }

  const byHeight = (list) => list.map((v, i) => ({ v, i })).sort((a, b) => b.v.height - a.v.height || a.i - b.i).map((x) => x.v);

  function dedupe(list) {
    const seen = new Set();
    return list.filter((v) => !seen.has(v.url) && seen.add(v.url));
  }

  /**
   * The qualities an OpenPlayer (Astro) page offers, best first: [{height, url, label}]. From props.sources,
   * else props.initialSource. Never the ad (vast) link.
   */
  function openPlayerSources(html, baseUrl = "", withPreview = false) {
    const found = [];
    for (const props of openPlayerProps(html)) {
      const add = (src, label = "") => {
        const url = httpUrl(src, baseUrl);
        if (url) found.push({ height: heightOf(label, url), url, label: String(label ?? "") });
      };
      const sources = Array.isArray(props.sources) ? props.sources : [];
      for (const s of sources) {
        if (typeof s === "string") add(s);
        else if (s && typeof s === "object") add(s.src ?? s.url, s.name ?? s.label ?? s.quality ?? "");
      }
      if (!found.length && props.initialSource) {
        const s = props.initialSource;
        if (typeof s === "string") add(s);
        else if (s && typeof s === "object") add(s.src ?? s.url, s.name ?? "");
      }
    }
    return byHeight(preferSameSite(fullOnly(dedupe(found), withPreview), baseUrl));
  }

  /** The page's live <video id=videoplayer> or <source> files: [{height, url, label}]. */
  function videoTagSources(html, baseUrl = "", withPreview = false) {
    const tags = [...String(html).matchAll(/<(video|source)\b([^>]*)>/gi)].map((m) => attrs(m[2]));
    const found = [];
    for (const a of tags.sort((x, y) => (y.id === "videoplayer") - (x.id === "videoplayer"))) {
      const url = httpUrl(a.src ?? "", baseUrl);
      if (url && (!baseUrl || isStorageUrl(url) || isMainMedia(url, baseUrl))) found.push({ height: heightOf(a.title ?? a.label ?? a.size, url), url, label: a.title ?? a.label ?? "" });
    }
    return byHeight(fullOnly(dedupe(found), withPreview));
  }

  function pageTitle(html) {
    const og = /<meta\b[^>]*\bproperty\s*=\s*["']og:title["'][^>]*>/i.exec(html);
    const t = (og && attrs(og[0]).content) || /<title[^>]*>([\s\S]*?)<\/title>/i.exec(html)?.[1];
    return t ? plain(t) : "";
  }

  /**
   * Everything the page offers for its main video: flashvars first, then OpenPlayer props, then the <video>
   * tag. Returns {variants, title, via} (variants best first, maybe empty).
   */
  function resolve(html, baseUrl = "") {
    const flash = parseFlashvars(html);
    const fv = variants(flash, baseUrl);
    if (fv.length) return { variants: fv, title: flash.video_title || pageTitle(html), via: "flashvars" };
    const op = openPlayerSources(html, baseUrl);
    if (op.length) {
      const props = openPlayerProps(html)[0] ?? {};
      const title = [props.title, props.videoTitle, props.name].find((x) => typeof x === "string" && x.trim());
      return { variants: op, title: title || pageTitle(html), via: "openplayer" };
    }
    const tag = videoTagSources(html, baseUrl);
    if (tag.length) return { variants: tag, title: pageTitle(html), via: "videotag" };
    // nothing but a preview clip: say so instead of offering it
    const onlyPreview = variants(flash, baseUrl, true).length + openPlayerSources(html, baseUrl, true).length + videoTagSources(html, baseUrl, true).length > 0;
    return { variants: [], title: pageTitle(html), via: "", onlyPreview };
  }

  /** Does the page carry a playable main video (flashvars, OpenPlayer props or a <video> file)? */
  const hasPlayer = (html, baseUrl) => resolve(html, baseUrl).variants.length > 0;

  const pathOf = (url) => {
    try {
      return new URL(url).pathname;
    } catch {
      return "";
    }
  };

  /** /playlists/<id>/<slug> of a playlist path without its optional /xx locale, lower case; else undefined. */
  const playlistKey = (pathname) => PLAYLIST_PATH.exec(pathname)?.[1].toLowerCase().replace(/^\/[a-z]{2}(?=\/playlists\/)/, "");

  /** The slug of a `?video=<slug>` playlist page address, else "". */
  function playlistVideo(url) {
    try {
      const u = new URL(url);
      return PLAYLIST_PATH.test(u.pathname) ? (u.searchParams.get("video") ?? "").trim() : "";
    } catch {
      return "";
    }
  }

  function isVideoPage(url, html) {
    if (/<astro-island\b/i.test(html) && openPlayerSources(html).length && (playlistVideo(url) || !LISTING_PATH.test(pathOf(url)))) return true;
    if (playlistVideo(url)) return /kt_player\s*\(|flashvars\s*=\s*\{/.test(html) && !!parseFlashvars(html)?.video_url;
    if (VIDEO_PATH.test(pathOf(url)) && /kt_player\s*\(|flashvars\s*=\s*\{/.test(html)) return true;
    return !LISTING_PATH.test(pathOf(url)) && /video_url\s*['"]?\s*:/.test(html) && !!parseFlashvars(html)?.video_url;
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

  const GENERIC_ALT = /^(?:image|img|thumb|thumbnail|photo|picture|preview|video|)$/i;
  const plain = (html) => decodeEntities(html.replace(/<[^>]*>/g, " ")).replace(/\s+/g, " ").trim();

  function cardTitle(a, inner, slug) {
    if (a.title?.trim()) return a.title.trim();
    const el = /<(\w+)\b[^>]*class\s*=\s*["'][^"']*(?<![A-Za-z])(?:card-)?title(?![A-Za-z])[^"']*["'][^>]*>([\s\S]*?)<\/\1>/i.exec(inner);
    const fromEl = el && plain(el[2]);
    if (fromEl) return fromEl;
    const text = plain(inner);
    if (text) return text;
    const img = /<img\b([^>]*)>/i.exec(inner);
    const alt = img && attrs(img[1]).alt?.trim();
    return alt && !GENERIC_ALT.test(alt) ? alt : slug;
  }

  /**
   * Links to single video pages, in page order, once per video id: [{id, url, title}].
   * On a /playlists/<id>/<slug>/ page, the same path with `?video=<slug>` is a video link too (id `pl:<slug>`).
   */
  function decodeURIComponentSafe(s) {
    try {
      return decodeURIComponent(s);
    } catch {
      return s;
    }
  }

  function videoLinks(html, baseUrl) {
    const seen = new Set();
    const out = [];
    let base = null;
    try {
      base = new URL(baseUrl);
    } catch {}
    const listKey = base && playlistKey(base.pathname);
    // slug-only video links (/videos/<slug>/): on a listing path or a page with a player/KVS marker, never on a video page itself
    const slugs = !!base && !SLUG_PATH.test(base.pathname) && !VIDEO_PATH.test(base.pathname) && (LISTING_PATH.test(base.pathname) || PLAYER_MARKER.test(html) || MARKERS.test(html));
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
      const slugOnly = !id && slugs && url.host === base.host ? SLUG_PATH.exec(url.pathname)?.[1] : undefined;
      if (slugOnly) {
        const slug = decodeURIComponentSafe(slugOnly).toLowerCase();
        if (RESERVED_SLUG.has(slug) || seen.has(`slug:${slug}`)) continue;
        seen.add(`slug:${slug}`);
        url.hash = "";
        out.push({ id: `slug:${slug}`, url: url.href, title: cardTitle(a, m[2], slug.replace(/[-_]+/g, " ").trim()) });
        continue;
      }
      if (!id) {
        const slug = listKey && url.host === base.host && playlistKey(url.pathname) === listKey ? playlistVideo(url.href) : "";
        if (!slug || seen.has(`pl:${slug}`)) continue;
        seen.add(`pl:${slug}`);
        const link = new URL(url.pathname, url.origin);
        link.searchParams.set("video", slug);
        out.push({ id: `pl:${slug}`, url: link.href, title: cardTitle(a, m[2], slug.replace(/[-_]+/g, " ").trim()) });
        continue;
      }
      if (seen.has(id)) continue;
      seen.add(id);
      url.hash = "";
      const title = cardTitle(a, m[2], slugTitle(url.pathname) || `video ${id}`);
      out.push({ id, url: url.href, title });
    }
    return out;
  }

  const NOT_LISTING = /^(?:\/[a-z]{2})?\/(?:login-required|login|signup|members)(?:\/|$)/i;
  const FROM_KEY = /^from(?:_\w+)?$/;
  const AJAX_KEYS = new Set(["mode", "function", "block_id"]);
  const num = (v) => (/^\d+$/.test(v) ? String(Number(v)) : v);

  /** The listing URL without any ajax paging state. */
  function listingBase(baseUrl) {
    const url = new URL(baseUrl);
    url.hash = "";
    for (const k of [...url.searchParams.keys()]) if (k === "video" || AJAX_KEYS.has(k) || FROM_KEY.test(k)) url.searchParams.delete(k);
    return url;
  }

  /** The page number of `pageUrl` (the `from*` parameter of a fragment URL), 1 for the first page. */
  function currentPage(pageUrl) {
    let page = 1;
    try {
      const inPath = PAGE_IN_PATH.exec(new URL(pageUrl).pathname)?.[1];
      if (inPath) page = Number(inPath);
      for (const [k, v] of new URL(pageUrl).searchParams) if ((FROM_KEY.test(k) || k === "page") && /^\d+$/.test(v)) page = Math.max(page, Number(v));
    } catch {}
    return page;
  }

  /** A previous/first link: the crawl only goes forward. */
  function isBack(a) {
    return /\b(?:prev|previous|first)\b/i.test(`${a.rel ?? ""} ${a.class ?? ""}`);
  }

  /**
   * URLs of further listing pages: rel=next first, then pagination links, then KVS ajax blocks.
   * `baseUrl` is the listing; `pageUrl` the page `html` came from (differs for ajax fragments).
   * Only same-site listing links and ajax pages beyond the current one are returned.
   */
  function pagers(html, baseUrl, pageUrl = baseUrl) {
    const first = [];
    const rest = [];
    const ajax = [];
    const base = new URL(baseUrl);
    const current = currentPage(pageUrl);
    const add = (list, href) => {
      if (!href || /^(?:javascript|mailto|#)/i.test(href)) return;
      try {
        const url = new URL(href, baseUrl);
        if (!/^https?:$/.test(url.protocol) || url.host !== base.host) return;
        if (NOT_LISTING.test(url.pathname) && !NOT_LISTING.test(base.pathname)) return;
        if (url.searchParams.has("video")) return; // a video of the playlist, not another page of it
        url.hash = "";
        list.push(url.href);
      } catch {}
    };
    // "Go to page N" / ?page=N links (Astro/React pagers): forward only, other params kept, the ?video= of the link dropped
    const numbered = [];
    const pageLink = (a) => {
      try {
        const n = /^\s*go to page\s+(\d+)\s*$/i.exec(a["aria-label"] ?? "")?.[1];
        const url = new URL(a.href, baseUrl);
        const q = url.searchParams.get("page");
        const num = n ? Number(n) : /^\d+$/.test(q ?? "") && !isBack(a) ? Number(q) : 0;
        if (!num || num <= current || url.host !== base.host || /^(?:javascript|mailto|#)/i.test(a.href)) return;
        if (!/^https?:$/.test(url.protocol) || (!PLAYLIST_PATH.test(url.pathname) && !n)) return;
        url.searchParams.delete("video");
        if (!PAGE_IN_PATH.test(url.pathname)) url.searchParams.set("page", String(num));
        url.hash = "";
        numbered.push([num, url.href]);
      } catch {}
    };
    const stripPage = (p) => p.replace(PAGE_IN_PATH, "/").replace(/\/+$/, "").toLowerCase();
    // plain pagers of the listing itself: ?page=N or /page/N/ on the same path
    const plainPage = (a) => {
      try {
        const url = new URL(a.href, baseUrl);
        if (url.host !== base.host || !/^https?:$/.test(url.protocol) || isBack(a) || url.searchParams.has("video")) return;
        if (stripPage(url.pathname) !== stripPage(base.pathname)) return;
        const q = url.searchParams.get("page");
        const num = Number(PAGE_IN_PATH.exec(url.pathname)?.[1] ?? (/^\d+$/.test(q ?? "") ? q : 0));
        if (!num || num <= current) return;
        url.hash = "";
        numbered.push([num, url.href]);
      } catch {}
    };
    for (const m of html.matchAll(/<(a|link)\b([^>]*)>/gi)) {
      const a = attrs(m[2]);
      if (m[1].toLowerCase() === "a" && a.href && !/^(?:javascript|mailto|#)/i.test(a.href)) plainPage(a);
      if (m[1].toLowerCase() === "a" && a.href && (/^\s*go to page\s+\d+\s*$/i.test(a["aria-label"] ?? "") || (a.href.includes("page=") && a.href.includes("video=")))) pageLink(a);
      if (/\bnext\b/i.test(a.rel ?? "")) add(first, a.href);
      else if (m[1].toLowerCase() === "a" && a["data-action"] === "ajax" && a["data-block-id"]) {
        const params = (a["data-parameters"] ?? "")
          .split(/[;+]/)
          .map((p) => p.split(":"))
          .filter(([k, ...v]) => k?.trim() && v.length)
          .map(([k, ...v]) => [k.trim(), num(v.join(":").trim())]);
        const froms = params.filter(([k, v]) => FROM_KEY.test(k) && /^\d+$/.test(v));
        if (!froms.length || froms.some(([, v]) => Number(v) <= current)) continue; // back, first, current
        const url = listingBase(baseUrl);
        url.searchParams.set("mode", "async");
        url.searchParams.set("function", "get_block");
        url.searchParams.set("block_id", a["data-block-id"]);
        for (const [k, v] of params) url.searchParams.set(k, v);
        ajax.push(url.href);
      }
    }
    for (const m of html.matchAll(/<(\w+)\b[^>]*class\s*=\s*["'][^"']*\bpagination\b[^"']*["'][^>]*>/gi)) {
      const window = html.slice(m.index, m.index + 4000);
      for (const link of window.matchAll(/<a\b([^>]*)>/gi)) {
        const a = attrs(link[1]);
        if (a["data-action"] !== "ajax" && !isBack(a)) add(rest, a.href);
      }
    }
    for (const m of html.matchAll(/<a\b([^>]*)>/gi)) {
      const a = attrs(m[1]);
      if (/\bnext\b/i.test(a.class ?? "") && a["data-action"] !== "ajax") add(rest, a.href);
    }
    numbered.sort((x, y) => x[0] - y[0]);
    return [...new Set([...first, ...numbered.map((x) => x[1]), ...rest, ...ajax])];
  }

  /** The page is a bot check, not content (never solved here). */
  function isChallenge(html, status = 200) {
    if (isVideoPage("https://x.test/videos/1/", html) || videoLinks(html, "https://x.test/").length) return false;
    const head = html.slice(0, 100000);
    if (/just a moment|cf-chl|challenge-platform|bunny[-_ ]?shield|shield-templates|checking your browser|ddos-guard/i.test(head)) return true;
    // a bare 403/429 or the word "challenge" alone is not enough: a small blocked page with a marker is
    if (![403, 429, 503].includes(status) || html.length >= 50000) return false;
    return /challenge|captcha|shield/i.test(head) || (/<noscript/i.test(html) && html.replace(/<[^>]+>/g, "").trim().length < 400);
  }

  function isListing(url, html) {
    if (/video_url\s*['"]?\s*:/.test(html) && parseFlashvars(html)?.video_url) return false; // a video page
    const links = videoLinks(html, url);
    return links.length >= 2 && (LISTING_PATH.test(pathOf(url)) || MARKERS.test(html));
  }

  /** A file name from a title, without characters file systems reject. */
  function fileName(title, fallback = "video") {
    const base = (title || fallback).replace(/[\\/:*?"<>|\x00-\x1f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 120);
    return `${base || fallback}.mp4`;
  }

  /**
   * Pacing per host: a steady gap with jitter that widens when a site pushes back (429/403, a
   * Retry-After, or a reply much slower than usual) and decays back to the base after a run of
   * good replies. Each host has its own state, so one site's block never slows another.
   *   base (ms, default 0: no extra spacing), rand() -> [0, 1) (seedable in tests), jitter (0.3).
   */
  function createPacers({ base = 0, rand = Math.random, jitter = 0.3, decayAfter = 5, maxMs = 60000, slowRatio = 4, slowMinMs = 1000, now = Date.now } = {}) {
    const hosts = new Map();
    const hostOf = (url) => {
      try {
        return new URL(url).hostname;
      } catch {
        return "";
      }
    };
    const state = (url) => {
      const h = hostOf(url);
      if (!hosts.has(h)) hosts.set(h, { gap: base, streak: 0, avg: null, n: 0, hold: 0, last: null });
      return hosts.get(h);
    };
    const jittered = (ms) => Math.max(0, Math.round(ms * (1 + jitter * (2 * rand() - 1))));
    return {
      jittered,
      gap: (url) => state(url).gap,
      /** A limit: widen the gap (at least 2 s), and keep away for Retry-After (seconds). */
      limited(url, retryAfter) {
        const s = state(url);
        s.streak = 0;
        const asked = retryAfter > 0 ? Math.min(retryAfter * 1000, maxMs) : 0;
        s.gap = Math.min(maxMs, Math.max(s.gap * 2, 2000, base, asked));
        if (retryAfter > 0) s.hold = Math.max(s.hold, Math.min(retryAfter * 1000, 300000));
      },
      /** A reply took `ms`: true if that was slow (the gap widened). Normal replies decay the gap. */
      reply(url, ms) {
        const s = state(url);
        const slow = s.avg !== null && s.n >= 3 && ms >= slowMinMs && ms > slowRatio * s.avg;
        const w = slow ? 0.1 : 0.3;
        s.avg = s.avg === null ? ms : (1 - w) * s.avg + w * ms;
        s.n++;
        if (slow) {
          s.streak = 0;
          // slowness is not a refusal: it spaces page reads a little, never more
          s.gap = Math.min(maxMs, Math.max(s.gap, base, 5000), Math.max(s.gap * 1.5, 2000, base));
        } else if (s.gap > base && ++s.streak >= decayAfter) {
          s.streak = 0;
          const excess = (s.gap - base) / 2;
          s.gap = excess < 250 ? base : base + excess;
        }
        return slow;
      },
      /**
       * Milliseconds to wait before the next request to this host: the jittered gap minus the time
       * already passed since this host's last request started, and any Retry-After.
       */
      take(url) {
        const s = state(url);
        const t = now();
        const elapsed = s.last === null ? 0 : Math.max(0, t - s.last);
        const wait = Math.max(0, jittered(s.gap) - elapsed, s.hold);
        s.hold = 0;
        s.last = t + wait;
        return wait;
      },
    };
  }

  const isLimit = (error) => Boolean(error?.rateLimited) || /\b(429|too many requests|rate.?limit)/i.test(String(error?.message ?? error ?? ""));

  /**
   * Send a list of videos to the app through a bounded pipeline. Each link is resolved just before
   * it is sent (signed links expire, and a newer one can cancel older ones), one resolve at a time
   * (the redirect capture uses the tab). The next one is resolved and sent as soon as fewer than
   * `concurrency` (default 3) jobs are active and the previously sent one has started downloading
   * (or is done). If a job fails while newer links were minted after it, the rest of the batch runs
   * one at a time. Everything with side effects is passed in, so tests can fake it.
   *   resolve(link) -> item | null (throws to skip), send(item) -> {ok, id?, error?},
   *   status(id) -> {ok, status?, downloaded?, error?}, sleep(ms), now(), stopped() -> bool,
   *   progress({index, total, title, state}).
   * An app that answers "Unknown request." to a status query is an old one: its next video is sent
   * after a fixed gap instead, one at a time.
   */
  async function runBatch(links, o) {
    const pollMs = o.pollMs ?? 2000;
    const idleMs = o.idleMs ?? 30 * 60 * 1000;
    const gapMs = o.gapMs ?? 5000;
    const now = o.now ?? Date.now;
    const pacers = o.pacers ?? createPacers({ base: o.paceMs ?? 0, rand: o.rand, now: o.now });
    const gap = () => o.sleep(pacers.jittered(gapMs));
    const out = { sent: 0, failed: 0, skipped: 0, stopped: false, legacy: false, error: "" };
    let cap = Math.max(1, Math.floor(o.concurrency ?? 3));
    const pending = links.map((link, i) => ({ i, link, attempt: 0, resolved: false }));
    const active = [];
    let seq = 0;
    let lastSent = null;
    const tell = (t, state) => o.progress?.({ index: t.i + 1, total: links.length, title: t.link.title ?? "", state });
    const finish = (t, result) => {
      if (result === "done") out.sent++;
      else if (t.resolved) out.failed++;
      else out.skipped++;
    };
    /** Resolve and send one task; it joins `active`, or is finished/queued for a retry. */
    async function start(t) {
      for (; t.attempt < 2; t.attempt++) {
        tell(t, t.attempt ? "retrying" : "resolving");
        let item = null;
        const wait = pacers.take(t.link.url);
        if (wait) await o.sleep(wait);
        const began = now();
        try {
          item = await o.resolve(t.link); // a fresh link every time
          pacers.reply(t.link.url, now() - began);
        } catch (error) {
          out.error ||= error?.message ?? "";
          if (isLimit(error)) pacers.limited(t.link.url, error.retryAfter);
        }
        if (!item) continue;
        t.resolved = true;
        tell(t, "downloading");
        const reply = await o.send(item);
        if (!reply?.ok) {
          out.error ||= reply?.error ?? "";
          continue;
        }
        if (!out.legacy && reply.id == null) out.legacy = true;
        if (out.legacy) return (await gap(), finish(t, "done"));
        t.id = reply.id;
        t.seq = ++seq;
        t.started = false;
        t.last = -1;
        t.since = now();
        t.misses = 0;
        active.push(t);
        lastSent = t;
        return;
      }
      finish(t, "failed");
    }
    /** "running", "done" or "failed" for one active job. */
    async function poll(t) {
      const r = await o.status(t.id);
      if (!r?.ok) {
        if (r?.error === "Unknown request.") return ((out.legacy = true), await gap(), "done");
        if (++t.misses >= 5) return (await gap(), "done"); // cannot tell: do not stall the rest
        return "running";
      }
      t.misses = 0;
      if (r.status === "done") return "done";
      if (["failed", "cancelled", "gone"].includes(r.status)) return ((out.error ||= r.error ?? ""), "failed");
      if (r.status === "running" && r.downloaded > 0) t.started = true;
      if (r.downloaded !== t.last) (t.last = r.downloaded, (t.since = now()));
      else if (now() - t.since > idleMs) return ((out.error ||= "The download stalled."), "failed");
      return "running";
    }
    for (;;) {
      if (o.stopped?.()) out.stopped = true;
      if (!out.stopped && pending.length && active.length < (out.legacy ? 1 : cap) && !(lastSent && active.includes(lastSent) && !lastSent.started)) {
        await start(pending.shift());
        continue;
      }
      if (!active.length) {
        if (out.stopped || !pending.length) break;
        continue;
      }
      await o.sleep(pollMs);
      for (const t of [...active]) {
        const result = await poll(t);
        if (result === "running") continue;
        active.splice(active.indexOf(t), 1);
        if (result === "done") finish(t, "done");
        else {
          // a newer link was minted after this one: it may have cancelled it, so go one at a time
          if (active.some((a) => a.seq > t.seq)) cap = 1;
          if (t.attempt < 1 && !out.stopped) (t.attempt++, pending.unshift(t));
          else finish(t, "failed");
        }
      }
    }
    return out;
  }

  /**
   * Send every video to the app right away, one resolve after another and without waiting for the
   * downloads (so the tab can be closed once this returns). The app queues them and answers
   * {ok, skipped} for a video it already has. An app that answers without a job id is an old one:
   * it gets a fixed gap after each video, as it can only take them one at a time.
   *   resolve(link) -> item | null, send(item) -> {ok, id?, skipped?, error?}, sleep(ms),
   *   stopped() -> bool, progress({index, total, title, state}).
   */
  async function sendAll(links, o) {
    const gapMs = o.gapMs ?? 5000;
    const now = o.now ?? Date.now;
    const pacers = o.pacers ?? createPacers({ base: o.paceMs ?? 0, rand: o.rand, now: o.now });
    const out = { sent: 0, skipped: 0, failed: 0, stopped: false, legacy: false, error: "" };
    for (const [i, link] of links.entries()) {
      if (o.stopped?.()) {
        out.stopped = true;
        break;
      }
      let done = false;
      for (let attempt = 0; attempt < (o.attempts ?? 4) && !done; attempt++) {
        // a failed resolve/send: a growing pause before the retry; always at least the host's own gap
        const wait = Math.max(attempt ? pacers.jittered(gapMs * attempt) : 0, i || attempt ? pacers.take(link.url) : 0);
        if (wait) await o.sleep(wait);
        o.progress?.({ index: i + 1, total: links.length, title: link.title ?? "", state: attempt ? "retrying" : "resolving" });
        let item = null;
        const began = now();
        try {
          item = await o.resolve(link); // resolved right now, just before it is sent: links expire
          pacers.reply(link.url, now() - began);
        } catch (error) {
          out.error ||= error?.message ?? "";
          if (isLimit(error)) pacers.limited(link.url, error.retryAfter);
        }
        if (!item) continue;
        const reply = await o.send(item);
        if (!reply?.ok) {
          out.error ||= reply?.error ?? "";
          if (isLimit(reply)) pacers.limited(link.url, reply.retryAfter);
          continue;
        }
        done = true;
        if (reply.skipped) out.skipped++;
        else {
          out.sent++;
          if (reply.id == null) (out.legacy = true, await o.sleep(pacers.jittered(gapMs)));
        }
      }
      if (!done) out.failed++;
    }
    return out;
  }

  /**
   * Queue every video in the app at once, as page-link jobs: no video page is read here, the
   * browser finds each file's link later, when the app is about to download it.
   *   sendMany(links) -> {ok, results: [{ok, id?, skipped?, error?}]} (one answer per link),
   *   sleep(ms), stopped() -> bool, progress({index, total, state}).
   */
  async function queueAll(links, o) {
    const size = o.chunk ?? 100;
    const gapMs = o.gapMs ?? 1000;
    const pacers = o.pacers ?? createPacers({ rand: o.rand, now: o.now });
    const out = { sent: 0, skipped: 0, failed: 0, stopped: false, legacy: false, error: "" };
    for (let from = 0; from < links.length; from += size) {
      if (o.stopped?.()) {
        out.stopped = true;
        break;
      }
      const chunk = links.slice(from, from + size);
      let results = null;
      for (let attempt = 0; attempt < (o.attempts ?? 4) && !results; attempt++) {
        if (attempt) await o.sleep(pacers.jittered(gapMs * attempt));
        const reply = await o.sendMany(chunk);
        if (reply?.ok && Array.isArray(reply.results)) results = reply.results;
        else out.error ||= reply?.error ?? "";
      }
      if (!results) {
        out.failed += chunk.length;
        continue;
      }
      for (let i = 0; i < chunk.length; i++) {
        const r = results[i];
        if (!r?.ok) (out.failed++, (out.error ||= r?.error ?? ""));
        else if (r.skipped) out.skipped++;
        else out.sent++;
      }
      o.progress?.({ index: Math.min(from + size, links.length), total: links.length, state: "queued" });
    }
    return out;
  }

  /** "Sent 90, already had 40, failed 6 (of 136): reason." */
  function summary(r, total) {
    const parts = [`sent ${r.sent}`, `already had ${r.skipped}`, `failed ${r.failed}`];
    const text = `${parts.join(", ")} (of ${total})`;
    return text[0].toUpperCase() + text.slice(1) + (r.failed && r.error ? `: ${r.error}` : "") + ".";
  }

  globalThis.GrabbitKVS = {
    sendAll,
    queueAll,
    createPacers,
    summary,
    runBatch,
    parseFlashvars,
    decodeUrl,
    variants,
    isVideoPage,
    openPlayerSources,
    videoTagSources,
    resolve,
    isPreviewUrl,
    PREVIEW_MESSAGE: "Only a preview clip found (no full video on this page).",
    hasPlayer,
    isMainMedia,
    redirectTarget,
    isStorageUrl,
    storageLink,
    isAdHost: (host) => AD_HOST.test(String(host)),
    siteOf,
    playlistVideo,
    isListing,
    isListingPath: (pathname) => LISTING_PATH.test(String(pathname)),
    videoLinks,
    pagers,
    currentPage,
    isChallenge,
    fileName,
    LIMITS: { videos: 5000, pages: 500, pauseMs: 300 },
    CHALLENGE_MESSAGE:
      "This site checks your browser first. Open the page in your browser (or GrabBit's browser on Android) and use the Download button there.",
  };
})();
