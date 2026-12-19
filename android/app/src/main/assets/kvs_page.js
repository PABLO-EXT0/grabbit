// KVS (kt_player) support inside GrabBit's Android browser. Needs kvs.js (globalThis.GrabbitKVS) first.
// Reads the page the WebView already loaded: it never refetches through a bot check and never solves one.
// Single video: a "Download video" pill. Listing with 2+ videos: "Download all videos" (crawl in-page, same origin).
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

  var api = { liveFlashvars: liveFlashvars, singlePayload: singlePayload, crawlListing: crawlListing };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }
  if (!K || root.__grabbitKvsPage) return;
  root.__grabbitKvsPage = api;

  // ---- UI (browser only) ----
  var doc = root.document;
  var host = null;
  var label = null;
  var state = '';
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

  function build() {
    host = doc.createElement('div');
    host.style.cssText = 'all:initial;position:fixed;right:8px;bottom:80px;z-index:2147483647;display:none;touch-action:manipulation;';
    var shadow = host.attachShadow({ mode: 'closed' });
    var btn = doc.createElement('button');
    btn.type = 'button';
    btn.style.cssText = 'display:block;white-space:nowrap;cursor:pointer;border:0;border-radius:16px;padding:8px 14px;' +
      'font:600 13px sans-serif;background:#d4af37;color:#000;box-shadow:0 1px 4px rgba(0,0,0,.6);';
    label = btn;
    var last = 0;
    function fire(e) {
      e.stopPropagation();
      if (e.cancelable) e.preventDefault();
      var now = Date.now();
      if (now - last < 600 || busy) return;
      last = now;
      onTap();
    }
    ['pointerdown', 'touchstart', 'mousedown'].forEach(function (t) {
      btn.addEventListener(t, function (e) { e.stopPropagation(); }, { capture: true, passive: true });
    });
    ['click', 'touchend'].forEach(function (t) { btn.addEventListener(t, fire, { capture: true, passive: false }); });
    shadow.appendChild(btn);
    doc.documentElement.appendChild(host);
  }

  async function onTap() {
    if (state === 'video') {
      if (!root.__grabbitKvsTap()) setText('No video found', 2000);
      else setText('Sent', 1500);
      return;
    }
    if (state !== 'listing') return;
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
        progress: function (t) { label.textContent = t; }
      });
      if (send(payload)) setText('Sent ' + payload.items.length + ' videos', 3000);
      else setText('No videos found', 3000);
    } catch (e) {
      report('crawl error ' + e);
      setText('Failed', 3000);
    } finally {
      busy = false;
    }
  }

  function setText(text, ms) {
    label.textContent = text;
    setTimeout(function () { if (!busy) label.textContent = state === 'listing' ? 'Download all videos' : 'Download video'; }, ms);
  }

  function evaluate() {
    var key = root.location.href + '|' + doc.getElementsByTagName('script').length + '|' + doc.getElementsByTagName('a').length;
    if (busy || key === lastKey) return;
    lastKey = key;
    var next = '';
    try {
      if (liveFlashvars(root, doc)) next = 'video';
      else if (K.videoLinks(doc.documentElement.outerHTML, String(root.location.href)).length >= 2) next = 'listing';
    } catch (e) { next = ''; }
    state = next;
    if (!next) { if (host) host.style.display = 'none'; return; }
    if (!host) build();
    if (!host.isConnected) doc.documentElement.appendChild(host);
    label.textContent = next === 'listing' ? 'Download all videos' : 'Download video';
    host.style.display = 'block';
  }

  setInterval(evaluate, 1500);
  evaluate();
})(typeof globalThis !== 'undefined' ? globalThis : window);
