# Grabbit UI redesign: design brief (awaiting approval)

## UIs found
| UI | Files | Notes |
|---|---|---|
| Extension popup | `extension/popup.html` (inline `<style>`), `extension/popup.js` | Only extension UI. Contains the item list, the "Download via yt-dlp" page item, the take-over checkbox and a status line. **No options page exists.** The "settings button" in the header would toggle the take-over option in an inline panel (no new page, no new permission). |
| Desktop main window | `grabbit/app/window.py` (`MainWindow`: toolbar, `QTableWidget` with `QProgressBar` per row, context `QMenu`, `QMessageBox` confirmations) | |
| Dialogs | `grabbit/app/dialogs.py` (`AddDialog`, `SettingsDialog`, duplicate-prompt `QMessageBox`) | |
| Tray | `grabbit/app/tray.py` | Icon and menu only. |
| Theme | `dark_theme()` in `grabbit/app/__main__.py` (Fusion + `QPalette`, no stylesheet) | |

## References (read-only, public pages)
Verified in text: Linear, Vercel Geist, Firefox design tokens. Dribbble and Refero results were skimmed only for patterns. Raycast's page gave no CSS, so it is a mood reference only.
1. **Linear** ("How we redesigned the Linear UI"): themes generated in LCH from just base, accent and contrast. Inter for UI. Take: few neutral steps, one accent, perceptual contrast, calm density.
2. **Vercel Geist**: 10-step scales with fixed roles (100 bg, 200 hover, 300 active, 400-600 borders, 900 secondary text, 1000 primary text). Type sizes 12/13/14/16, with 14 as the workhorse. Take: the role-based token naming and a border-first look (borders, not heavy shadows).
3. **Firefox design tokens / Proton-Acorn**: token tiers (base, then semantic), oklch scales, fixed px icon sizes, `prefers-contrast` and forced-colors theming. Take: the popup must feel native in Firefox, so system font and respect for forced colors.
4. **Raycast** (mood only): dark, tight, keyboard-first, small radii, one blue accent. Take: keyboard navigation and compact list rows.
5. **Dribbble download and upload toast patterns** (skimmed): slim progress and inline toast for success or error. Take: inline status instead of dialogs.

## Style direction
Quiet, dense, tool-like: dark default, hairline borders for depth, one accent. No gradients, glow, glass or emoji.

## Palette (dark default, light via `prefers-color-scheme`)
| Token | Dark | Light |
|---|---|---|
| `--bg` | `#16171a` | `#f7f7f8` |
| `--surface` (cards) | `#1e2024` | `#ffffff` |
| `--surface-hover` | `#26292e` | `#f0f1f3` |
| `--border` | `#2e3138` | `#dcdee3` |
| `--text` | `#ececee` | `#16171a` |
| `--text-muted` | `#9a9ea8` | `#5b606b` |
| `--accent` | `#5b8def` | `#2f66d9` |
| `--accent-text` (on accent) | `#0b1020` | `#ffffff` |
| `--success` | `#3fb96b` | `#1c8a48` |
| `--danger` | `#ef5a5a` | `#c93030` |
| `--warning` (DRM) | `#e0a030` | `#9a6400` |

Text and muted text target at least 4.5:1 against surfaces. This will be checked with a script before building. Focus ring: 2px `--accent`, 2px offset.

## Typography
`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`. Nothing is bundled, so there is no CDN. Mono for sizes and badges: `ui-monospace, "SF Mono", Menlo, monospace`.
Sizes: 11 (badge) / 12 (meta) / 13 (body, title weight 600) / 15 (header). Line-height 1.4. Weights 400 and 600 only.

## Spacing, radius, elevation, icons
- Spacing scale (4px base): 4, 8, 12, 16, 24.
- Radius: 6 (buttons, badges), 10 (cards), 999 (pills).
- Elevation: borders only. A single soft shadow is used for the toast.
- Icons: inline SVG, 16px, 1.5px stroke, `currentColor`, line style (Lucide-like, drawn by hand, no dependency). Needed: download, copy, check, alert, settings, shield (protected), logo.

## Popup layout
360-400px wide, max 600px tall, only the list scrolls. Header (logo, "Grabbit", settings button), then card list, then an inline toast area. Cards: favicon or kind icon, title, kind/quality/size badges, primary **Download** button, secondary copy-link icon button. Several qualities of one video share one card with a segmented control (a select if more than 4). The yt-dlp item and the DRM message are styled as cards, and the DRM one uses the warning color with a shield icon. Empty, loading, success and error states are inline. The take-over toggle moves into the settings panel.

## Motion
Duration tokens 150 ms (hover, press) and 220 ms (panel and toast), `cubic-bezier(.2,0,0,1)`. Only opacity, transform and color are animated. Under `prefers-reduced-motion` all transitions are set to 0.

## Desktop app (same language)
Keep Fusion. Add one QSS string, built from the same hex tokens, next to `dark_theme()` and applied there. It covers the table (row height 36, no grid, hover and selected rows, status text colored by the success, danger and warning tokens), thin accent progress bars with radius 3, flat toolbar buttons, and dialogs with 12px spacing and 6px-radius inputs. Behavior and signals are untouched. Existing GUI tests stay unchanged unless a visual constant they assert on moves.

## Constraints I will keep
No inline scripts or handlers, no remote resources, no new permissions. Existing message formats and detection logic are unchanged. Markup, CSS (`popup.css` shared) and minimal render JS only. Manifest version goes 0.1.1 to 0.1.2, gecko block untouched.

## Decisions I need
1. Settings button: OK to make it an inline panel in the popup (no options page)?
2. Light and dark both for the desktop app, or dark only as today? (I propose dark only, since the app is dark-only now.)
3. Favicon: the popup has no thumbnail data. I propose a kind icon (video, audio, stream). Fetching favicons would add a remote request, so I am not doing it.
