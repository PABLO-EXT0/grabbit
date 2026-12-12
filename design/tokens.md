# GrabBit design tokens (direction C, Pro Dashboard)

`tokens.json` is the source of truth. Dark and light palettes, spacing, radii, font sizes. Consumers (`grabbit/app/theme.py`, `extension/popup.css`, Android `Theme.kt`) should be ported to these names in later phases; this file changes no app code.

## Legacy name mapping

| Token (new) | popup.css (old) | theme.py (old) | Theme.kt (old) | Old dark value |
|---|---|---|---|---|
| color.bg | --bg | BG | Bg | #0e0d0b |
| color.surface | --surface | SURFACE | Surface | #131210 |
| color.elevated | --surface-hover | HOVER | Hover | #1c1b18 |
| color.border | --border | BORDER | Border | cream 10% |
| color.text | --text | TEXT | Text | #f1ebdf |
| color.textMuted | --text-muted | MUTED | Muted | #aaa398 |
| color.accent | --accent | ACCENT | Accent | #cda866 |
| color.accentHover | (new) | (new) | (new) | |
| color.accentSoft | (new, chips/selection) | (new) | (new) | |
| color.onAccent | --accent-text | ACCENT_TEXT | AccentText | #1c1506 |
| color.accentInk | --accent-ink | (use ACCENT) | (use Accent) | #cda866 |
| color.success | --success | SUCCESS | Success | #86b885 |
| color.danger | --danger | DANGER | Danger | #e0675b |
| color.warning | --warning | WARNING | Warning | #8fa8c4 |
| spacing.s1..s5 (s6 new) | --s1..--s5 | n/a | n/a | 4,8,12,16,24 |
| radius.r1 / r2 / r3 / pill | (--r1 6, --r2 10, --r3 999) | n/a | n/a | see note |
| fontSize.badge/meta/body/head | --fs-badge/meta/body/head | n/a | n/a | 11,12,13,15 |
| font.sans / font.mono | --font / --mono | n/a | n/a | |

Notes
- Radius: C uses 4px, so new `r1`=4, `r2`=6, `r3`=10, `pill`=999. Old `--r1` (6) is now `r2`, old `--r2` (10) is `r3`, old `--r3` (999) is `pill`. Migrate by value, not by number.
- STATUS_COLORS in theme.py maps unchanged: done=success, failed=danger, paused=warning, running=accent (dark) / accentInk (light, for text and bars on light), cancelled=textMuted.
- Added sizes: micro 10 (uppercase labels), title 18, kpi 28 (live speed), plus rowHeight 32, sidebarWidth 200, progressHeight 6 from the mockup.

## Decisions
- Semantic colors kept, except dark `danger` lightened #E0675B to #E87A6E: the old value was 4.40:1 on `elevated` (fails AA 4.5).
- Light `accentInk` is #8A5F00 rather than the suggested #9A6B00, which gave 4.42:1 on `bg` and 4.14:1 on `accentSoft`.
- Light uses the same gold fill (#FFC847) with dark `onAccent` text; gold is only used as text/outline via `accentInk` on light.
- Light semantic colors reuse the existing popup.css light values (all pass).
- `border` is a non-text UI colour; AA text rules are not applied to it.

## WCAG AA contrast (computed from tokens.json; all pass, 0 failures)

Text pairs need 4.5:1.

| Mode | Foreground | Background | Ratio | Min | Result |
|---|---|---|---|---|---|
| dark | text #F0F2F5 | bg #111214 | 16.71 | 4.5 | PASS |
| dark | text #F0F2F5 | surface #1B1D21 | 15.05 | 4.5 | PASS |
| dark | text #F0F2F5 | elevated #25282E | 13.17 | 4.5 | PASS |
| dark | textMuted #9AA3AE | bg #111214 | 7.34 | 4.5 | PASS |
| dark | textMuted #9AA3AE | surface #1B1D21 | 6.61 | 4.5 | PASS |
| dark | textMuted #9AA3AE | elevated #25282E | 5.78 | 4.5 | PASS |
| dark | onAccent #111214 | accent #FFC847 | 12.14 | 4.5 | PASS |
| dark | onAccent #111214 | accentHover #FFD36B | 13.19 | 4.5 | PASS |
| dark | accentInk #FFC847 | bg #111214 | 12.14 | 4.5 | PASS |
| dark | accentInk #FFC847 | surface #1B1D21 | 10.93 | 4.5 | PASS |
| dark | accentInk #FFC847 | accentSoft #3A2F14 | 8.52 | 4.5 | PASS |
| dark | success #86B885 | surface #1B1D21 | 7.40 | 4.5 | PASS |
| dark | danger #E87A6E | surface #1B1D21 | 5.98 | 4.5 | PASS |
| dark | warning #8FA8C4 | surface #1B1D21 | 6.88 | 4.5 | PASS |
| dark | success #86B885 | bg #111214 | 8.22 | 4.5 | PASS |
| dark | danger #E87A6E | bg #111214 | 6.64 | 4.5 | PASS |
| dark | warning #8FA8C4 | bg #111214 | 7.65 | 4.5 | PASS |
| dark | success #86B885 | elevated #25282E | 6.48 | 4.5 | PASS |
| dark | danger #E87A6E | elevated #25282E | 5.23 | 4.5 | PASS |
| dark | warning #8FA8C4 | elevated #25282E | 6.03 | 4.5 | PASS |
| light | text #1A1B1E | bg #FAF8F3 | 16.23 | 4.5 | PASS |
| light | text #1A1B1E | surface #FFFFFF | 17.22 | 4.5 | PASS |
| light | text #1A1B1E | elevated #F0EDE4 | 14.71 | 4.5 | PASS |
| light | textMuted #586069 | bg #FAF8F3 | 6.01 | 4.5 | PASS |
| light | textMuted #586069 | surface #FFFFFF | 6.38 | 4.5 | PASS |
| light | textMuted #586069 | elevated #F0EDE4 | 5.45 | 4.5 | PASS |
| light | onAccent #1A1405 | accent #FFC847 | 11.87 | 4.5 | PASS |
| light | onAccent #1A1405 | accentHover #FFD36B | 12.90 | 4.5 | PASS |
| light | accentInk #8A5F00 | bg #FAF8F3 | 5.32 | 4.5 | PASS |
| light | accentInk #8A5F00 | surface #FFFFFF | 5.65 | 4.5 | PASS |
| light | accentInk #8A5F00 | accentSoft #FFF0C6 | 4.98 | 4.5 | PASS |
| light | success #2F6B3A | surface #FFFFFF | 6.39 | 4.5 | PASS |
| light | danger #B03A2E | surface #FFFFFF | 6.02 | 4.5 | PASS |
| light | warning #2F5578 | surface #FFFFFF | 7.80 | 4.5 | PASS |
| light | success #2F6B3A | bg #FAF8F3 | 6.02 | 4.5 | PASS |
| light | danger #B03A2E | bg #FAF8F3 | 5.67 | 4.5 | PASS |
| light | warning #2F5578 | bg #FAF8F3 | 7.35 | 4.5 | PASS |
| light | success #2F6B3A | elevated #F0EDE4 | 5.46 | 4.5 | PASS |
| light | danger #B03A2E | elevated #F0EDE4 | 5.14 | 4.5 | PASS |
| light | warning #2F5578 | elevated #F0EDE4 | 6.67 | 4.5 | PASS |

