# Handoff: Phase 0 (Bootstrap)

**Status:** DONE
**Branch / last commit:** phase-0 @ 6cf217f (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- Git repo, `.gitignore`, `pyproject.toml` (uv), package `grabbit` with `core`, `app`, `host`
- Empty `extension/` folder, `Makefile` (`test`, `lint`, `fmt`)
- Local test server with Range support and flaky mode; smoke and server tests

## How to verify
```
uv sync && make lint && make test   # ruff clean, 13 passed
```

## Files / modules added or changed
- `grabbit/{core,app,host}/__init__.py`: empty packages
- `tests/conftest.py`: `FileServer`, fixtures `file_server` and `test_files`
- `tests/test_smoke.py`, `tests/test_file_server.py`: tests
- `pyproject.toml`, `uv.lock`, `.python-version`, `Makefile`, `.gitignore`, `extension/.gitkeep`

## Decisions made (and why)
- Nested layout: Python code in `grabbit/`, with `extension/` and `tests/` at repo root, so
  `import grabbit.core` works. Phase paths like `host/host.py` mean `grabbit/host/host.py`.
- Python pinned to 3.12 via `.python-version` (system Python is 3.14).
- Test server uses stdlib only and holds files in memory.
- Specs were committed straight to `main` as the first commit, so branches have a base.

## Known issues / tech debt
- The test server has no switch to disable Range support, and sends no ETag / Last-Modified.
  Phase 1 needs both for its fallback and resume-validation tests; add them in `conftest.py`.
- The server runs only under pytest. For the manual CLI check in Phase 1, start a `FileServer`
  from a short script.
- `phase-0` is not merged into `main`.

## What's next
- **Next phase:** 1 (Core segmented downloader + queue + CLI), after `phase-0` is merged
- **Prerequisites it can rely on:** `file_server.url("1mb.bin" | "50mb.bin")`,
  `test_files[name]` (bytes), `file_server.drops = n` (next n GETs cut off halfway),
  `file_server.requests` (method, path, headers); pytest-asyncio in auto mode
- **Watch out for:** `httpx` is not yet a dependency; add it in Phase 1.

## Dependencies added
- Dev only: pytest, pytest-asyncio, ruff. Build backend: hatchling.
