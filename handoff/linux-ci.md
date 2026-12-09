# Handoff: Linux and extension tests in CI

**Status:** PARTIAL until the first CI run on the PR is green (see "How to verify").
**Branch / last commit:** claude/project-thread-pze3yv
**Date:** 2026-12-09

## Finished goal (restated so a fresh session has the full picture)
Grabbit is an IDM-style download manager (segmented, resumable downloads, PySide6 app) with an
MV3 extension that detects playing media and sends it to the app. Its tests now run in CI on
Windows and Linux, and the extension's node tests run on every push and PR.

## What was done
- New `test-linux` job in `.github/workflows/windows.yml` ("Build"): ubuntu-latest, Qt's system
  libraries (same list as the `linux` packaging job), ffmpeg, yt-dlp, then `uv run pytest -rs`.
- New `extension` job: Node 22, `node --test extension/tests/*.test.js`.
- `release` now also needs both, so a tag can't publish with either red.
- README: the extension test command now uses the glob (see Decisions).

## How to verify
```
node --test extension/tests/*.test.js          # 55 pass (Node 22)
QT_QPA_PLATFORM=offscreen uv run pytest -rs    # Linux, with yt-dlp on PATH
```
Locally (cloud container, no libEGL available) all non-GUI modules pass on Linux once yt-dlp is
installed; the 6 GUI modules could only be checked by CI.

## Decisions made (and why)
- `node --test extension/tests/` fails on Node 22: a folder argument is taken as a script to run
  ("Cannot find module"). The glob works on Node 21+ and is what CI runs.
- Lint (ruff) stays only in the Windows `test` job: it is platform independent.
- yt-dlp via `uv tool install`, bin dir added to `GITHUB_PATH`: tests in `test_streams.py` run
  the real yt-dlp and fail (not skip) without it.

## Known issues / tech debt
- `core/db.py:132` emits a DeprecationWarning (named `?1` placeholder with a sequence) that
  becomes an error on Python 3.14.

## Dependencies added
- None.
