# GrabBit design tokens — Direction A: Smoked Obsidian Gold

`tokens.json` is the source of truth. This palette is **dark mode only**; light mode is intentionally removed. Consumers (`grabbit/app/theme.py`, `extension/popup.css`, Android `Theme.kt`) should be ported to these names in later phases; this file changes no app code.

## Palette

| Token | Value |
|---|---|
| bg | `#0F1013` |
| surface | `#18191D` |
| elevated | `#22242A` |
| border | `#2C2F36` |
| glass | `rgba(31, 32, 36, 194)` |
| glassStrong | `rgba(24, 25, 29, 240)` |
| edge | `rgba(255, 255, 255, 41)` |
| glow | `rgba(255, 200, 71, 51)` |
| text | `#F5F2EB` |
| textMuted | `#B6B2AA` |
| accent | `#FFC847` |
| accentHover | `#FFD56B` |
| accentSoft | `#3A2F14` |
| onAccent | `#17130A` |
| accentInk | `#FFC847` |
| accent2 | `#67D5E8` |
| success | `#69D39A` |
| warning | `#FFD166` |
| danger | `#FF8585` |

Spacing, radius, fontSize, size, and font keys remain compatible with the existing schema. `sidebarCompactWidth` is 56.

## WCAG AA contrast

Ratios below were computed from the opaque hex colors in `tokens.json` using the WCAG relative luminance formula. Text requires 4.5:1. Fill pairings show primary text on the requested backgrounds and the intended dark `onAccent` text on the gold accent fill.

| Text foreground | bg | surface | elevated | accent fill |
|---|---:|---:|---:|---:|
| text `#F5F2EB` | 17.02 PASS | 15.71 PASS | 13.87 PASS | 1.38 FAIL |
| textMuted `#B6B2AA` | 9.00 PASS | 8.31 PASS | 7.34 PASS | 1.37 FAIL |
| onAccent `#17130A` | 1.03 FAIL | 1.05 FAIL | 1.19 FAIL | 12.00 PASS |
| accentInk `#FFC847` | 12.32 PASS | 11.38 PASS | 10.05 PASS | 1.00 FAIL |

`accent` is a fill; use `onAccent` for text on it. Failures shown are diagnostic pairings, not intended text usage.
