import assert from "node:assert/strict";
import { test } from "node:test";
import { withHidden } from "../prefs.js";

test("hides and shows per hostname without duplicates", () => {
  const list = withHidden(withHidden(undefined, "a.com", true), "a.com", true);
  assert.deepEqual(list, ["a.com"]);
  assert.deepEqual(withHidden([...list, "b.com"], "a.com", false), ["b.com"]);
});
