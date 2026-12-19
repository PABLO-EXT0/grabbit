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

  /** {page, items:[{title, referer, variants:[{url,height}]}]} for the tapped video, or null. */
  function singlePayload(win, doc) {
    var pageUrl = String(win.location.href);
    var fv = liveFlashvars(win, doc);
    var item = fv && entryOf(fv, pageUrl, doc.title);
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
        var fv = K.parseFlashvars(html);
        var item = fv && entryOf(fv, list[i].url, list[i].title);
        if (item) {
          item.title = list[i].title || item.title;
          items.push(item);
        }
      } catch (e) { /* skip */ }
    }
    return { page: deps.pageUrl, items: items };
  }

  /** Cheap fingerprint of a KVS page (player element, kt_player( call, or KVS listing markup). window.flashvars alone is not enough. */
  function looksLikeKvs(doc) {
    try {
      if (doc.querySelector('#kt_player, [id^="kt_player"]')) return true;
      if (doc.querySelector('[data-block-id][data-action="ajax"], .list-videos')) return true;
      var list = doc.getElementsByTagName('script');
      for (var i = 0; i < list.length; i++) {
        if (!list[i].src && list[i].textContent && list[i].textContent.indexOf('kt_player(') >= 0) return true;
      }
    } catch (e) { /* not a page we can read */ }
    return false;
  }

  var api = { looksLikeKvs: looksLikeKvs, liveFlashvars: liveFlashvars, singlePayload: singlePayload, crawlListing: crawlListing };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }
  if (!K || root.__grabbitKvsPage) return;
  root.__grabbitKvsPage = api;

  // ---- UI (browser only) ----
  var doc = root.document;
  var host = null;
    var busy = false;
  var lastKey = '';

  function bridge() { return root.GrabbitBridge; }
  function report(msg) { try { bridge().report('kvs ' + msg); } catch (e) { /* none */ } }

  function send(payload) {
    if (!payload || !payload.items.length) return false;
    try {
      if (typeof bridge().downloadKvs !== 'function') return false;
      bridge().downloadKvs(JSON.stringify(payload));
      return true;
    } catch (e) {
      report('bridge error ' + e);
      return false;
    }
  }

  // The per-video overlay button calls this first: a KVS page never goes to yt-dlp.
  root.__grabbitKvsTap = function () {
    var payload = singlePayload(root, doc);
    if (!payload) return false;
    report('single tap ' + payload.items[0].variants.length + ' variants');
    return send(payload);
  };

  var BUTTONS = [
    { kind: 'video', text: 'Download video' },
    { kind: 'listing', text: 'Download all videos' }
  ];
  var buttons = {};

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
    if (kind === 'video') {
      if (!root.__grabbitKvsTap()) setText('video', 'No video found', 2000);
      else setText('video', 'Sent', 1500);
      return;
    }
    busy = true;
    try {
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
      if (send(payload)) setText('listing', 'Sent ' + payload.items.length + ' videos', 3000);
      else setText('listing', 'No videos found', 3000);
    } catch (e) {
      busy = false;
      report('crawl error ' + e);
      setText('listing', 'Failed', 3000);
    } finally {
      busy = false;
    }
  }

  /** Which buttons a page earns: the player's own video, and/or the list of videos it links to. */
  function evaluate() {
    if (busy) return;
    var key = root.location.href + '|' + doc.getElementsByTagName('script').length + '|' + doc.getElementsByTagName('a').length;
    if (key === lastKey) return;
    // Nothing else runs (no outerHTML, no regexes) unless the page looks like KVS.
    if (!looksLikeKvs(doc)) { if (host) host.style.display = 'none'; return; }
    lastKey = key;
    var video = false;
    var listing = false;
    try {
      video = !!liveFlashvars(root, doc);
      listing = K.videoLinks(doc.documentElement.outerHTML, String(root.location.href)).length >= 2;
    } catch (e) { video = false; listing = false; }
    if (!video && !listing) { if (host) host.style.display = 'none'; return; }
    if (!host) build();
    if (!host.isConnected) doc.documentElement.appendChild(host);
    buttons.video.style.display = video ? 'block' : 'none';
    buttons.listing.style.display = listing ? 'block' : 'none';
    host.style.display = 'block';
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
