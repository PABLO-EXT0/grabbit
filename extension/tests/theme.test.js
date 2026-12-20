import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (file) => readFileSync(new URL(file, import.meta.url), "utf8");

const OBSIDIAN_GOLD = {
  bg: "#0F1013",
  surface: "#18191D",
  elevated: "#22242A",
  border: "#2C2F36",
  text: "#F5F2EB",
  "text-muted": "#B6B2AA",
  accent: "#FFC847",
  "accent-hover": "#FFD56B",
  "accent-soft": "#3A2F14",
  "on-accent": "#17130A",
  "accent-ink": "#FFC847",
  "accent-2": "#67D5E8",
  success: "#69D39A",
  warning: "#FFD166",
  danger: "#FF8585",
};

test("popup.css uses Smoked Obsidian Gold dark-only tokens and glass styling", () => {
  const css = read("../popup.css");
  for (const [name, value] of Object.entries(OBSIDIAN_GOLD)) {
    assert.match(css, new RegExp(`--${name}:\\s*${value};`, "i"), `missing token --${name}`);
  }
  assert.match(css, /color-scheme:\s*dark;/i);
  assert.match(css, /backdrop-filter:\s*blur\(/i);
  assert.match(css, /--glass:\s*rgba\(31,\s*32,\s*36,\s*0\.76\);/i);
  assert.match(css, /--glass-strong:\s*rgba\(24,\s*25,\s*29,\s*0\.94\);/i);
  assert.match(css, /--edge:\s*rgba\(255,\s*255,\s*255,\s*0\.16\);/i);
  assert.match(css, /--glow:\s*rgba\(255,\s*200,\s*71,\s*0\.20\);/i);
  assert.doesNotMatch(css, /prefers-color-scheme:\s*light/i);
  assert.doesNotMatch(css, /\[data-theme="light"\]/i);
});

test("content.js locks TOKENS to dark-only Smoked Obsidian Gold with no hard-coded colours outside TOKENS", () => {
  const js = read("../content.js");
  for (const key of ["bg", "surface", "elevated", "border", "text", "textMuted", "accent", "hover", "accentSoft", "onAccent", "accent2", "success", "warning", "danger"]) {
    assert.match(js, new RegExp(`\\b${key}:\\s*"#[0-9a-f]{6}"`, "i"), `missing TOKENS.${key}`);
  }
  assert.match(js, /bg:\s*"#0F1013"/i);
  assert.match(js, /surface:\s*"#18191D"/i);
  assert.match(js, /accent:\s*"#FFC847"/i);
  assert.match(js, /onAccent:\s*"#17130A"/i);
  assert.doesNotMatch(js, /prefers-color-scheme:\s*light/i);
  assert.doesNotMatch(js, /\blight:\s*\{/);
  assert.doesNotMatch(js, /\btheme\b/);

  const start = js.indexOf("const TOKENS = {");
  const end = js.indexOf("};", start) + 2;
  const outside = js.slice(0, start) + js.slice(end);
  assert.doesNotMatch(outside, /#[0-9a-f]{6}\b/i);
  assert.match(js, /var\(--gb-accent\)/);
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
