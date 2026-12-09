import assert from "node:assert/strict";
import { test } from "node:test";
import { clampPos, withHidden } from "../prefs.js";

test("hides and shows per hostname without duplicates", () => {
  const list = withHidden(withHidden(undefined, "a.com", true), "a.com", true);
  assert.deepEqual(list, ["a.com"]);
  assert.deepEqual(withHidden([...list, "b.com"], "a.com", false), ["b.com"]);
});

test("keeps the button inside the video", () => {
  const box = { width: 400, height: 300 };
  const size = { width: 100, height: 30 };
  assert.deepEqual(clampPos({ top: -5, right: 999 }, box, size), { top: 0, right: 300 });
  assert.deepEqual(clampPos({ top: 500, right: 10 }, box, size), { top: 270, right: 10 });
});
