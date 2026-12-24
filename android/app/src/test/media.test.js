// node --test android/app/src/test/media.test.js
const test = require('node:test');
const assert = require('node:assert');
const g = require('../main/assets/extensions/grabbit/media.js');

test('keeps requests that may be video', () => {
  for (const url of ['https://a/v.mp4', 'https://a/x/master.m3u8?t=1', 'https://a/get_file/1/abc/']) {
    assert.ok(g.isMaybeMedia({ url, type: 'xmlhttprequest' }), url);
  }
  assert.ok(g.isMaybeMedia({ url: 'https://a/stream?id=1', type: 'media' }));
  assert.ok(!g.isMaybeMedia({ url: 'https://a/app.js', type: 'script' }));
  assert.ok(!g.isMaybeMedia({ url: 'moz-extension://a/v.mp4', type: 'media' }));
});

test('passes on the headers and the page', () => {
  const message = g.mediaMessage(
    { url: 'https://a/v.mp4', documentUrl: 'https://page/', requestHeaders: [{ name: 'Cookie', value: 'a=1' }] },
    null
  );
  assert.deepStrictEqual(message.headers, { Cookie: 'a=1' });
  assert.strictEqual(message.pageUrl, 'https://page/');
  assert.strictEqual(g.mediaMessage({ url: 'u' }, { url: 'https://tab/', title: 'T' }).pageTitle, 'T');
});

test('session cookies have no expiry', () => {
  assert.strictEqual(g.cookie({ name: 'a', value: '1', domain: 'x', path: '/', session: true }).expires, 0);
  assert.strictEqual(g.cookie({ expirationDate: 12.9 }).expires, 12);
});

test('a redirected media request names where it went', () => {
  assert.deepStrictEqual(
    g.redirectMessage({ url: 'https://a/get_video/1/x.mp4/', type: 'xmlhttprequest', redirectUrl: 'https://st.a/f?k=1' }),
    { type: 'request', url: 'https://st.a/f?k=1' }
  );
  assert.strictEqual(g.redirectMessage({ url: 'https://a/page', type: 'main_frame', redirectUrl: 'https://a/other' }), null);
});

test('old sign-ins are set, but never over a newer cookie', async () => {
  const set = [];
  const cookies = {
    get: async ({ name }) => (name === 'kept' ? { name } : null),
    set: async (c) => { if (c.name === 'bad') throw new Error('refused'); set.push(c.name); }
  };
  const done = await g.importCookies(cookies, [{ name: 'kept' }, { name: 'bad' }, { name: 'new' }]);
  assert.deepStrictEqual(set, ['new']);
  assert.deepStrictEqual(done, { count: 1, failed: 1 });
});
