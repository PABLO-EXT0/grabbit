# Phase 6: Polish, packaging, end-to-end
**Goal:** Something a normal person can install and use.

## Tasks
- System tray icon, desktop notifications on finish/fail, "Open file / Open folder"
- Auto-categorize into subfolders (Video, Audio, Archives, Documents, Other) - toggleable
- Extension intercept option: "Take over browser downloads" for large files (`chrome.downloads.onCreated` → cancel + send to app), toggle in popup
- Better errors everywhere (network down, disk full, 403/404, expired links)
- Logging to file with rotation
- Packaging: AppImage or PyInstaller one-folder build + install script that also registers the native host
- E2E test script: start app headless, run extension-less path (host `add` message) for a plain file, an HLS stream and a DASH stream, assert outputs
- `README.md`: features, install (app, host, extension), usage, limitations (no DRM), troubleshooting
- Final pass over PLAN.md "Definition of done" and tick each item with evidence

## Acceptance
```
make lint && make test
scripts/e2e.sh   # exits 0
```
Write `handoff/FINAL.md` (not just phase-6.md).
