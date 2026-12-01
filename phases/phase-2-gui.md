# Phase 2: GUI (PySide6)
**Goal:** A clean desktop UI over `core.api.Manager`.

## Tasks (grabbit/app/)
- Main window: table of downloads (name, size, progress bar, speed, ETA, status), toolbar (Add, Pause, Resume, Cancel, Remove, Open folder)
- "Add URL" dialog (URL, optional headers, save-to, connections)
- Settings dialog: default folder, connections per file, max concurrent jobs, speed limit (optional)
- Runs the asyncio core alongside Qt (e.g. `qasync`) without blocking the UI
- Persist window state and settings (JSON/QSettings)
- Expose `app.service.AppService` with an `add_download(url, headers, filename_hint)` method - Phase 4 will call it from IPC. Don't build the IPC here.
- Dark theme looks decent by default

## Acceptance
```
make test        # includes headless Qt tests (QT_QPA_PLATFORM=offscreen): add job → row appears → progress updates → done
python -m grabbit.app   # launches (manually verify in handoff notes)
```

## Out of scope
Extension, native messaging, HLS.
