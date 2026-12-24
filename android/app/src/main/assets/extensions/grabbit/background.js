// Tells the app about media requests and the browser's cookies. It observes only: nothing is blocked or changed.
var port = browser.runtime.connectNative('grabbit');

browser.webRequest.onSendHeaders.addListener(
  function (details) {
    if (!grabbit.isMaybeMedia(details)) return;
    var send = function (tab) { port.postMessage(grabbit.mediaMessage(details, tab)); };
    // onSendHeaders, not onBeforeRequest: what an ad blocker stopped never gets here.
    if (details.tabId >= 0) browser.tabs.get(details.tabId).then(send, function () { send(null); });
    else send(null);
  },
  { urls: ['<all_urls>'] },
  ['requestHeaders']
);

browser.webRequest.onBeforeRedirect.addListener(
  function (details) {
    var message = grabbit.redirectMessage(details);
    if (message) port.postMessage(message);
  },
  { urls: ['<all_urls>'] }
);

function sendAllCookies() {
  browser.cookies.getAll({}).then(function (all) {
    port.postMessage({ type: 'cookies', cookies: all.map(grabbit.cookie) });
  });
}

browser.cookies.onChanged.addListener(function (change) {
  port.postMessage({ type: 'cookie', removed: change.removed, cookie: grabbit.cookie(change.cookie) });
});

// Once, after the update from the WebView browser: its sign-ins.
port.onMessage.addListener(function (message) {
  if (!message || message.type !== 'importCookies') return;
  grabbit.importCookies(browser.cookies, message.cookies || []).then(function (done) {
    port.postMessage({ type: 'cookiesImported', count: done.count, failed: done.failed });
  });
});

sendAllCookies();
