// Download-button preference: the hostnames the button is hidden on.
// (content.js keeps its own copy of this one-liner: content scripts cannot import modules.)
export const withHidden = (list = [], host, hidden) =>
  hidden ? [...new Set([...list, host])] : list.filter((h) => h !== host);

// Theme preference: "auto" follows the browser, "dark" and "light" force a palette.
export const THEMES = ["auto", "dark", "light"];
export const normalizeTheme = (value) => (THEMES.includes(value) ? value : "auto");

// Takeover size: the smallest browser download (in MB) that moves to the app.
export const DEFAULT_TAKEOVER_MB = 10;
export const MAX_TAKEOVER_MB = 102400; // 100 GB
/** A size in MB from the popup's field: whole or fractional MB; anything else is the default. */
export function normalizeMb(value) {
  const mb = typeof value === "string" ? Number.parseFloat(value.trim()) : value;
  if (!Number.isFinite(mb) || mb <= 0) return DEFAULT_TAKEOVER_MB;
  return Math.min(mb, MAX_TAKEOVER_MB);
}
export const mbToBytes = (mb) => Math.round(normalizeMb(mb) * 1024 * 1024);
