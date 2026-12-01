# Phase 0: Bootstrap
**Goal:** An empty but fully wired repo others can build on.

## Tasks
- `git init`, `main` branch, `.gitignore` (Python, node, `.part`, downloads)
- `pyproject.toml` with `uv`, package `grabbit` (subpackages `core`, `app`, `host`), dev deps: pytest, pytest-asyncio, ruff
- Create the repo layout from CLAUDE.md with placeholder `__init__.py` files and `extension/` folder
- `tests/conftest.py` with a fixture that runs a **local HTTP server supporting Range requests** (serves random test files of 1 MB and 50 MB; optionally flaky mode that drops connections) - phases 1+ depend on this
- `Makefile` (or `justfile`) with `test`, `lint`, `fmt`
- Smoke test that imports the package

## Acceptance
```
uv sync && make lint && make test
```
All green.

## Out of scope
Any real download logic.
