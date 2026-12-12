import assert from "node:assert/strict";
import { test } from "node:test";
import { withHidden } from "../prefs.js";

test("hides and shows per hostname without duplicates", () => {
  const list = withHidden(withHidden(undefined, "a.com", true), "a.com", true);
  assert.deepEqual(list, ["a.com"]);
  assert.deepEqual(withHidden([...list, "b.com"], "a.com", false), ["b.com"]);
});

import { DEFAULT_TAKEOVER_MB, MAX_TAKEOVER_MB, mbToBytes, normalizeMb, normalizeTheme } from "../prefs.js";

test("theme: unknown values mean auto", () => {
  assert.equal(normalizeTheme("dark"), "dark");
  assert.equal(normalizeTheme("light"), "light");
  for (const bad of [undefined, null, "", "blue", 3]) assert.equal(normalizeTheme(bad), "auto");
});

test("takeover size: parses, clamps and defaults", () => {
  assert.equal(DEFAULT_TAKEOVER_MB, 10);
  assert.equal(normalizeMb("50"), 50);
  assert.equal(normalizeMb(" 2.5 "), 2.5);
  for (const bad of [undefined, "", "abc", 0, -5, NaN, Infinity]) assert.equal(normalizeMb(bad), 10);
  assert.equal(normalizeMb(1e9), MAX_TAKEOVER_MB);
  assert.equal(mbToBytes(10), 10 * 1024 * 1024);
  assert.equal(mbToBytes(undefined), 10 * 1024 * 1024);
});
