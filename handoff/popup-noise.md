# Popup noise on HLS/DASH pages (2026-12-01)

Follows observation 1 in `desktop-test.md`. Extension only; not merged, not pushed.

## Done
- The background reads each detected HLS playlist and DASH manifest once (`readManifest`).
- `references()` collects the files it names: HLS URI lines and `URI="..."`, DASH `BaseURL`.
- `listed()` hides detected items that another manifest names, in the popup, the badge and the
  video button. A video button whose own `src` is such a file still sends that file.
- Tests: `extension/tests/noise.test.js` with fixtures in `extension/tests/fixtures/`.

## Verified
`make lint`, `make test` (288 passed), `node --test extension/tests/` (32 passed),
`scripts/e2e.sh`, `uv run python -m tests.firefox_e2e`. Also a one-off headless Firefox 161
run on a local page (HLS master, variant, subtitle playlist, DASH single-file MPD, one plain
mp4): badge 3, listing the master, the MPD and the plain mp4.

## Decisions
- Read manifests instead of guessing by directory or request type, so media that no manifest
  names is never hidden.
- The extra manifest request sends no cookies (`credentials: "omit"`), to avoid mixing the
  default cookie jar into private windows and containers.
- No DRM, host or app code changed.

## Known limits
- If a manifest cannot be re-read (needs cookies or a Referer, one-time URL, came by POST),
  its files are listed as before.
- DASH segment templates are not expanded: `.m4s` and `seg-1.mp4`-style names are already
  ignored, an unusual template `.mp4` / `.webm` name would still show. Redirected files too.
- At most 500 names are kept per manifest.
- The badge can show the higher count briefly, until the manifest has been read.

## Not done
- Not re-tried on the real hls.js and DASH-IF demo pages (tests never hit real sites).
- Not tried in Chrome.
- The installed copy in `~/.local/share/grabbit/extension` is old: run `scripts/install.sh`
  after merging, then reload the add-on.
