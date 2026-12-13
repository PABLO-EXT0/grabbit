# Handoff: android-fb-paint-probe

**Status:** PARTIAL (no Android SDK here: nothing compiled, no tests run)
**Branch:** claude/android-fb-paint-probe (from origin/main v1.3.2), not pushed

## What was done
- video_button.js: host is `all:initial; position:fixed; width/height:auto; contain:layout paint; isolation:isolate`, placed with transform translate, button `position:static; white-space:nowrap`, host appended to documentElement (re-appended if detached). visible() skips paused videos without src and videos covering >90% of the viewport. isTrusted check and bridge call kept.
- BrowserSnifferScreen: onShowCustomView/onHideCustomView (black FrameLayout added to the activity decor view, BackHandler hides it, callback invoked on hide, hidden on release/dispose), getDefaultVideoPoster (1x1 transparent). All logged under tag `fullscreen`.
- NavigationPolicy: `fb://fullscreen_video/<digits>(?..)` -> Redirect `https://www.facebook.com/watch/?v=<id>`; other fb:// still Block.
- Paint probe in BrowserDiagnostics.SUMMARY_SCRIPT: elementFromPoint at 5 points, up to 8 big fixed/absolute overlays, up to 4 videos. Runs at finished, +3s, +8s. Summary lines allow 6000 chars (ordinary lines stay 600).
- New session-only menu switches: Hardware acceleration, Request sniffer, Autoplay needs tap. `BrowserOptions.summary()` puts all switches in the diagnostics header.

## How to verify
`cd android && ./gradlew testDebugUnitTest` (NavigationPolicyTest, BrowserCompatTest/BrowserOptionsTest, BrowserDiagnosticsTest). On device: menu toggles, Copy diagnostics, look for summary.finished/after3s/after8s lines.

## Decisions
- Fullscreen via decor view, not a Dialog, so it sits above Compose and the bottom bar.
- System bars are not hidden in fullscreen (kept simple).
- Probe scans at most 6000 elements.

## Known issues
- Unverified on device. Video button hidden for near-fullscreen videos by design.
- No new dependencies.
