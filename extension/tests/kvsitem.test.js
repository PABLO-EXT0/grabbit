import assert from "node:assert/strict";
import { test } from "node:test";
import { kvsItem, sameSite } from "../kvsitem.js";

const video = (url) => ({ url, pageUrl: "https://www.site.test/videos/1/x/", title: "T", filename: "T.mp4" });

test("only the MP4 host's cookies are sent, never the page host's", async () => {
  const asked = [];
  const cookiesFor = async (u) => (asked.push(u), [{ name: "mp4", value: "1" }]);
  const item = await kvsItem(video("https://st1.site.test/get_file/1/a.mp4"), cookiesFor, "UA");
  assert.deepEqual(asked, ["https://st1.site.test/get_file/1/a.mp4"]);
  assert.deepEqual(item.cookies, [{ name: "mp4", value: "1" }]);
  assert.equal(item.pageUrl, "https://www.site.test/videos/1/x/");
});

test("a MP4 on another site gets no cookies", async () => {
  let called = false;
  const cookiesFor = async () => ((called = true), [{ name: "x", value: "1" }]);
  const item = await kvsItem(video("https://cdn.other.test/a.mp4"), cookiesFor, "UA");
  assert.deepEqual(item.cookies, []);
  assert.ok(!called);
});

test("same site means the same last two labels", () => {
  assert.ok(sameSite("https://a.b.site.test/x", "https://site.test/y"));
  assert.ok(!sameSite("https://site.test.evil.test/x", "https://site.test/y"));
});

test("a non-web address is refused", async () => {
  assert.equal(await kvsItem(video("javascript:alert(1)"), async () => [], "UA"), null);
});
