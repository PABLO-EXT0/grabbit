// What video_button.js calls. It lives in the content script's own world: the page cannot see or call it.
(function () {
  function send(message) {
    browser.runtime.sendNativeMessage('grabbit', message).catch(function () { /* the app is gone */ });
  }
  // The "Video buttons" switch in the browser menu.
  browser.runtime.sendNativeMessage('grabbit', { type: 'hello' }).then(function (answer) {
    if (answer && answer.videoButtons === false) window.__grabbitVideoButtonsOff = true;
  }, function () {});
  window.GrabbitBridge = {
    report: function (msg) { send({ type: 'report', text: String(msg).slice(0, 120) }); },
    downloadVideoCandidates: function (src, permalink, candidates, label) {
      send({ type: 'tap', src: src, permalink: permalink, candidates: candidates, label: label });
    }
  };
})();
