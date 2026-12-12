# Handoff: redesign-extension (direction C)

## Done
- popup.css ported to design/tokens.json names (dark default, light via prefers-color-scheme, `[data-theme]` override from the popup Theme setting: auto/dark/light, stored as `theme` in chrome.storage.local).
- Popup: header count chip, gold primary Download, quieter ghost footer buttons, settings with takeover size field and theme select.
- content.js on-page button and toast read `--gb-*` token vars (copy of tokens; content scripts cannot import), follow the theme setting and light mode.
- takeover.js: threshold from `takeOverMb` (default 10 MB, `MIN_BYTES` kept as default export). Helpers in prefs.js.
- Tests: prefs, takeover threshold, theme.test.js (css/content mirror tokens.json). Screenshots in /mnt/project-files/redesign/shots/ext-{dark,light}.png.

## Decisions
- Radii migrated by value (old r1 6 -> r2 etc.). Hide "x" button on the page is surface-styled so Download stays the one gold action.
- manifest.json version untouched; no new dependencies.

## For others
- Popup reads the theme only from the popup; the desktop app does not share this setting.
