# Handoff: UI redesign (branch `ui-redesign`, brief: `handoff/ui-brief.md`)

## Changed
- `extension/popup.css` (new): design tokens (colors, spacing, radius, shadow, font sizes, motion) and all popup styles. Dark default, light via `prefers-color-scheme`, `prefers-reduced-motion` and forced-colors handled, focus rings, 150/220 ms transitions.
- `extension/popup.html`: no inline style. Header (logo, settings button), inline settings panel holding the existing `#take-over` checkbox, empty state, list in a scrolling `<main>`, toast (`#status`). Same element IDs as before.
- `extension/popup.js`: rendering only. Cards with kind icon, badges, Download (still the first `<button>` of each `<li>`), copy-link button, quality segmented control for items sharing a googlevideo `key` id, inline SVG icons built with `createElementNS`, settings toggle. Messages (`{type:"download",tabId,url}`) and the `#status` classes `ok`/`error` unchanged.
- `extension/manifest.json`: version 0.1.1 to 0.1.2. Gecko block untouched.
- `grabbit/app/theme.py` (new): same tokens as a QSS string plus status colors. `grabbit/app/__main__.py`: `dark_theme()` also applies it. `grabbit/app/window.py`: status cell colored by job status (done green, failed red, paused or missing file amber, running accent).
- `preview/popup.html` + `preview/stub.js`: static preview with mock data (`?state=empty|one|many|error|sending`); serve the repo root with `python3 -m http.server` and open `/preview/popup.html`.

## Verified
`make lint`, `QT_QPA_PLATFORM=offscreen make test` (298 passed), `node --test extension/tests/`, `uv run python -m tests.firefox_e2e` (all passed). Popup checked in dark and light, in the empty, many (grouped and yt-dlp) and error states, through the preview page in the in-app browser. Screenshots were reviewed but not saved as files.

## Deliberately not touched
- No DRM "protected content" item exists in the popup (it is shown by the app), so none was added.
- Detection, background, content scripts, host, messages, permissions.
- Dialog layouts (`dialogs.py`) and `tray.py`: styled only through the global QSS. The desktop app was not visually inspected (no display); only tests ran against it.
- Quality labels in groups are `video <itag>`; real resolutions are not in the data. Cards use kind icons, not favicons (remote request).
- The desktop app stays dark only.
