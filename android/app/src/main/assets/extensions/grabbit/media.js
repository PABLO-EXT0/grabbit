// What the background script sends to the app. No browser APIs, so it can be tried in Node.
(function (root) {
  // A loose first pass to keep the messages few: SniffFilter in the app decides what is a video.
  var MAYBE_MEDIA = /\.(mp4|m4v|webm|mkv|mov|m3u8|mpd|flv|avi|ts|mp3|m4a)(\/?)([?#]|$)|\/get_(file|video)\//i;

  function isMaybeMedia(details) {
    return /^https?:/i.test(details.url) && (details.type === 'media' || MAYBE_MEDIA.test(details.url));
  }

  function mediaMessage(details, tab) {
    var headers = {};
    (details.requestHeaders || []).forEach(function (h) {
      if (h.value != null) headers[h.name] = h.value;
    });
    var pageUrl = (tab && tab.url) || details.documentUrl || details.originUrl || '';
    return { type: 'media', url: details.url, pageUrl: pageUrl, pageTitle: (tab && tab.title) || '', headers: headers };
  }

  // Where a request was sent on to: the app takes a player link's storage address from it.
  function redirectMessage(details) {
    var wanted = details.type === 'media' || MAYBE_MEDIA.test(details.url);
    return wanted && /^https?:/i.test(details.redirectUrl) ? { type: 'request', url: details.redirectUrl } : null;
  }

  function cookie(c) {
    return {
      name: c.name, value: c.value, domain: c.domain, path: c.path,
      secure: !!c.secure, hostOnly: !!c.hostOnly,
      expires: c.session || !c.expirationDate ? 0 : Math.floor(c.expirationDate)
    };
  }

  // One at a time, and never over a cookie that is already there: that one is newer.
  function importCookies(cookies, list) {
    var done = { count: 0, failed: 0 };
    return list.reduce(function (before, c) {
      return before.then(function () {
        return cookies.get({ url: c.url, name: c.name }).then(function (there) {
          if (there) return;
          return cookies.set(c).then(function () { done.count++; });
        }).catch(function () { done.failed++; });
      });
    }, Promise.resolve()).then(function () { return done; });
  }

  var api = { importCookies: importCookies, isMaybeMedia: isMaybeMedia, mediaMessage: mediaMessage, redirectMessage: redirectMessage, cookie: cookie };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.grabbit = api;
})(this);
