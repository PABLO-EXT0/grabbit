// What kvs_page.js and video_button.js call, and what the app asks of the page. All of it lives in the content
// script's own world: the page cannot see or call it.
(function () {
  function send(message) {
    browser.runtime.sendNativeMessage('grabbit', message).catch(function () { /* the app is gone */ });
  }
  // The "Video buttons" switch in the browser menu.
  browser.runtime.sendNativeMessage('grabbit', { type: 'hello' }).then(function (answer) {
    if (answer && answer.videoButtons === false) window.__grabbitVideoButtonsOff = true;
  }, function () {});

  // A connection to the app for this page, so the app can ask things of it (the in-browser download).
  var port = null;
  var asked = {}; // the page's own questions to the app (dlBegin) waiting for an answer
  var nextAsk = 1;

  function post(message) {
    if (!port) throw new Error('no connection to the app');
    port.postMessage(message);
  }

  /** The app's commands. Only these names run; kvs_page.js defines what they do. */
  function run(fn, args) {
    var dl = window.__grabbitDl;
    if (fn === 'ready') return !!dl;
    if (fn === 'userAgent') return navigator.userAgent;
    if (fn === 'page') { // enough to tell a browser check or a sign-in from a page
      return JSON.stringify({
        html: document.documentElement.outerHTML.slice(0, 60000),
        password: !!document.querySelector('input[type=password]'),
        video: !!document.querySelector('video')
      });
    }
    if (fn === 'single') {
      var api = window.__grabbitKvsPage;
      var found = api && api.singlePayload(window, document);
      return found ? JSON.stringify(found) : null;
    }
    if (fn === 'list') return window.__grabbitKvsList ? window.__grabbitKvsList() : null;
    if (['resolve', 'start', 'trigger', 'nudge', 'untrigger', 'abort', 'ack'].indexOf(fn) < 0 || !dl) return null;
    var out = dl[fn].apply(dl, args);
    return out === undefined ? null : out;
  }

  function onMessage(message) {
    if (!message) return;
    if (message.type === 'cmd') {
      var value = null;
      try { value = run(message.fn, message.args || []); } catch (e) { /* answered with null */ }
      try { post({ type: 'answer', id: message.id, value: value }); } catch (e) { /* gone */ }
    } else if (message.type === 'reply' && asked[message.id]) {
      asked[message.id](message.value);
      delete asked[message.id];
    }
  }

  function connect() {
    if (port) return;
    port = browser.runtime.connectNative('grabbit');
    port.onMessage.addListener(onMessage);
    port.onDisconnect.addListener(function () { port = null; });
  }
  connect();
  // A page kept in the back/forward cache is not connected while it is away.
  window.addEventListener('pagehide', function () { if (port) { port.disconnect(); port = null; } });
  window.addEventListener('pageshow', function (e) { if (e.persisted) connect(); });

  function dl(method, fields) {
    fields.type = 'dl';
    fields.m = method;
    post(fields);
  }

  window.GrabbitBridge = {
    report: function (msg) { send({ type: 'report', text: String(msg).slice(0, 120) }); },
    downloadVideoCandidates: function (src, permalink, candidates, label) {
      send({ type: 'tap', src: src, permalink: permalink, candidates: candidates, label: label });
    },
    downloadKvs: function (json) { send({ type: 'kvs', json: String(json) }); },
    kvsState: function (json) { send({ type: 'kvsState', json: String(json).slice(0, 20000) }); },
    dlBegin: function (jobId, nonce, url, status, total, offset) {
      return new Promise(function (resolve) {
        var id = nextAsk++;
        asked[id] = resolve;
        dl('begin', { id: id, jobId: jobId, nonce: nonce, url: url, status: status, total: total, offset: offset });
      });
    },
    dlStage: function (jobId, nonce, stage) { dl('stage', { jobId: jobId, nonce: nonce, stage: stage }); },
    dlResolved: function (jobId, nonce, url, error) { dl('resolved', { jobId: jobId, nonce: nonce, url: url, error: error }); },
    dlChunk: function (jobId, nonce, offset, data, total, done, ack) {
      dl('chunk', { jobId: jobId, nonce: nonce, offset: offset, data: data, total: total, done: done, ack: ack });
    },
    dlEnd: function (jobId, nonce, status, stage, error, chunks, bytes) {
      dl('end', { jobId: jobId, nonce: nonce, status: status, stage: stage, error: error, chunks: chunks, bytes: bytes });
    }
  };
})();
