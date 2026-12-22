import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (file) => readFileSync(new URL(file, import.meta.url), "utf8");

const BIG_SCREEN = {
  bg: "#0B090E",
  panel: "#1A171F",
  lift: "#2A2631",
  border: "#4A4454",
  text: "#FFFFFF",
  muted: "#B9B3C2",
  hot: "#FF4A8D",
  "on-hot": "#23000F",
  bad: "#FF8A70",
  warn: "#FFD58A",
  paper: "#FFFFFF",
};

test("popup.css uses the Big screen dark-only tokens, flat, with its own fonts", () => {
  const css = read("../popup.css");
  for (const [name, value] of Object.entries(BIG_SCREEN)) {
    assert.match(css, new RegExp(`--${name}:\\s*${value};`, "i"), `missing token --${name}`);
  }
  assert.match(css, /color-scheme:\s*dark;/i);
  for (const file of ["GrabbitSans-Regular", "GrabbitSans-Bold", "GrabbitDisplay-Bold"]) {
    assert.match(css, new RegExp(`url\\(fonts/${file}\\.woff2\\)`));
  }
  assert.doesNotMatch(css, /backdrop-filter|radial-gradient|box-shadow|text-transform/i);
  assert.doesNotMatch(css, /prefers-color-scheme:\s*light/i);
  assert.doesNotMatch(css, /\[data-theme="light"\]/i);
});

test("content.js locks TOKENS to the dark palette with no hard-coded colours outside TOKENS", () => {
  const js = read("../content.js");
  for (const key of ["bg", "surface", "elevated", "border", "text", "textMuted", "accent", "hover", "onAccent", "paper", "warning", "danger"]) {
    assert.match(js, new RegExp(`\\b${key}:\\s*"#[0-9a-f]{6}"`, "i"), `missing TOKENS.${key}`);
  }
  assert.match(js, /bg:\s*"#0B090E"/i);
  assert.match(js, /surface:\s*"#1A171F"/i);
  assert.match(js, /accent:\s*"#FF4A8D"/i);
  assert.match(js, /onAccent:\s*"#23000F"/i);
  assert.doesNotMatch(js, /prefers-color-scheme:\s*light/i);
  assert.doesNotMatch(js, /\blight:\s*\{/);
  assert.doesNotMatch(js, /\btheme\b/);

  const start = js.indexOf("const TOKENS = {");
  const end = js.indexOf("};", start) + 2;
  const outside = js.slice(0, start) + js.slice(end);
  assert.doesNotMatch(outside, /#[0-9a-f]{6}\b/i);
  assert.match(js, /var\(--gb-accent\)/);
  // web pages get the system font: nothing of the extension is exposed to them
  assert.doesNotMatch(read("../manifest.json"), /web_accessible_resources/);
});

test("popup.html removes theme selector and exposes queue bar, send-all, and prioritize-site controls", () => {
  const html = read("../popup.html");
  assert.doesNotMatch(html, /id="theme"/);
  assert.match(html, /id="take-over-mb"/);
  assert.match(html, /id="queue-bar"/);
  assert.match(html, /id="queue-status"/);
  assert.match(html, /id="queue-host"/);
  assert.match(html, /id="send-all"/);
  assert.match(html, /id="prioritize-site"/);
  assert.match(html, /aria-pressed="false"/);
});
