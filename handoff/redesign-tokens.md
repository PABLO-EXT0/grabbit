# Handoff: redesign-tokens (shared design tokens, direction C Pro Dashboard)

**Status:** DONE
**Branch / last commit:** claude/project-thread-h9ayyt @ see `git log -1`
**Date:** 2026-12-12

## Finished goal (restated so a fresh session has the full picture)
IDM-style download manager (segmented, resumable downloads; PySide6 GUI) plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the app. This task provides shared tokens for the visual redesign.

## What was done in this phase
- Added design/tokens.json (dark + light colors, spacing, radii, font sizes, sizes) and design/tokens.md (legacy-name mapping, decisions, computed WCAG AA table).

## How to verify
```
python3 -c "import json;json.load(open('design/tokens.json'))"   # parses
```
Contrast table in tokens.md: 0 failures at 4.5:1.

## Files / modules added or changed
- design/tokens.json, design/tokens.md, handoff/redesign-tokens.md

## Decisions made (and why)
- See tokens.md: dark danger lightened to #E87A6E; light accentInk #8A5F00; radius renumbered (migrate by value).

## Known issues / tech debt
- App code (theme.py, popup.css, Theme.kt) not yet ported; no generator from tokens.json.

## What's next
- **Next phase:** port tokens into theme.py, popup.css, Theme.kt (and add a light theme to the desktop app and Android).
- **Prerequisites it can rely on:** design/tokens.json names; mapping table in design/tokens.md.
- **Watch out for:** radius numbering change.

## Dependencies added
- None
