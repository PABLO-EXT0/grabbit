# Grabbit: IDM-style download manager with browser video sniffing

Claude Code reads this file automatically. Read order for EVERY session:
1. CLAUDE.md (this file)
2. PLAN.md (architecture + phase map)
3. Your phase file in `phases/` (or ORCHESTRATOR.md if you are the orchestrator)
4. The latest `handoff/phase-*.md` (what the previous session left behind)

## Final goal
A desktop download manager that (a) downloads files fast with segmented, resumable transfers, and (b) has a browser extension that detects media (mp4/webm/HLS/DASH) while a video plays and offers one-click download to the app.

## Hard rules
1. **One prompt per session.** A session does exactly one thing: one phase, or the orchestrator role. Don't expand scope.
2. **Stay in your lane.** Only touch what your phase file lists. Need something from another phase? Note it in the handoff, don't build it.
3. **Work on your phase branch/worktree** (`phase-N`). Never commit straight to `main`; the orchestrator merges.
4. **Done = acceptance criteria pass.** Run the commands in your phase file. Don't claim done without green output.
5. **Handoff is mandatory.** Before the session ends, write `handoff/phase-N.md` using `HANDOFF_TEMPLATE.md`. No handoff = phase not finished.
6. **Don't stop to ask questions** unless truly blocked. Make the call, record it under "Decisions" in the handoff.
7. **Small commits**, conventional style (`feat:`, `fix:`, `test:`, `chore:`).
8. **Minimal dependencies.** Every new dependency goes in `pyproject.toml` and is mentioned in the handoff.
9. **Scope & ethics:** user-initiated downloads only. Do NOT build DRM circumvention (Widevine/PlayReady/SAMPLE-AES). Detect it and show a clear "protected content" message instead.
10. **Tests first-class.** Every module gets tests; use a local Range-capable test server, never hit real sites in tests.

## Stack (decided, don't relitigate)
- Core + host: Python 3.12, `asyncio` + `httpx`, SQLite (`sqlite3`), `ffmpeg` binary for muxing
- GUI: PySide6
- Extension: Manifest V3, vanilla JS (no bundler), Chrome/Chromium/Brave first, Firefox compatible
- Tooling: `uv`, `pytest`, `ruff`
- Platform: Linux first; keep paths/OS bits isolated so Windows/macOS can follow

## Repo layout
```
grabbit/
  core/        # engine: probe, segmenter, queue, db, hls/dash
  app/         # PySide6 GUI
  host/        # native messaging host
  extension/   # MV3 extension
  tests/
  phases/      # phase specs (read-only for phase sessions)
  handoff/     # one handoff per finished phase
  CLAUDE.md PLAN.md ORCHESTRATOR.md HANDOFF_TEMPLATE.md
```
