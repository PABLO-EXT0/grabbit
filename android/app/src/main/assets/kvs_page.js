// KVS (kt_player) support inside GrabBit's Android browser. Needs kvs.js (globalThis.GrabbitKVS) first.
// Reads the page the WebView already loaded: it never refetches through a bot check and never solves one.
// Player on the page: a "Download video" pill. 2+ video links: "Download all videos" (crawl in-page, same origin). Both can show.
(function (root) {
  'use strict';
  var K = root.GrabbitKVS;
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
    var fv = call && stringsOf(win[call[1]]);
    if (fv) return fv;
    fv = stringsOf(win.flashvars);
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
   * Crawls a listing: pages through the pagers, then reads every video page's flashvars.
   * deps: {html, pageUrl, fetchText(url) -> Promise<string>, sleep(ms), progress(text), limits}
   * Failed pages and videos are skipped.
   */
  async function crawlListing(deps) {
    var lim = deps.limits || K.LIMITS;
    var origin = new URL(deps.pageUrl).origin;
    var base = deps.pageUrl;
    var links = new Map();
    var seenPages = new Set([deps.pageUrl]);
    var queue = [];
    function absorb(html, pageUrl) {
      K.videoLinks(html, pageUrl).forEach(function (l) {
        if (links.size < lim.videos && sameOrigin(l.url, origin) && !links.has(l.id)) links.set(l.id, l);
      });
      K.pagers(html, base, pageUrl).forEach(function (u) {
        if (!seenPages.has(u) && sameOrigin(u, origin)) { seenPages.add(u); queue.push(u); }
      });
    }
    absorb(deps.html, deps.pageUrl);
    var pages = 1;
    while (queue.length && links.size < lim.videos && pages < lim.pages) {
      var next = queue.shift();
      pages++;
      deps.progress('Page ' + pages + '… ' + links.size + ' videos');
      await deps.sleep(lim.pauseMs);
      var before = links.size;
      try { absorb(await deps.fetchText(next), next); } catch (e) { continue; }
      if (links.size === before) { /* a page without news: its pagers still count once */ }
    }
    var list = Array.from(links.values()).slice(0, lim.videos);
    var items = [];
    for (var i = 0; i < list.length; i++) {
      deps.progress('Reading ' + (i + 1) + '/' + list.length);
      if (i) await deps.sleep(lim.pauseMs);
      try {
        var html = await deps.fetchText(list[i].url);
        var item = itemFromHtml(html, list[i].url, list[i].title);
        if (!item) item = mediaFromHtml(html, list[i].url, list[i].title);
        if (item) {
          item.title = list[i].title || item.title;
          items.push(item);
        }
      } catch (e) { /* skip */ }
    }
    return { page: deps.pageUrl, items: items };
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
  var LISTING_PATH = /^(?:\/[a-z]{2})?\/(?:creators|models|pornstars|channels|members|playlists|categories|tags|sites|search)\/[^/]+/i;
  var HTML_MARKERS = /data-block-id=|kt_player|\/get_file\/|KVS|Kernel Video Sharing/;

  function pathShaped(url) {
    try {
      var u = new URL(url);
      return VIDEO_PATH.test(u.pathname) || LISTING_PATH.test(u.pathname) || u.searchParams.has('video');
    } catch (e) { return false; }
  }

  /** The listing pill: 2+ video links on a KVS-shaped listing/playlist/model path, or any KVS marker. No player needed. */
  function listingEarned(html, pageUrl, markers) {
    var links = K.videoLinks(html, pageUrl);
    if (links.length < 2) return { ok: false, links: links };
    var path = '';
    try { path = new URL(pageUrl).pathname; } catch (e) { /* none */ }
    var ok = LISTING_PATH.test(path) || !!(markers && markers.length) || HTML_MARKERS.test(html);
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

  var api = { itemFromHtml: itemFromHtml, openPlayerNote: openPlayerNote, looksLikeKvs: looksLikeKvs, kvsMarkers: kvsMarkers, listingEarned: listingEarned, mediaFromHtml: mediaFromHtml, pathShaped: pathShaped, liveFlashvars: liveFlashvars, singlePayload: singlePayload, crawlListing: crawlListing };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }
  if (!K || root.__grabbitKvsPage) return;
  root.__grabbitKvsPage = api;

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

  async function onTap(kind) {
    try {
      if (kind === 'video') {
        if (!root.__grabbitKvsTap()) setText('video', 'No video found', 2000);
        else setText('video', 'Sent', 1500);
        return;
      }
      busy = true;
      var payload = await crawlListing({
        html: doc.documentElement.outerHTML,
        pageUrl: String(root.location.href),
        fetchText: async function (u) {
          var r = await root.fetch(u, { credentials: 'include' });
          var t = await r.text();
          if (!r.ok || K.isChallenge(t, r.status)) throw new Error('blocked ' + r.status);
          return t;
        },
        sleep: function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); },
        progress: function (t) { buttons.listing.textContent = t; }
      });
      busy = false;
      lastTap = 'batch: ' + payload.items.length + ' videos';
      pushState({});
      if (send(payload)) setText('listing', 'Sent ' + payload.items.length + ' videos', 3000);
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
      buttons.video.style.display = video ? 'block' : 'none';
      buttons.listing.style.display = listing ? 'block' : 'none';
      host.style.display = 'block';
    } catch (e) { fail('evaluate', e); }
  }

  // On load, two retries for late scripts, and on URL changes (SPA navigation): no fixed polling loop.
  var retries = 0;
  function recheck() { lastKey = ''; retries = 0; evaluate(); schedule(); }
  function schedule() {
    var delays = [1500, 4000];
    if (retries >= delays.length) return;
    var wait = delays[retries++] - (retries > 1 ? delays[retries - 2] : 0);
    setTimeout(function () { evaluate(); schedule(); }, wait);
  }
  ['popstate', 'hashchange'].forEach(function (t) { root.addEventListener(t, function () { setTimeout(recheck, 300); }); });
  ['pushState', 'replaceState'].forEach(function (name) {
    var orig = root.history && root.history[name];
    if (typeof orig !== 'function') return;
    root.history[name] = function () {
      var r = orig.apply(this, arguments);
      setTimeout(recheck, 300);
      return r;
    };
  });
  evaluate();
  schedule();
})(typeof globalThis !== 'undefined' ? globalThis : window);
