// Draws a small Download button over every visible <video>. A content script of the Android browser tab.
(function () {
  if (window.__grabbitVideoButtons) return;
  window.__grabbitVideoButtons = true;

  var MIN_W = 120;
  var MIN_H = 70;
  var entries = new Map();

  function makeEntry(video) {
    var host = document.createElement('div');
    // Reset page CSS, then size to the button only: a 0x0 host with absolute children paints oddly on some GPUs.
    host.style.cssText = 'all:initial;position:fixed;top:0;left:0;width:auto;height:auto;margin:0;padding:0;' +
      'background:transparent;contain:layout paint;isolation:isolate;touch-action:manipulation;' +
      'z-index:2147483647;pointer-events:auto;display:none;';
    var root = host.attachShadow({ mode: 'closed' });
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.style.cssText = 'position:static;display:flex;align-items:center;gap:8px;white-space:nowrap;pointer-events:auto;' +
      'cursor:pointer;box-sizing:border-box;min-height:44px;margin:0;border:0;border-radius:4px;padding:0 16px 0 12px;' +
      'font:700 15px/1.2 system-ui,sans-serif;background:#14142B;color:#FFFFFF;';
    var SVG = 'http://www.w3.org/2000/svg';
    var glyph = document.createElementNS(SVG, 'svg');
    glyph.setAttribute('viewBox', '0 0 24 24');
    glyph.setAttribute('aria-hidden', 'true');
    glyph.style.cssText = 'width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2.2;' +
      'stroke-linecap:round;stroke-linejoin:round;pointer-events:none;';
    var path = document.createElementNS(SVG, 'path');
    path.setAttribute('d', 'M12 3v12m0 0-5-5m5 5 5-5M5 21h14');
    glyph.appendChild(path);
    btn.appendChild(glyph);
    btn.appendChild(document.createTextNode('Download'));
    // Pink while pressed. The app decides what happens next, so the words stay as they are.
    var calm;
    function flash() {
      btn.style.background = '#00A37A';
      btn.style.color = '#0B0B1C';
      clearTimeout(calm);
      calm = setTimeout(function () { btn.style.background = '#14142B'; btn.style.color = '#FFFFFF'; }, 900);
    }
    // preventDefault on touchstart cancels the synthesized click on Android, so the old handler never fired.
    // Fire from touchend/pointerup/click (whichever arrives first; deduped), and only stop propagation elsewhere.
    var lastFire = 0;
    function report(msg) {
      try { window.GrabbitBridge.report(String(msg)); } catch (err) { /* old bridge */ }
    }
    var VIDEO_HREF = /\/videos\/|\/reels?\/|\/share\/[vr]\/|[?&]v=\d|\/watch\/\?|\/watch\/live|fb\.watch\//;
    function permalink() {
      try {
        var n = video;
        for (var i = 0; n && i < 25; i++, n = n.parentElement) {
          if (n.tagName === 'A' && n.href) return n.href;
        }
      } catch (err) { /* ignore */ }
      return '';
    }
    // URLs that might name this video; the app picks the first one that carries a video id.
    function candidates() {
      var out = [];
      function add(u) {
        try {
          if (!u || typeof u !== 'string' || u.length > 2000 || out.length >= 60) return;
          if (out.indexOf(u) < 0) out.push(u);
        } catch (err) { /* ignore */ }
      }
      try { add(location.href); } catch (err) { /* ignore */ }
      try {
        var c = document.querySelector('link[rel="canonical"]');
        if (c) add(c.href);
        var og = document.querySelector('meta[property="og:url"]');
        if (og) add(og.getAttribute('content'));
      } catch (err) { /* ignore */ }
      try {
        var seen = 0;
        var n = video;
        for (var lvl = 0; n && lvl <= 8 && seen < 30; lvl++, n = n.parentElement) {
          if (n.tagName === 'A' && n.href && VIDEO_HREF.test(n.href)) { add(n.href); seen++; }
          var links = n.querySelectorAll ? n.querySelectorAll('a[href]') : [];
          for (var j = 0; j < links.length && j < 200 && seen < 30; j++) {
            var h = links[j].href;
            if (h && VIDEO_HREF.test(h)) { add(h); seen++; }
          }
          var attrs = n.attributes || [];
          for (var k = 0; k < attrs.length; k++) {
            var nm = attrs[k].name;
            if (/video-?id|videoid/i.test(nm) && /^\d{5,25}$/.test(attrs[k].value)) {
              add('https://www.facebook.com/watch/?v=' + attrs[k].value);
            }
          }
        }
      } catch (err) { /* ignore */ }
      try {
        var m = /[?&]v=(\d{5,25})/.exec(location.href) || /\/(?:videos|reel)\/(?:[^\/?#]+\/)?(\d{5,25})/.exec(location.href);
        if (m) add('https://www.facebook.com/watch/?v=' + m[1]);
      } catch (err) { /* ignore */ }
      return out;
    }
    // A human title: the video's aria-label, or the closest heading or labelled ancestor.
    function label() {
      try {
        var n = video;
        for (var i = 0; n && i < 10; i++, n = n.parentElement) {
          var t = n.getAttribute && (n.getAttribute('aria-label') || '');
          if (t && t.length > 3 && !/^(video|play|pause|mute|unmute|fullscreen)/i.test(t)) return t.slice(0, 200);
          var hd = n.querySelector && n.querySelector('h1,h2,h3,h4,[role="heading"]');
          if (hd && hd.textContent && hd.textContent.trim().length > 3) return hd.textContent.trim().slice(0, 200);
        }
      } catch (err) { /* ignore */ }
      return '';
    }
    function fire(e) {
      var now = Date.now();
      if (now - lastFire < 500) { report('dup ' + e.type); return; }
      lastFire = now;
      flash();
      report('tap ' + e.type + ' trusted=' + e.isTrusted);
      // A KVS page already holds its decoded video links: download those, never the page via yt-dlp.
      try { if (typeof window.__grabbitKvsTap === 'function' && window.__grabbitKvsTap()) return; } catch (errKvs) { /* fall through */ }
      try {
        var src = String(video.currentSrc || video.src || '');
        if (typeof window.GrabbitBridge.downloadVideoCandidates === 'function') {
          var list = '[]';
          try { list = JSON.stringify(candidates()); } catch (err3) { /* keep empty */ }
          window.GrabbitBridge.downloadVideoCandidates(src, permalink(), list, label());
        } else {
          window.GrabbitBridge.downloadVideoPage(src, permalink());
        }
      } catch (err) {
        report('bridge error ' + err);
        try { window.GrabbitBridge.downloadVideo(String(video.currentSrc || '')); } catch (err2) { /* none */ }
      }
    }
    function swallow(e) {
      e.stopPropagation();
      if (e.type === 'touchend' || e.type === 'click' || e.type === 'pointerup' || e.type === 'mouseup') {
        if (e.cancelable) e.preventDefault();
      }
    }
    ['pointerdown', 'pointerup', 'touchstart', 'touchend', 'mousedown', 'mouseup', 'click'].forEach(function (type) {
      var opts = { capture: true, passive: false };
      [btn, host].forEach(function (t) {
        t.addEventListener(type, function (e) {
          swallow(e);
          if (type === 'touchend' || type === 'click' || type === 'pointerup') fire(e);
        }, opts);
      });
    });
    root.appendChild(btn);
    document.documentElement.appendChild(host);
    return { host: host };
  }

  function visible(video) {
    if (!video.isConnected || window.__grabbitVideoButtonsOff) return null;
    var r = video.getBoundingClientRect();
    if (r.width < MIN_W || r.height < MIN_H) return null;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= window.innerHeight || r.left >= window.innerWidth) return null;
    var cs = window.getComputedStyle(video);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return null;
    // Unloaded, paused players are placeholders; a button there is noise.
    if (!(video.currentSrc || video.src) && video.paused) return null;
    // A video filling the screen (theatre mode) leaves no room for a button without covering the page.
    var vw = Math.min(r.right, window.innerWidth) - Math.max(r.left, 0);
    var vh = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
    if (vw * vh > 0.9 * window.innerWidth * window.innerHeight) return null;
    return r;
  }

  function place() {
    var shown = false;
    entries.forEach(function (entry, video) {
      if (!video.isConnected) {
        entry.host.remove();
        entries.delete(video);
        return;
      }
      var r = visible(video);
      if (!r) {
        entry.host.style.display = 'none';
        return;
      }
      if (!entry.host.isConnected) document.documentElement.appendChild(entry.host);
      shown = true;
      entry.host.style.display = 'block';
      var w = entry.host.offsetWidth || 90;
      var h = entry.host.offsetHeight || 34;
      // Inside the video's top-right corner, inset 8px, then clamped into the viewport.
      var x = Math.min(r.right, window.innerWidth) - 8 - w;
      var y = Math.max(r.top, 0) + 8;
      x = Math.max(0, Math.min(x, window.innerWidth - w));
      y = Math.max(0, Math.min(y, window.innerHeight - h));
      entry.host.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
    });
    if (shown !== !!window.__grabbitOverlayShown) {
      window.__grabbitOverlayShown = shown;
      if (window.__grabbitOverlayChanged) window.__grabbitOverlayChanged();
    }
  }

  function scan() {
    var videos = document.querySelectorAll('video');
    for (var i = 0; i < videos.length; i++) {
      if (!entries.has(videos[i])) entries.set(videos[i], makeEntry(videos[i]));
    }
    place();
  }

  var pending = false;
  function scanSoon() {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; scan(); }, 200);
  }

  new MutationObserver(scanSoon).observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener('scroll', place, true);
  window.addEventListener('resize', place);
  setInterval(scan, 700);
  scan();
})();
