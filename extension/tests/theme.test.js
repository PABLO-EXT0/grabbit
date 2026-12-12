import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (file) => readFileSync(new URL(file, import.meta.url), "utf8");
const tokens = JSON.parse(read("../../design/tokens.json")).color;

test("popup.css mirrors the design tokens in both palettes", () => {
  const css = read("../popup.css");
  const light = css.slice(css.indexOf("prefers-color-scheme: light"));
  const names = { bg: "bg", surface: "surface", elevated: "elevated", border: "border", text: "text", textMuted: "text-muted", accent: "accent", accentSoft: "accent-soft", onAccent: "on-accent", accentInk: "accent-ink", success: "success", danger: "danger", warning: "warning" };
  for (const [key, name] of Object.entries(names)) {
    assert.match(css, new RegExp(`--${name}: ${tokens.dark[key]};`, "i"), `dark ${key}`);
    if (tokens.light[key] !== tokens.dark[key]) assert.match(light, new RegExp(`--${name}: ${tokens.light[key]};`, "i"), `light ${key}`);
  }
  assert.match(css, /:root\[data-theme="light"\]/);
  assert.match(css, /:root:not\(\[data-theme="dark"\]\)/);
});

test("content.js carries the token values and draws from them, not hard-coded colours", () => {
  const js = read("../content.js");
  for (const mode of ["dark", "light"]) {
    for (const key of ["bg", "surface", "border", "text", "accent", "onAccent", "success", "danger"]) {
      assert.ok(js.toLowerCase().includes(`"${tokens[mode][key]}"`.toLowerCase()), `${mode} ${key}`);
    }
  }
  const outside = js.split("const TOKENS")[0] + js.split("};\n  let theme")[1];
  assert.doesNotMatch(outside, /#[0-9a-f]{6}\b/i);
  assert.match(js, /var\(--gb-accent\)/);
});

test("popup.html offers the theme and takeover size controls", () => {
  const html = read("../popup.html");
  assert.match(html, /id="theme"/);
  assert.match(html, /id="take-over-mb"/);
});
