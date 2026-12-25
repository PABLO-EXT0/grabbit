// KVS (kt_player) support inside GrabBit's Android browser. A content script of the built-in extension; needs
// kvs.js (globalThis.GrabbitKVS) and bridge.js first. It runs beside the page, not in it: the page cannot
// see or call it, and the page's own variables and fetch are reached through wrappedJSObject and content.
// Reads the page the browser already loaded: it never refetches through a bot check and never solves one.
// Player on the page: a "Download video" pill. 2+ video links: "Download all videos" (crawl in-page, same origin). Both can show.
(function (root) {
  'use strict';
  var K = root.GrabbitKVS || globalThis.GrabbitKVS;
  var PLAYER_CALL = /kt_player\s*\(\s*(?:'[^']*'|"[^"]*")\s*,\s*(?:'[^']*'|"[^"]*")\s*,\s*(?:'[^']*'|"[^"]*")\s*,\s*(?:'[^']*'|"[^"]*")\s*,\s*([A-Za-z_$][\w$]*)\s*[,)]/;

  function scriptText(doc) {
    var out = '';
    var list = doc.getElementsByTagName('script');
    for (var i = 0; i < list.length; i++) {
      if (!list[i].src && list[i].textContent) out += list[i].textContent + '\n';
    }
    return out;
  }

  function stringsOf(obj) {
    var out = {};
    if (!obj || typeof obj !== 'object') return null;
    for (var k in obj) {
      try { if (typeof obj[k] === 'string') out[k] = obj[k]; } catch (e) { /* ignore */ }
    }
    return out.video_url ? out : null;
  }

  /** The player's flashvars of the live page: window[<kt_player arg>], window.flashvars, then the script text. */
  function liveFlashvars(win, doc) {
    var text = scriptText(doc);
    var call = PLAYER_CALL.exec(text);
    var page = win.wrappedJSObject || win; // Firefox: the page's own variables
    var fv = null;
    try { fv = call && stringsOf(page[call[1]]); } catch (e) { /* not readable */ }
    if (fv) return fv;
    try { fv = stringsOf(page.flashvars); } catch (e) { /* not readable */ }
    if (fv) return fv;
    var parsed = K.parseFlashvars(text);
    if (parsed && parsed.video_url) return parsed;
    return null;
  }

  function entryOf(fv, pageUrl, fallbackTitle) {
    var variants = K.variants(fv, pageUrl).map(function (v) { return { url: v.url, height: v.height || 0 }; });
    if (!variants.length) return null;
    return { title: String(fv.video_title || fallbackTitle || '').slice(0, 200), referer: pageUrl, variants: variants };
  }

  /** An item from page HTML: flashvars first, then OpenPlayer (Astro) props, then the <video> tag. Null when none. */
  function itemFromHtml(html, pageUrl, fallbackTitle) {
    var found = K.resolve(html, pageUrl);
    if (!found.variants.length) return null;
    var variants = found.variants.map(function (v) { return { url: v.url, height: v.height || 0 }; });
    return { title: String(found.title || fallbackTitle || '').slice(0, 200), referer: pageUrl, variants: variants, via: found.via };
  }

  /** "openplayer sources found: N (1080,720)" for the page's astro-island props. */
  function openPlayerNote(html, pageUrl) {
    var list = [];
    try { list = K.openPlayerSources(html, pageUrl); } catch (e) { /* ignore */ }
    return { count: list.length, heights: list.map(function (v) { return v.height || 0; }).slice(0, 12),
      text: 'openplayer sources found: ' + list.length + ' (' + list.map(function (v) { return v.height || 0; }).slice(0, 12).join(',') + ')' };
  }

  /** {page, items:[{title, referer, variants:[{url,height}]}]} for the tapped video, or null. */
  function singlePayload(win, doc) {
    var pageUrl = String(win.location.href);
    var fv = liveFlashvars(win, doc);
    var item = fv && entryOf(fv, pageUrl, doc.title);
    if (!item) { try { item = itemFromHtml(doc.documentElement.outerHTML, pageUrl, doc.title); } catch (e) { item = null; } }
    return item ? { page: pageUrl, items: [item] } : null;
  }

  function sameOrigin(url, origin) {
    try { return new URL(url).origin === origin; } catch (e) { return false; }
  }

  /**
   * Crawls a listing: reads ONLY listing pages (the current one plus its pagers) and collects the video
   * permalinks. It never opens a video page (a site's bot shield answers a burst of those with 403): each
   * video is resolved at download time. Stops when a page adds no new links; a failed page is retried
   * (waits in lim.retryMs) before it counts as failed.
   * deps: {html, pageUrl, fetchText(url) -> Promise<string>, sleep(ms), progress(text), limits}
   * Returns {page, items:[{title, referer, permalink:true, variants:[]}], failedPages, partial}.
   */
  async function crawlListing(deps) {
    var lim = deps.limits || K.LIMITS;
    var retryMs = lim.retryMs || [3000, 8000];
    var origin = new URL(deps.pageUrl).origin;
    var base = deps.pageUrl;
    var links = new Map();
    var seenPages = new Set([deps.pageUrl]);
    var queue = [];
    function absorb(html, pageUrl) {
      var before = links.size;
      K.videoLinks(html, pageUrl).forEach(function (l) {
        if (links.size < lim.videos && sameOrigin(l.url, origin) && !links.has(l.id)) links.set(l.id, l);
      });
      K.pagers(html, base, pageUrl).forEach(function (u) {
        if (!seenPages.has(u) && sameOrigin(u, origin)) { seenPages.add(u); queue.push(u); }
      });
      return links.size - before;
    }
    async function fetchRetry(url) {
      for (var attempt = 0; ; attempt++) {
        try { return await deps.fetchText(url); } catch (e) {
          if (attempt >= retryMs.length) return null;
          deps.progress('Page busy, retrying in ' + Math.round(retryMs[attempt] / 1000) + ' s… ' + links.size + ' videos');
          await deps.sleep(retryMs[attempt]);
        }
      }
    }
    absorb(deps.html, deps.pageUrl);
    var pages = 1;
    var failed = 0;
    var empty = 0; // pages in a row that added nothing: one can be a pager the site ignores
    while (queue.length && links.size < lim.videos && pages < lim.pages) {
      var next = queue.shift();
      pages++;
      deps.progress('Page ' + pages + '… ' + links.size + ' videos');
      await deps.sleep(lim.pauseMs);
      var html = await fetchRetry(next);
      if (html === null) { failed++; continue; }
      if (absorb(html, next)) empty = 0;
      else if (++empty >= 2) break; // two pages without news: the list is over
    }
    var items = Array.from(links.values()).slice(0, lim.videos).map(function (l) {
      return { title: String(l.title || '').slice(0, 200), referer: l.url, permalink: true, variants: [] };
    });
    return { page: deps.pageUrl, items: items, failedPages: failed, partial: failed > 0 };
  }

  /** Which KVS fingerprints the page shows (cheap: selectors, then script text). Empty = none. */
  function kvsMarkers(doc) {
    var found = [];
    try {
      if (doc.querySelector('#kt_player, [id^="kt_player"]')) found.push('#kt_player');
      if (doc.querySelector('[data-block-id][data-action="ajax"]')) found.push('data-block-id ajax');
      if (doc.querySelector('.list-videos')) found.push('.list-videos');
      if (doc.querySelector('astro-island[component-url*="OpenPlayer"], astro-island[opts*="OpenPlayer"], astro-island[component-url*="VideoPlayer"]')) found.push('astro OpenPlayer');
      var list = doc.getElementsByTagName('script');
      for (var i = 0; i < list.length; i++) {
        if (!list[i].src && list[i].textContent && list[i].textContent.indexOf('kt_player(') >= 0) { found.push('kt_player( call'); break; }
      }
    } catch (e) { /* not a page we can read */ }
    return found;
  }

  /** Cheap fingerprint of a KVS page (player element, kt_player( call, or KVS listing markup). window.flashvars alone is not enough. */
  function looksLikeKvs(doc) { return kvsMarkers(doc).length > 0; }

  // Address shapes of KVS video pages and listings; the listing pill needs one of them or a marker.
  var VIDEO_PATH = /^(?:\/[a-z]{2})?\/videos?\/\d+(?:\/|$)/i;
  // One source of truth with the extension: kvs.js owns the listing paths (onlyfans-creators, users, optional locale, ...).
  function isListingPath(pathname) { return K.isListingPath(pathname); }
  var HTML_MARKERS = /data-block-id=|kt_player|\/get_file\/|KVS|Kernel Video Sharing/;

  function pathShaped(url) {
    try {
      var u = new URL(url);
      return VIDEO_PATH.test(u.pathname) || isListingPath(u.pathname) || u.searchParams.has('video');
    } catch (e) { return false; }
  }

  /** The listing pill: 2+ video links on a KVS-shaped listing/playlist/model path, or any KVS marker. No player needed. */
  function listingEarned(html, pageUrl, markers) {
    var links = K.videoLinks(html, pageUrl);
    if (links.length < 2) return { ok: false, links: links };
    var path = '';
    try { path = new URL(pageUrl).pathname; } catch (e) { /* none */ }
    var ok = isListingPath(path) || !!(markers && markers.length) || HTML_MARKERS.test(html);
    return { ok: ok, links: links };
  }

  var PREVIEW = /(^|[-_.\/])(previews?|trailers?|thumbs?|thumbnails?|sprites?)([-_.\/]|$)/i;

  /**
   * Fallback when a video page has no readable flashvars: <video>/<source> src, .mp4 and /get_file/ URLs
   * anywhere in the HTML (also JSON-escaped), "function/0/" ones decoded with the page's license_code.
   * Previews and trailers are ignored. Returns an item like entryOf, or null.
   */
  function mediaFromHtml(html, pageUrl, fallbackTitle) {
    if (!html || typeof html !== 'string') return null;
    var text = html.replace(/\\\//g, '/');
    var lic = /license_code['"]?\s*[:=]\s*['"]([^'"]+)['"]/.exec(text);
    var license = lic ? lic[1] : '';
    var raw = [];
    var m;
    var tagRe = /<(?:video|source)\b[^>]*?\bsrc\s*=\s*["']([^"']+)["']/gi;
    while ((m = tagRe.exec(text)) && raw.length < 200) raw.push(m[1]);
    var scrambled = /function\/0\/https?:\/\/[^"'\s<>\\]+/gi;
    while ((m = scrambled.exec(text)) && raw.length < 200) raw.push(m[0]);
    text = text.replace(/function\/0\/https?:\/\/[^"'\s<>\\]+/gi, ' '); // their inner URL is not a file until decoded
    var plain = /https?:\/\/[^"'\s<>\\]*?\.mp4[^"'\s<>\\]*/gi;
    while ((m = plain.exec(text)) && raw.length < 200) raw.push(m[0]);
    var gf = /https?:\/\/[^"'\s<>\\]*\/get_file\/[^"'\s<>\\]*/gi;
    while ((m = gf.exec(text)) && raw.length < 200) raw.push(m[0]);
    var seen = {};
    var variants = [];
    raw.forEach(function (u0) {
      var u = u0.replace(/&amp;/g, '&');
      try {
        if (u.indexOf('function/0/') === 0 || u.indexOf('function/0/') > 0) {
          u = K.decodeUrl(u.slice(u.indexOf('function/0/')), license);
        }
        u = new URL(u, pageUrl).href;
      } catch (e) { return; }
      if (!/^https?:/i.test(u) || seen[u] || PREVIEW.test(u.split('?')[0])) return;
      if (!/\.(?:mp4|m4v|webm)(?:[/?#]|$)|\/get_file\//i.test(u)) return;
      seen[u] = true;
      var h = /[_-](\d{3,4})p?\.(?:mp4|webm|m4v)/i.exec(u);
      variants.push({ url: u, height: h ? +h[1] : 0 });
    });
    if (!variants.length) return null;
    // the page's own file (same site, /get_video/ /get_file/ .mp4) beats other sites; ad hosts never count
    var own = variants.filter(function (v) { return K.isMainMedia(v.url, pageUrl); });
    variants = own.length ? own : variants.filter(function (v) { try { return !K.isAdHost(new URL(v.url).hostname); } catch (e) { return false; } });
    if (!variants.length) return null;
    variants.sort(function (a, b) { return b.height - a.height; });
    return { title: String(fallbackTitle || '').slice(0, 200), referer: pageUrl, variants: variants.slice(0, 12) };
  }


  // ---- in-browser download: the media is fetched by the page's own network stack, chunk by chunk ----
  // Kotlin (InBrowserDownloader) starts it with {jobId, nonce, pageUrl, maxHeight, offset, chunk} and acks every chunk.

  /** Base64 of a Uint8Array without a giant argument list. */
  function bytesToBase64(u8) {
    var s = '';
    for (var i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, Math.min(i + 0x8000, u8.length)));
    return btoa(s);
  }

  /**
   * A copy that belongs to this script. What the page's fetch returns is the page's own object, and Firefox
   * refuses some operations on it ("Permission denied to access property 'constructor'" from subarray).
   */
  function ownBytes(data) {
    var view = new Uint8Array(data);
    var out = new Uint8Array(view.length);
    out.set(view);
    return out;
  }

  /** "bytes=A-B" for the next chunk; B is clipped to the known total. */
  function rangeHeader(offset, chunk, total) {
    var end = offset + chunk - 1;
    if (total > 0 && end > total - 1) end = total - 1;
    return 'bytes=' + offset + '-' + end;
  }

  function parseContentRange(h) {
    var m = /^bytes\s+(\d+)-(\d+)\/(\d+|\*)$/i.exec(String(h || '').trim());
    return m ? { start: +m[1], end: +m[2], total: m[3] === '*' ? -1 : +m[3] } : null;
  }

  /** Best height not above maxHeight (unknown heights count as allowed); else the smallest one. */
  function pickFresh(variants, maxHeight) {
    if (!variants || !variants.length) return null;
    var sorted = variants.slice().sort(function (a, b) { return (b.height || 0) - (a.height || 0); });
    if (!maxHeight || maxHeight <= 0) return sorted[0];
    var ok = sorted.filter(function (v) { return !v.height || v.height <= maxHeight; });
    return ok.length ? ok[0] : sorted[sorted.length - 1];
  }

  function sameSiteHost(a, b) {
    var x = String(a).split('.').slice(-2).join('.');
    var y = String(b).split('.').slice(-2).join('.');
    return x === y;
  }

  /** fetch with a deadline (the page's own signal still aborts it too). */
  async function fetchTimed(d, url, init, ms) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, ms || 25000);
    var onAbort = function () { ctl.abort(); };
    if (d.signal) { if (d.signal.aborted) ctl.abort(); else d.signal.addEventListener('abort', onAbort); }
    try {
      var opts = {};
      for (var k in init) opts[k] = init[k];
      opts.signal = ctl.signal;
      return await d.fetch(url, opts);
    } catch (e) {
      if (ctl.signal.aborted && !(d.signal && d.signal.aborted)) throw new Error('timed out after ' + Math.round((ms || 25000) / 1000) + ' s');
      throw e;
    } finally {
      clearTimeout(timer);
      if (d.signal) d.signal.removeEventListener('abort', onAbort);
    }
  }

  function stageNote(d, text) { try { if (d.bridge && d.bridge.stage) d.bridge.stage(text); } catch (e) { /* none */ } }

  /** Re-reads the video page and returns the fresh same-origin media URL (signed, short-lived). */
  async function mintFresh(d, o, res, pageHref, base) {
    res.stage = 'page';
    stageNote(d, 'fetching video page');
    var r = await fetchTimed(d, pageHref, { credentials: 'include' }, 25000);
    res.status = r.status;
    var html = await r.text();
    if (!r.ok) throw new Error('page HTTP ' + r.status);
    if (K.isChallenge(html, r.status)) throw new Error('bot check');
    stageNote(d, 'reading video page');
    var item = itemFromHtml(html, pageHref, '');
    if (!item) item = mediaFromHtml(html, pageHref, '');
    var pick = item && pickFresh(item.variants, o.maxHeight);
    if (!pick) {
      var rr = null;
      try { rr = K.resolve(html, pageHref); } catch (e) { /* ignore */ }
      throw new Error(rr && rr.onlyPreview ? 'only a preview clip found' : 'no video found on the page');
    }
    var u = new URL(pick.url, pageHref);
    if (!/^https?:$/.test(u.protocol) || u.origin !== base.origin) throw new Error('media is not same-origin');
    res.stage = 'media';
    stageNote(d, 'found video link');
    return u.href;
  }

  /** Resolve only: the fresh media link goes to bridge.resolved(url, error); nothing is downloaded. */
  async function resolveInPage(d) {
    var o = d.opts;
    var res = { ok: false, status: 0, stage: '', error: '', chunks: 0, bytes: 0 };
    try {
      var base = new URL(d.origin);
      var pageUrl = new URL(o.pageUrl);
      if (!/^https?:$/.test(pageUrl.protocol) || !sameSiteHost(pageUrl.hostname, base.hostname)) throw new Error('not on this site');
      var pageHref = base.origin + pageUrl.pathname + pageUrl.search;
      var url = await mintFresh(d, o, res, pageHref, base);
      d.bridge.resolved(url, '');
    } catch (e) {
      var msg = String(e && e.message || e).slice(0, 160);
      try { d.bridge.resolved('', res.status >= 400 ? 'HTTP ' + res.status + ': ' + msg : msg); } catch (e2) { /* bridge gone */ }
    }
  }

  /**
   * The download itself. d = {opts, fetch, origin, signal, bridge:{begin(info)->'ok'|'restart', chunk(offset,u8,total,done)->Promise, end(result)}}.
   * Same-origin only. The result {ok,status,stage,error,chunks,bytes} always goes to bridge.end.
   */
  async function downloadInPage(d) {
    var o = d.opts;
    var res = { ok: false, status: 0, stage: '', error: '', chunks: 0, bytes: 0 };
    try {
      var base = new URL(d.origin);
      var pageUrl = new URL(o.pageUrl);
      if (!/^https?:$/.test(pageUrl.protocol) || !sameSiteHost(pageUrl.hostname, base.hostname)) throw new Error('not on this site');
      var pageHref = base.origin + pageUrl.pathname + pageUrl.search;
      var mint = function () { return mintFresh(d, o, res, pageHref, base); };
      var url = await mint();
      stageNote(d, 'downloading');
      var offset = o.offset > 0 ? o.offset : 0;
      var chunk = o.chunk > 0 ? o.chunk : 2 * 1024 * 1024;
      var total = -1;
      var began = false;
      var remint = 0;
      var send = async function (off, u8, done) {
        await d.bridge.chunk(off, u8, total, done);
        res.chunks++;
        res.bytes += u8.length;
      };
      var begin = function (status, ct) {
        began = true;
        return d.bridge.begin({ url: url, status: status, total: total, offset: offset, contentType: ct || '' });
      };
      for (;;) {
        if (d.signal && d.signal.aborted) throw new Error('aborted');
        var r = await fetchTimed(d, url, { credentials: 'include', headers: { Range: rangeHeader(offset, chunk, total) } }, 60000);
        res.status = r.status;
        if (r.status === 416 && total > 0 && offset >= total) break;
        if ((r.status === 403 || r.status === 410) && offset > 0 && remint < 2) { remint++; url = await mint(); continue; }
        if (!r.ok) throw new Error('HTTP ' + r.status);
        var ct = String(r.headers.get('content-type') || '').toLowerCase();
        if (ct.indexOf('text/html') === 0) throw new Error('got a web page instead of the file');
        if (r.status === 200) {
          // The server ignored Range: stream the whole body, skipping what we already have.
          var cl = parseInt(r.headers.get('content-length'), 10);
          total = cl > 0 ? cl : -1;
          if (!began && (await begin(200, ct)) === 'restart') offset = 0;
          var skip = offset, pos = offset, parts = [], held = 0;
          var reader = r.body.getReader();
          var flush = async function (done) {
            var out = new Uint8Array(held), at = 0;
            parts.forEach(function (p) { out.set(p, at); at += p.length; });
            parts = []; held = 0;
            if (!out.length && !done) return;
            await send(pos, out, done);
            pos += out.length;
          };
          for (;;) {
            var step = await reader.read();
            if (step.done) break;
            var v = ownBytes(step.value);
            if (total > 0 && pos + held + v.length > total + skip) throw new Error('Download was cut short');
            if (skip > 0) { var cut = Math.min(skip, v.length); v = v.subarray(cut); skip -= cut; }
            if (!v.length) continue;
            parts.push(v); held += v.length;
            if (held >= chunk) await flush(false);
          }
          if (total > 0 && pos + held !== total) throw new Error('Download was cut short');
          await flush(true);
          break;
        }
        var cr = parseContentRange(r.headers.get('content-range'));
        if (!cr || cr.start !== offset) throw new Error('unexpected byte range');
        total = cr.total;
        if (!began && (await begin(206, ct)) === 'restart') { offset = 0; continue; }
        var buf = ownBytes(await r.arrayBuffer());
        if (!buf.length) throw new Error('empty answer');
        if (buf.length !== cr.end - cr.start + 1) throw new Error('Download was cut short');
        if (total > 0 && offset + buf.length > total) throw new Error('Download was cut short');
        var last = total > 0 ? offset + buf.length >= total : buf.length < chunk;
        await send(offset, buf, last);
        offset += buf.length;
        if (last) break;
      }
      res.ok = true;
    } catch (e) {
      res.error = String(e && e.message || e).slice(0, 160);
    }
    try { d.bridge.end(res); } catch (e) { /* bridge gone */ }
    return res;
  }

  var api = { downloadInPage: downloadInPage, resolveInPage: resolveInPage, fetchTimed: fetchTimed, bytesToBase64: bytesToBase64, rangeHeader: rangeHeader, parseContentRange: parseContentRange, pickFresh: pickFresh, itemFromHtml: itemFromHtml, openPlayerNote: openPlayerNote, looksLikeKvs: looksLikeKvs, kvsMarkers: kvsMarkers, listingEarned: listingEarned, mediaFromHtml: mediaFromHtml, pathShaped: pathShaped, liveFlashvars: liveFlashvars, singlePayload: singlePayload, crawlListing: crawlListing };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }
  if (!K || root.__grabbitKvsPage) return;
  root.__grabbitKvsPage = api;


  // ---- in-browser download glue (browser only) ----
  // The page's own fetch (its Referer, Origin and cookies), which some file servers insist on.
  function pageFetch() {
    var c = typeof content !== 'undefined' ? content : null;
    return c && c.fetch ? c.fetch.bind(c) : root.fetch.bind(root);
  }
  var dlJobs = {};
  var dlAcks = {};
  var dlTrig = {};
  function dlUntrigger(jobId) {
    var t = dlTrig[jobId];
    if (!t) return;
    delete dlTrig[jobId];
    try { t.el.removeAttribute('src'); t.el.load(); t.el.remove(); } catch (e) { /* none */ }
    (t.paused || []).forEach(function (m) { try { var p = m.play(); if (p && p.catch) p.catch(function () {}); } catch (e) { /* none */ } });
  }
  function newAckId() {
    var id;
    do {
      try { var a = new Uint32Array(1); root.crypto.getRandomValues(a); id = (a[0] >>> 1) || 1; }
      catch (e) { id = 1 + Math.floor(Math.random() * 0x7ffffffe); }
    } while (dlAcks[id]);
    return id;
  }
  root.__grabbitDl = {
    start: function (opts) {
      if (!opts || typeof opts.jobId !== 'number' || typeof opts.nonce !== 'string' || dlJobs[opts.jobId]) return false;
      var ctl = new AbortController();
      dlJobs[opts.jobId] = ctl;
      var b = bridge();
      downloadInPage({
        opts: opts, fetch: pageFetch(), origin: String(root.location.origin), signal: ctl.signal,
        bridge: {
          begin: function (info) { return b.dlBegin(opts.jobId, opts.nonce, info.url, info.status, info.total, info.offset, info.contentType); },
          chunk: function (off, u8, total, done) {
            return new Promise(function (resolve, reject) {
              var id = newAckId();
              var timer = setTimeout(function () { delete dlAcks[id]; reject(new Error('no ack')); }, 60000);
              dlAcks[id] = { job: opts.jobId, fn: function (ok) { clearTimeout(timer); delete dlAcks[id]; ok ? resolve() : reject(new Error('chunk refused')); } };
              try { b.dlChunk(opts.jobId, opts.nonce, off, bytesToBase64(u8), total, !!done, id); } catch (e) { reject(e); }
            });
          },
          stage: function (t) { b.dlStage(opts.jobId, opts.nonce, t); },
          end: function (r) { b.dlEnd(opts.jobId, opts.nonce, r.status, r.stage, r.error, r.chunks, r.bytes); }
        }
      }).then(function () { if (dlJobs[opts.jobId] === ctl) delete dlJobs[opts.jobId]; });
      return true;
    },
    resolve: function (opts) {
      if (!opts || typeof opts.jobId !== 'number' || typeof opts.nonce !== 'string') return false;
      var b = bridge();
      resolveInPage({
        opts: opts, fetch: pageFetch(), origin: String(root.location.origin), signal: null,
        bridge: {
          stage: function (t) { b.dlStage(opts.jobId, opts.nonce, t); },
          resolved: function (url, err) { b.dlResolved(opts.jobId, opts.nonce, url, err); }
        }
      });
      return true;
    },
    // Makes the browser itself request the signed link: a hidden muted <video preload=metadata>. The app reads
    // the redirect target (the storage host) from the WebView's request callbacks.
    trigger: function (jobId, url) {
      try {
        dlUntrigger(jobId);
        var main = doc && doc.getElementById('videoplayer');
        var paused = [];
        if (main && !main.paused) { main.pause(); paused.push(main); } // keep the page's own request out of the capture
        var v = doc.createElement('video');
        v.muted = true; v.preload = 'metadata'; v.setAttribute('playsinline', ''); v.setAttribute('aria-hidden', 'true');
        v.style.cssText = 'position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;pointer-events:none';
        v.src = url;
        (doc.body || doc.documentElement).appendChild(v);
        try { v.load(); } catch (e) { /* none */ }
        dlTrig[jobId] = { el: v, paused: paused };
        return true;
      } catch (e) { report('trigger failed ' + String(e && e.message || e).slice(0, 80)); return false; }
    },
    nudge: function (jobId, url) {
      try { pageFetch()(url, { credentials: 'include', redirect: 'manual', headers: { Range: 'bytes=0-0' } }).catch(function () { /* opaque or blocked: only the request matters */ }); } catch (e) { /* none */ }
      return true;
    },
    untrigger: function (jobId) { dlUntrigger(jobId); return true; },
    ack: function (id, ok) { var f = dlAcks[id]; if (f) f.fn(!!ok); },
    abort: function (jobId) {
      var c = dlJobs[jobId];
      if (c) { c.abort(); delete dlJobs[jobId]; }
      Object.keys(dlAcks).forEach(function (k) { var a = dlAcks[k]; if (a && a.job === jobId) a.fn(false); });
    }
  };

  // ---- UI (browser only) ----
  var doc = root.document;
  function bridge() { return root.GrabbitBridge; }
  function report(msg) { try { bridge().report('kvs ' + msg); } catch (e) { /* none */ } }

  // ---- diagnostics: path-only, no query values, no cookies ----
  var lastError = '';
  var lastTap = '';
  function pathOnly(u) {
    try { var x = new URL(u, root.location.href); return x.host + x.pathname; } catch (e) { return String(u || '').split('?')[0].slice(0, 120); }
  }
  function paramNames(u) {
    try { var out = []; new URL(u).searchParams.forEach(function (v, k) { if (out.length < 10) out.push(k); }); return out; } catch (e) { return []; }
  }
  function fail(where, e) {
    lastError = where + ': ' + String(e && e.message || e).slice(0, 160);
    report('error ' + lastError);
    pushState({});
  }
  function pushState(extra) {
    try {
      var url = String(root.location.href);
      var st = { page: pathOnly(url), paramNames: paramNames(url), error: lastError, tap: lastTap, videos: describeVideos() };
      for (var k in extra) st[k] = extra[k];
      if (typeof bridge().kvsState === 'function') bridge().kvsState(JSON.stringify(st));
    } catch (e) { /* bridge missing */ }
  }
  function describeVideos() {
    var vs = doc.getElementsByTagName('video');
    var out = { count: vs.length, first: [] };
    for (var i = 0; i < vs.length && i < 3; i++) {
      var src = String(vs[i].currentSrc || vs[i].src || '');
      var s = null;
      try { var u = new URL(src); s = { scheme: u.protocol, host: u.host, path: u.pathname.slice(0, 120) }; } catch (e) { s = { scheme: src ? src.split(':')[0] : '', host: '', path: '' }; }
      out.first.push(s);
    }
    return out;
  }
  function describeFlashvars(fv, url) {
    if (!fv) return null;
    var name = '';
    try { var c = PLAYER_CALL.exec(scriptText(doc)); name = c ? c[1] : (root.flashvars === fv ? 'flashvars' : 'text'); } catch (e) { /* ignore */ }
    var heights = [];
    try { heights = K.variants(fv, url).map(function (v) { return v.height || 0; }).slice(0, 12); } catch (e) { /* ignore */ }
    return { varName: name, keys: Object.keys(fv).slice(0, 40), heights: heights };
  }

  function send(payload) {
    if (!payload || !payload.items.length) return false;
    try {
      if (typeof bridge().downloadKvs !== 'function') return false;
      bridge().downloadKvs(JSON.stringify(payload));
      return true;
    } catch (e) {
      fail('bridge', e);
      return false;
    }
  }

  // The per-video overlay button calls this first (step a): flashvars read in the page. If it returns
  // false the app tries the tapped video's own src, then the media the WebView requested, then the page.
  root.__grabbitKvsTap = function () {
    try {
      var note = openPlayerNote(doc.documentElement.outerHTML, String(root.location.href));
      var payload = singlePayload(root, doc);
      if (!payload) { lastTap = 'a: no flashvars on page; ' + note.text; report(note.text); pushState({}); return false; }
      var via = payload.items[0].via || 'flashvars';
      lastTap = 'a: ' + via + ' ' + payload.items[0].variants.length + ' variants; ' + note.text;
      report('single tap ' + via + ' ' + payload.items[0].variants.length + ' variants; ' + note.text);
      pushState({});
      return send(payload);
    } catch (e) { fail('tap', e); return false; }
  };

  var BUTTONS = [
    { kind: 'video', text: 'Download video' },
    { kind: 'listing', text: 'Download all videos' }
  ];
  var buttons = {};
  var host = null;
  var busy = false;
  var lastKey = '';
  var hasVideo = false;

  function makeButton(def, shadow) {
    var btn = doc.createElement('button');
    btn.type = 'button';
    btn.textContent = def.text;
    btn.style.cssText = 'display:none;white-space:nowrap;cursor:pointer;border:0;border-radius:16px;padding:8px 14px;margin-top:6px;' +
      'font:600 13px sans-serif;background:#d4af37;color:#000;box-shadow:0 1px 4px rgba(0,0,0,.6);';
    var last = 0;
    function fire(e) {
      e.stopPropagation();
      if (e.cancelable) e.preventDefault();
      var now = Date.now();
      if (now - last < 600 || busy) return;
      last = now;
      onTap(def.kind);
    }
    ['pointerdown', 'touchstart', 'mousedown'].forEach(function (t) {
      btn.addEventListener(t, function (e) { e.stopPropagation(); }, { capture: true, passive: true });
    });
    ['click', 'touchend'].forEach(function (t) { btn.addEventListener(t, fire, { capture: true, passive: false }); });
    shadow.appendChild(btn);
    buttons[def.kind] = btn;
  }

  function build() {
    host = doc.createElement('div');
    host.style.cssText = 'all:initial;position:fixed;right:8px;bottom:80px;z-index:2147483647;display:none;touch-action:manipulation;';
    var shadow = host.attachShadow({ mode: 'closed' });
    var column = doc.createElement('div');
    column.style.cssText = 'display:flex;flex-direction:column;align-items:flex-end;';
    shadow.appendChild(column);
    BUTTONS.forEach(function (def) { makeButton(def, column); });
    doc.documentElement.appendChild(host);
  }

  function reset(kind) {
    var def = BUTTONS.filter(function (d) { return d.kind === kind; })[0];
    if (!busy && buttons[kind]) buttons[kind].textContent = def.text;
  }

  function setText(kind, text, ms) {
    buttons[kind].textContent = text;
    setTimeout(function () { reset(kind); }, ms);
  }

  function crawlHere(progress) {
    return crawlListing({
      html: doc.documentElement.outerHTML,
      pageUrl: String(root.location.href),
      fetchText: async function (u) {
        var r = await pageFetch()(u, { credentials: 'include' });
        var t = await r.text();
        if (!r.ok || K.isChallenge(t, r.status)) throw new Error('blocked ' + r.status);
        return t;
      },
      sleep: function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); },
      progress: progress
    });
  }

  /**
   * The app's "Choose from this playlist": the same crawl, handed back instead of queued. Asked again until it
   * answers {items,title}; null = this page has no list.
   */
  var list = null;
  root.__grabbitKvsList = function () {
    var url = String(root.location.href);
    if (!list || list.url !== url) {
      if (!listingEarned(doc.documentElement.outerHTML, url, kvsMarkers(doc)).ok) return null;
      var mine = list = { url: url, out: null };
      crawlHere(function () {}).then(function (p) {
        mine.out = JSON.stringify({ items: p.items, title: String(doc.title || '') });
      }, function (e) {
        fail('list', e);
        mine.out = JSON.stringify({ items: [] });
      });
    }
    if (!list.out) return JSON.stringify({ busy: true });
    var out = list.out;
    list = null;
    return out;
  };

  async function onTap(kind) {
    try {
      if (kind === 'video') {
        if (!root.__grabbitKvsTap()) setText('video', 'No video found', 2000);
        else setText('video', 'Sent', 1500);
        return;
      }
      busy = true;
      var payload = await crawlHere(function (t) { buttons.listing.textContent = t; });
      busy = false;
      lastTap = 'batch: ' + payload.items.length + ' videos';
      pushState({});
      var note = payload.partial ? 'Found ' + payload.items.length + ' - some pages failed' : 'Found ' + payload.items.length;
      if (send(payload)) setText('listing', note, 4000);
      else setText('listing', 'No videos found', 3000);
    } catch (e) {
      busy = false;
      fail('crawl', e);
      if (buttons.listing) setText('listing', 'Failed', 3000);
    } finally {
      busy = false;
    }
  }

  /** Which buttons a page earns: the player's own video, and/or the list of videos it links to. */
  function evaluate() {
    try {
      if (busy) return;
      var url = String(root.location.href);
      var key = url + '|' + doc.getElementsByTagName('script').length + '|' + doc.getElementsByTagName('a').length;
      if (key === lastKey) return;
      lastKey = key;
      var markers = kvsMarkers(doc);
      var state = { looksLikeKvs: markers.length > 0, markers: markers, videos: describeVideos(), pathShaped: pathShaped(url) };
      // Nothing heavier (outerHTML, regexes) runs unless a KVS marker or a KVS-shaped address says this may be one.
      if (!markers.length && !state.pathShaped) {
        state.flashvars = null;
        state.videoLinks = { count: 0, first: [] };
        state.pills = 'none (not KVS-shaped)';
        pushState(state);
        if (host) host.style.display = 'none';
        return;
      }
      var fv = null;
      try { fv = liveFlashvars(root, doc); } catch (e) { fail('flashvars', e); }
      var video = !!fv;
      var listing = false;
      var links = [];
      var html = '';
      try { html = doc.documentElement.outerHTML; } catch (e) { fail('html', e); }
      try {
        var e2 = listingEarned(html, url, markers);
        listing = e2.ok;
        links = e2.links;
      } catch (e) { fail('links', e); }
      var op = openPlayerNote(html, url);
      state.openPlayer = { count: op.count, heights: op.heights };
      if (!video) {
        try { video = !!itemFromHtml(html, url, doc.title); } catch (e) { fail('player', e); }
      }
      state.flashvars = describeFlashvars(fv, url);
      state.videoLinks = { count: links.length, first: links.slice(0, 3).map(function (l) { return pathOnly(l.url) + (l.url.indexOf('?') >= 0 ? ' ?' + paramNames(l.url).join(',') : ''); }) };
      state.pills = (video ? 'video ' : '') + (listing ? 'listing' : '') || 'none';
      pushState(state);
      if (!video && !listing) { if (host) host.style.display = 'none'; return; }
      if (!host) build();
      if (!host.isConnected) doc.documentElement.appendChild(host);
      hasVideo = video;
      buttons.video.style.display = video && !root.__grabbitOverlayShown ? 'block' : 'none';
      buttons.listing.style.display = listing ? 'block' : 'none';
      host.style.display = 'block';
    } catch (e) { fail('evaluate', e); }
  }

  // On load, two retries for late scripts, then whenever the address or the page's content changes. The page's
  // own history calls cannot be hooked from here, so the address is looked at once a second.
  var retries = 0;
  function recheck() { lastKey = ''; retries = 0; evaluate(); schedule(); }
  function schedule() {
    var delays = [1500, 4000];
    if (retries >= delays.length) return;
    var wait = delays[retries++] - (retries > 1 ? delays[retries - 2] : 0);
    setTimeout(function () { evaluate(); schedule(); }, wait);
  }
  var seenUrl = String(root.location.href);
  function moved() {
    if (String(root.location.href) === seenUrl) return;
    seenUrl = String(root.location.href);
    recheck();
  }
  // video_button.js drew (or took away) its Download button over a video.
  root.__grabbitOverlayChanged = function () {
    if (buttons.video) buttons.video.style.display = hasVideo && !root.__grabbitOverlayShown ? 'block' : 'none';
  };
  root.addEventListener('pageshow', function (e) { if (e.persisted) recheck(); });
  ['popstate', 'hashchange'].forEach(function (t) { root.addEventListener(t, function () { setTimeout(moved, 300); }); });
  setInterval(moved, 1000);
  // Cards loaded late (lazy lists, "load more"): evaluate() itself is cheap while nothing was added.
  var soon = false;
  if (root.MutationObserver) {
    new root.MutationObserver(function () {
      if (soon) return;
      soon = true;
      setTimeout(function () { soon = false; evaluate(); }, 800);
    }).observe(doc.documentElement, { childList: true, subtree: true });
  }
  evaluate();
  schedule();
})(typeof window !== 'undefined' ? window : globalThis);
