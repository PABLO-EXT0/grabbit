// node --test android/app/src/test/content.test.js
// The content scripts as Firefox runs them: their own globals, the page's behind wrappedJSObject.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const dir = path.join(__dirname, '../main/assets/extensions/grabbit');
const read = (name) => fs.readFileSync(path.join(dir, name), 'utf8');

function world(pageVars = {}) {
  const sent = [];
  const posted = [];
  const listeners = {};
  const port = {
    postMessage: (m) => posted.push(m),
    onMessage: { addListener: (f) => (listeners.message = f) },
    onDisconnect: { addListener: () => {} },
    disconnect: () => {},
  };
  const window = { wrappedJSObject: pageVars, addEventListener: () => {} };
  const browser = {
    runtime: {
      sendNativeMessage: (app, m) => (sent.push(m), Promise.resolve({})),
      connectNative: () => port,
    },
  };
  const context = vm.createContext({ window, browser, navigator: { userAgent: 'UA' }, document: {}, URL });
  return { window, context, sent, posted, listeners };
}

const load = (w, name) => vm.runInContext(read(name), w.context);
const command = (w, id, fn, args) => {
  w.listeners.message({ type: 'cmd', id, fn, args });
  return w.posted.at(-1);
};

test('the manifest loads the page helpers, in order', () => {
  const scripts = JSON.parse(read('manifest.json')).content_scripts[0].js;
  assert.deepStrictEqual(scripts, ['bridge.js', 'kvs.js', 'kvs_page.js', 'video_button.js']);
  for (const file of scripts) assert.ok(fs.existsSync(path.join(dir, file)), file);
});

test('the app can ask the page, and only for the named calls', () => {
  const w = world();
  load(w, 'bridge.js');
  w.window.__grabbitDl = { start: (opts) => opts.jobId === 7, ack: () => {}, secret: () => 'no' };
  assert.strictEqual(JSON.stringify(command(w, 1, 'ready', [])), '{"type":"answer","id":1,"value":true}');
  assert.strictEqual(command(w, 2, 'start', [{ jobId: 7 }]).value, true);
  assert.strictEqual(command(w, 3, 'secret', []).value, null);
  assert.strictEqual(command(w, 4, 'userAgent', []).value, 'UA');
});

test('dlBegin waits for the app to answer', async () => {
  const w = world();
  load(w, 'bridge.js');
  const answer = w.window.GrabbitBridge.dlBegin(7, 'n', 'https://s.test/get_video/1', 206, 10, 0);
  const asked = w.posted.at(-1);
  assert.strictEqual(asked.type, 'dl');
  assert.strictEqual(asked.m, 'begin');
  w.listeners.message({ type: 'reply', id: asked.id, value: 'restart' });
  assert.strictEqual(await answer, 'restart');
});

test("the page's flashvars are read from the page, and its button payload is found", () => {
  const vars = { video_url: 'https://s.test/get_file/1/a_720p.mp4/', video_title: 'Clip' };
  const script = { textContent: "kt_player('a','b','c','d', fv_x);" };
  const doc = { title: 't', getElementsByTagName: () => [script] };
  const w = world({ fv_x: vars });
  const module = { exports: {} };
  load(w, 'kvs.js');
  w.context.module = module; // the helpers of kvs_page.js, without its page UI
  w.context.GrabbitKVS = w.context.GrabbitKVS || vm.runInContext('globalThis.GrabbitKVS', w.context);
  load(w, 'kvs_page.js');
  const win = { wrappedJSObject: { fv_x: vars }, location: { href: 'https://s.test/videos/1/clip/' } };
  const payload = module.exports.singlePayload(win, doc);
  assert.strictEqual(payload.items[0].title, 'Clip');
  assert.strictEqual(payload.items[0].variants[0].height, 720);
});

test('a video link next to the pager is not taken for another page of the list', () => {
  const w = world();
  load(w, 'kvs.js');
  const K = vm.runInContext('globalThis.GrabbitKVS', w.context);
  const html = '<div class="pagination"><a href="/models/a/2/">2</a></div><a href="/videos/7/clip/">c</a>';
  assert.strictEqual(K.pagers(html, 'https://s.test/models/a/').join(), 'https://s.test/models/a/2/');
});
