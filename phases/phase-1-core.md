# Phase 1: Core downloader
**Goal:** A fast, resumable, segmented download engine with a persistent queue, usable from a CLI.

## Tasks (grabbit/core/)
- `probe.py`: HEAD (fallback GET with Range 0-0) → size, `Accept-Ranges`, filename (Content-Disposition / URL), content-type, final URL after redirects
- `segmenter.py`: split into N segments (default 8, configurable), download in parallel with HTTP Range, write into a `.part` file at correct offsets
- Resume: persist per-segment progress (SQLite); after crash/restart continue from stored offsets; validate with ETag/Last-Modified, restart if changed
- Fallback single-stream when server has no Range support
- Retries with exponential backoff per segment; clear error states
- Custom headers per job (Referer, User-Agent, Cookie) - required later by the extension
- `queue.py` + `db.py`: SQLite jobs table (id, url, headers JSON, dest, status, size, downloaded, error, created_at); states: queued, running, paused, done, failed, cancelled; max concurrent jobs setting
- Event API: async callbacks/queue for progress (bytes, speed, ETA) so GUI can subscribe
- Public facade `core.api.Manager` with: `add(url, headers, dest)`, `pause(id)`, `resume(id)`, `cancel(id)`, `list()`, `subscribe()`
- CLI: `python -m grabbit.core add|list|pause|resume|cancel <...>` with a live progress bar

## Acceptance
```
make test
# tests must cover: multi-segment correctness (sha256 match), resume after kill, no-Range fallback, retry on flaky server, header forwarding, queue concurrency limit
python -m grabbit.core add http://127.0.0.1:<port>/50mb.bin   # (test server) completes, hash matches
```

## Out of scope
GUI, HLS/DASH, extension.
