// Draws a small Download button over every visible <video>. Injected by the Android browser tab.
(function () {
  if (window.__grabbitVideoButtons) return;
  window.__grabbitVideoButtons = true;

  var MIN_W = 120;
  var MIN_H = 70;
  var entries = new Map();

  function makeEntry(video) {
    var host = document.createElement('div');
    host.style.cssText = 'position:fixed;top:0;left:0;width:0;height:0;margin:0;padding:0;' +
      'z-index:2147483647;pointer-events:none;display:none;';
    var root = host.attachShadow({ mode: 'closed' });
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = 'Download';
    btn.style.cssText = 'position:absolute;top:0;right:0;pointer-events:auto;cursor:pointer;' +
      'border:0;border-radius:16px;padding:8px 14px;font:600 13px sans-serif;' +
      'background:#d4af37;color:#000;box-shadow:0 1px 4px rgba(0,0,0,.6);';
    function tap(e) {
      e.preventDefault();
      e.stopPropagation();
    }
    btn.addEventListener('touchstart', tap, { passive: false });
    btn.addEventListener('mousedown', tap);
    btn.addEventListener('click', function (e) {
      tap(e);
      if (!e.isTrusted) return;
      try {
        window.GrabbitBridge.downloadVideo(String(video.currentSrc || ''));
      } catch (err) { /* bridge missing: nothing to do */ }
    });
    root.appendChild(btn);
    (document.body || document.documentElement).appendChild(host);
    return { host: host };
  }

  function visible(video) {
    if (!video.isConnected) return null;
    var r = video.getBoundingClientRect();
    if (r.width < MIN_W || r.height < MIN_H) return null;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= window.innerHeight || r.left >= window.innerWidth) return null;
    var cs = window.getComputedStyle(video);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return null;
    return r;
  }

  function place() {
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
      entry.host.style.left = Math.max(0, Math.min(r.right, window.innerWidth) - 8) + 'px';
      entry.host.style.top = Math.max(0, r.top) + 8 + 'px';
      entry.host.style.display = 'block';
    });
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
